"""HTTP routes for JobXray.

POST starts an investigation and returns its id; GET returns the step list and,
when finished, the result; DELETE cancels it or removes the result. The id is a
long random string: whoever has it can read the result until it expires.
"""

import asyncio
import hashlib
import ipaddress
import json
import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field, model_validator

from app import config, logs
from app.botcheck import Proof, Puzzle, new_puzzle, solved
from app.input import InputUnreadable
from app.input.image import validate_image
from app.investigation.pipeline import run_from_image, run_from_link, run_investigation
from app.investigation.progress import Progress
from app.investigation.result import InvestigationResult
from app.jobs import Busy, InvestigationStatus, Jobs
from app.llm.llm_client import ModelBudgetExceeded, ModelCallError, close_shared_client, missing_models
from app.middleware import BodyLimit, SafeHeaders
from app.samples import load_example
from app.store import store
from app.web.scraper import FetchBudgetExceeded

logs.set_up()
log = logging.getLogger("jobxray.http")
IMAGE_CHARS = config.MAX_IMAGE_BYTES * 4 // 3 + 100
RULES_VERSION = "2"  # part of the input hash, so changed rules never serve an old answer


@asynccontextmanager
async def lifespan(_app: FastAPI):
    if not config.OPENROUTER_API_KEY:
        log.error("OPENROUTER_API_KEY is not set: investigations will fail")
    threading.Thread(target=missing_models, daemon=True).start()
    threading.Thread(target=keep_clean, daemon=True, name="upkeep").start()
    yield
    _closing.set()
    jobs.stop()
    close_shared_client()
    store.close()


app = FastAPI(
    title="JobXray", lifespan=lifespan, docs_url="/docs" if config.ENABLE_DOCS else None, redoc_url=None,
    openapi_url="/openapi.json" if config.ENABLE_DOCS else None,
)
jobs = Jobs()
_closing = threading.Event()


def keep_clean() -> None:
    """Expired results are removed on time even when nobody starts a new check."""
    while not _closing.is_set():
        try:
            store.clean_up()
        except Exception as error:
            log.warning("upkeep failed", extra={"error": type(error).__name__})
        _closing.wait(300)


app.add_middleware(BodyLimit, max_bytes=config.MAX_BODY_BYTES)
app.add_middleware(CORSMiddleware, allow_origins=config.FRONTEND_ORIGINS, allow_methods=["GET", "POST", "DELETE"], allow_headers=["Content-Type"], max_age=600)
app.add_middleware(SafeHeaders)

EMPTY = "Paste the recruiter or job messages, a link to the job posting, or a screenshot before investigating."


class InvestigationRequest(BaseModel):
    """A link or screenshots, with any message text that came with them; or text alone."""

    text: str | None = Field(default=None, max_length=config.MAX_INPUT_CHARS)
    url: str | None = Field(default=None, max_length=config.MAX_URL_CHARS)
    proof: Proof | None = None
    images: list[str] | None = Field(default=None, max_length=config.MAX_SCREENSHOTS)

    @model_validator(mode="after")
    def one_main_input(self) -> "InvestigationRequest":
        self.text = (self.text or "").strip() or None
        self.url = (self.url or "").strip() or None
        self.images = [i for i in self.images or [] if i.strip()] or None
        if self.images and any(len(i) > IMAGE_CHARS for i in self.images):
            raise ValueError(f"Each screenshot must be smaller than {config.MAX_IMAGE_BYTES // 1024 // 1024} MB.")
        if self.images and self.url:
            raise ValueError("Add either a link or screenshots, not both.")
        if not (self.text or self.url or self.images):
            raise ValueError(EMPTY)
        return self


class Started(BaseModel):
    id: str


@app.exception_handler(RequestValidationError)
async def plain_validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
    """Say what is wrong without sending the input back."""
    first = error.errors()[0] if error.errors() else {}
    message = str(first.get("msg", "That request could not be read."))
    if first.get("type") == "string_too_long" and "text" in first.get("loc", ()):
        message = f"The text is longer than {config.MAX_INPUT_CHARS:,} characters."
    if first.get("type") == "string_too_long" and "url" in first.get("loc", ()):
        message = "That link is too long. Remove everything after the ? in it and try again."
    return JSONResponse(status_code=422, content={"detail": message.removeprefix("Value error, ")})


@app.exception_handler(Exception)
async def plain_server_error(request: Request, error: Exception) -> JSONResponse:
    log.error("request failed", extra={"path": request.url.path.split("/")[:3]}, exc_info=error)
    return JSONResponse(status_code=500, content={"detail": "Something went wrong on the server. Try again."})


def explain(error: Exception) -> str:
    """Plain message for any failure. Unknown errors never leak internals."""
    if isinstance(error, (InputUnreadable, ModelCallError)):
        return str(error)
    if isinstance(error, (ModelBudgetExceeded, FetchBudgetExceeded)):
        return "The investigation reached its time or safety limit before it finished. Try again with a shorter input."
    return "Analysis could not finish. Try again or view the example."


def visitor(request: Request) -> str:
    """Who is asking, as a keyed hash. X-Forwarded-For is believed only as far as our own proxies wrote it."""
    address = request.client.host if request.client else "unknown"
    forwarded = [p.strip() for line in request.headers.getlist("x-forwarded-for") for p in line.split(",") if p.strip()]
    if config.TRUSTED_PROXIES and len(forwarded) >= config.TRUSTED_PROXIES:
        address = forwarded[-config.TRUSTED_PROXIES]
    return store.keyed_hash(network_of(address))[:24]


def network_of(address: str) -> str:
    """The address as one visitor: an IPv6 /64 is one home or phone, however its addresses are written."""
    text = address.strip().strip("[]").split("%")[0]
    for candidate in (text, text.rsplit(":", 1)[0].strip("[]")):  # also "1.2.3.4:5678" and "[::1]:5678"
        try:
            ip = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if ip.version == 6 and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        return str(ipaddress.ip_network(f"{ip}/64", strict=False).network_address) if ip.version == 6 else str(ip)
    return address


def _too_many(message: str, wait: int) -> HTTPException:
    return HTTPException(429, message, headers={"Retry-After": str(wait)})


def limit_visitor(request: Request) -> None:
    who = visitor(request)
    if store.count(f"visitor:{who}", 3600) > config.PER_VISITOR_HOUR:
        raise _too_many("You have started several investigations in a short time. Try again in an hour.", 3600)
    if store.count(f"visitor:{who}", 86400) > config.PER_VISITOR_DAY:
        raise _too_many("You have reached today's limit. Try again tomorrow.", 86400)


def limit_everyone() -> None:
    if store.count("everyone", 86400) > config.PER_DAY_TOTAL:
        raise _too_many("JobXray has used up its free checks for today. Try again tomorrow, or view the example.", 86400)


@app.post("/api/investigations", response_model=Started, status_code=202)
def start_investigation(body: InvestigationRequest, request: Request) -> Started | StreamingResponse:
    for image in body.images or []:
        try:
            validate_image(image)
        except InputUnreadable as problem:
            raise HTTPException(422, str(problem)) from None
    if not solved(body.proof):
        raise HTTPException(403, "The check that you are not a robot did not work. Press Investigate again.")
    limit_visitor(request)  # repeats count too: each one adds a record
    kept = json.dumps([RULES_VERSION, body.text, body.url, [hashlib.sha256(i.encode()).hexdigest() for i in body.images or []]])
    input_hash = store.keyed_hash(kept)
    repeat = store.copy_recent(input_hash, max_age=6 * 3600)
    if repeat:
        return Started(id=repeat)
    if jobs.taken >= config.WORKERS + config.MAX_WAITING:
        raise HTTPException(503, "JobXray is busy right now. Try again in a few minutes.", headers={"Retry-After": "120"})
    limit_everyone()

    if body.images:
        images = body.images
        progress, work = Progress("image"), lambda p: run_from_image(images, progress=p, added_text=body.text)
    elif body.url:
        url = body.url
        progress, work = Progress("url"), lambda p: run_from_link(url, progress=p, added_text=body.text)
    else:
        text = body.text or ""
        progress, work = Progress("text"), lambda p: run_investigation(text, progress=p)
    try:
        job_id = jobs.start(progress, work, explain, input_hash)
    except Busy:
        raise HTTPException(503, "JobXray is busy right now. Try again in a few minutes.", headers={"Retry-After": "120"}) from None
    if not config.HOLD_REQUEST:
        return Started(id=job_id)

    async def held():
        # The id comes first, so the page can start asking for progress. The spaces that follow keep the request,
        # and with it this program, alive until the work is done; they leave the body valid JSON.
        yield json.dumps({"id": job_id}).encode() + b"\n"
        waited = 0.0
        while jobs.working(job_id) and waited < config.RUN_SECONDS + 30:
            await asyncio.sleep(2)
            waited += 2
            yield b" "

    return StreamingResponse(held(), status_code=202, media_type="application/json", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


@app.get("/api/investigations/{investigation_id}", response_model=InvestigationStatus)
def get_investigation(investigation_id: str) -> InvestigationStatus:
    status = jobs.get(investigation_id[:64])
    if status is None:
        raise HTTPException(404, "This investigation has expired or was deleted. Start a new one.")
    return status


@app.delete("/api/investigations/{investigation_id}", status_code=204)
def delete_investigation(investigation_id: str) -> None:
    """Cancel it if it is running, and delete everything kept about it."""
    store.delete(investigation_id[:64])


@app.get("/api/puzzle", response_model=Puzzle)
def get_puzzle() -> Puzzle:
    return new_puzzle()


@app.get("/api/config")
def get_config() -> dict:
    """The limits the page needs, so they are written down once."""
    return {
        "max_input_chars": config.MAX_INPUT_CHARS, "max_image_bytes": config.MAX_IMAGE_BYTES, "max_screenshots": config.MAX_SCREENSHOTS,
        "result_hours": config.RESULT_HOURS, "keeps_prompts": config.DATA_COLLECTION != "deny", "search": bool(config.SERPAPI_API_KEY), "screenshots_stay": config.SCREENSHOT_READER == "local",
    }


@app.get("/healthz")
def health() -> JSONResponse:
    try:
        states = store.health()
    except Exception as error:
        log.error("database check failed", exc_info=error)
        return JSONResponse(status_code=503, content={"ok": False, "database": False})
    return JSONResponse({"ok": True, "database": True, "model_key": bool(config.OPENROUTER_API_KEY), "busy": jobs.taken, "investigations": states})


@app.get("/api/example", response_model=InvestigationResult)
def get_example() -> InvestigationResult:
    """The saved example investigation. Works without the model or the web; always labelled Cached."""
    example = load_example()
    if example is None:
        raise HTTPException(status_code=404, detail="The example investigation has not been saved yet.")
    return example


