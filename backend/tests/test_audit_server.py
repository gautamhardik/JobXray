"""One test per server, network and privacy finding of the December 2026 audit."""

import gzip
import json
import logging
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from fastapi.testclient import TestClient

from app import config, main
from app.input import InputUnreadable
from app.input.image import validate_image
from app.investigation.plan import PlanProposal
from app.investigation.progress import Progress
from app.jobs import Busy, Jobs
from app.limits import Deadline
from app.llm import llm_client
from app.llm.llm_client import LLMClient, ModelBudgetExceeded, ModelCallError
from app.logs import JsonLines
from app.privacy import redact
from app.store import INTERRUPTED, SILENT_SECONDS, store
from app.web import fetch
from app.web.scraper import FetchBudgetExceeded, Scraper
from tests.test_example import _live_result
from tests.test_image_input import data_url

OFFER = {"text": "Acme is hiring a data analyst intern now"}


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(main.jobs, "run_inline", True)
    monkeypatch.setattr(main, "run_investigation", lambda text, progress=None: _live_result())
    return TestClient(main.app)


# C1, M7, M8: models


@pytest.fixture
def models(monkeypatch):
    monkeypatch.setattr(llm_client, "OPENROUTER_API_KEY", "test")
    monkeypatch.setattr(llm_client, "TEXT_MODELS", ["old/model:free", "new/model:free"])
    monkeypatch.setattr(llm_client, "_gone", {})


GOOD = {"choices": [{"message": {"content": '{"official_domain": null, "questions": []}'}, "finish_reason": "stop"}]}


def _scripted(replies):
    asked = []

    def handler(request):
        model = json.loads(request.content)["model"]
        asked.append(model)
        status, body = replies[model]
        return httpx.Response(status, json=body) if isinstance(body, dict) else httpx.Response(status, text=body)

    return LLMClient(http=httpx.Client(transport=httpx.MockTransport(handler))), asked


def test_a_withdrawn_model_is_skipped_and_remembered(models):
    client, asked = _scripted({"old/model:free": (404, {"error": {"message": "No endpoints found"}}), "new/model:free": (200, GOOD)})
    client.structured("s", "u", PlanProposal)
    client.structured("s", "u", PlanProposal)
    assert asked == ["old/model:free", "new/model:free", "new/model:free"]
    assert client.calls == 2  # the missing model cost nothing


@pytest.mark.parametrize("bad", [(200, "<html>gateway</html>"), (200, {"error": {"code": 502, "message": "Provider returned error"}}), (503, {}), (200, {"choices": []})])
def test_a_broken_reply_moves_on_to_the_next_model(models, bad):
    client, asked = _scripted({"old/model:free": bad, "new/model:free": (200, GOOD)})
    assert client.structured("s", "u", PlanProposal).questions == []
    assert asked == ["old/model:free", "new/model:free"]


def test_all_models_gone_is_said_plainly(models):
    client, _ = _scripted({m: (404, {}) for m in ("old/model:free", "new/model:free")})
    with pytest.raises(ModelCallError, match="None of JobXray's AI models"):
        client.structured("s", "u", PlanProposal)


def test_a_model_that_only_sends_blanks_is_cut_off(models, monkeypatch):
    class Trickle(httpx.SyncByteStream):
        def __iter__(self):
            while True:
                time.sleep(0.02)
                yield b" "

    monkeypatch.setattr(llm_client, "MODEL_TIMEOUT_SECONDS", 3.0)
    monkeypatch.setattr(llm_client, "RETRIES_PER_INVESTIGATION", 0)
    slow = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(200, stream=Trickle())))
    began = time.monotonic()
    with pytest.raises(ModelCallError, match="too long"):
        LLMClient(http=slow).structured("s", "u", PlanProposal)
    assert time.monotonic() - began < 5


def test_busy_models_get_a_second_turn_after_a_pause(models, monkeypatch):
    waits, asked = [], []
    monkeypatch.setattr(llm_client.time, "sleep", waits.append)

    def handler(request):
        asked.append(json.loads(request.content)["model"])
        return httpx.Response(200, json=GOOD) if len(asked) > 2 else httpx.Response(429, json={"error": {"message": "busy"}})

    client = LLMClient(http=httpx.Client(transport=httpx.MockTransport(handler)))
    client.structured("s", "u", PlanProposal)
    assert asked == ["old/model:free", "new/model:free", "old/model:free"] and len(waits) == 1


def test_the_clock_stops_models_and_fetches(models):
    over = Deadline(0)
    with pytest.raises(ModelBudgetExceeded):
        LLMClient(deadline=over).structured("s", "u", PlanProposal)
    with pytest.raises(FetchBudgetExceeded):
        Scraper(get=lambda u: None, deadline=over).fetch("https://a.example/")


# H1 to H3: limits


def test_a_visitor_is_limited_also_for_repeats(client):
    codes = [client.post("/api/investigations", json=OFFER).status_code for _ in range(config.PER_VISITOR_HOUR + 20)]
    assert codes.count(202) == config.PER_VISITOR_HOUR and codes[-1] == 429
    assert store.health()["done"] == config.PER_VISITOR_HOUR


def test_a_repeat_does_not_spend_the_shared_allowance(client, monkeypatch):
    monkeypatch.setattr(config, "PER_DAY_TOTAL", 1)
    assert [client.post("/api/investigations", json=OFFER).status_code for _ in range(3)] == [202] * 3


def test_everyone_together_is_limited(client, monkeypatch):
    monkeypatch.setattr(config, "PER_DAY_TOTAL", 1)
    assert client.post("/api/investigations", json={"text": "Acme is hiring one intern"}).status_code == 202
    answer = client.post("/api/investigations", json={"text": "Acme is hiring two interns"})
    assert answer.status_code == 429 and "Retry-After" in answer.headers


def test_a_forged_forwarding_header_does_not_make_a_new_visitor(client, monkeypatch):
    codes = [client.post("/api/investigations", json={"text": f"Acme hires intern {n}"}, headers={"X-Forwarded-For": f"9.9.9.{n}"}).status_code for n in range(config.PER_VISITOR_HOUR + 1)]
    assert codes[-1] == 429
    monkeypatch.setattr(config, "TRUSTED_PROXIES", 1)
    assert client.post("/api/investigations", json={"text": "Acme hires someone else"}, headers={"X-Forwarded-For": "1.1.1.1, 9.9.9.200"}).status_code == 202


def test_the_queue_is_bounded_and_running_work_is_never_dropped():
    gate = threading.Event()
    jobs = Jobs(workers=1, waiting=2)

    def wait(progress):
        gate.wait(5)
        return _live_result()

    ids = [jobs.start(Progress("text"), wait, str) for _ in range(3)]
    with pytest.raises(Busy):
        jobs.start(Progress("text"), wait, str)
    assert all(jobs.get(i).status == "running" for i in ids)
    gate.set()
    end = time.time() + 5
    while jobs.taken and time.time() < end:
        time.sleep(0.02)
    assert [jobs.get(i).status for i in ids] == ["done"] * 3


def test_a_huge_body_is_refused_and_not_echoed(client):
    answer = client.post("/api/investigations", json={"text": "a" * (config.MAX_BODY_BYTES + 1)})
    assert answer.status_code == 413 and len(answer.content) < 200
    long = client.post("/api/investigations", json={"text": "secret " * 2000})
    assert long.status_code == 422 and "secret" not in long.text and "10,000 characters" in long.json()["detail"]
    streamed = client.post("/api/investigations", content=(b"a" * 1_000_000 for _ in range(20)))
    assert streamed.status_code == 413


# H4 and H5: fetching


@pytest.fixture
def local_server():
    bomb = gzip.compress(b"<html><body><p>" + b"a" * 30_000_000 + b"</p></body></html>")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = bomb if self.path == "/bomb" else b"<html><body>INTERNAL SECRET</body></html>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            if self.path == "/bomb":
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


def test_a_page_that_unpacks_to_something_huge_is_cut_off(local_server, monkeypatch):
    monkeypatch.setattr(fetch, "_is_public", lambda address: True)
    monkeypatch.setattr(fetch.resolve_public, "__defaults__", ((local_server,),))
    with pytest.raises(fetch.TooLarge):
        fetch.request(f"http://127.0.0.1:{local_server}/bomb")
    assert b"SECRET" in fetch.request(f"http://127.0.0.1:{local_server}/").body  # control: the server does answer


def test_a_name_that_changes_its_address_cannot_reach_inside(local_server, monkeypatch):
    """The guard is told a public address. The connection must go there, not to a second lookup of the name."""
    real = socket.getaddrinfo
    monkeypatch.setattr(socket, "getaddrinfo", lambda host, port, *a, **k: [(2, 1, 6, "", ("192.0.2.1", port))] if host == "localhost" else real(host, port, *a, **k))
    monkeypatch.setattr(fetch, "_is_public", lambda address: True)  # stands in for a public first answer
    monkeypatch.setattr(fetch.resolve_public, "__defaults__", ((local_server,),))
    with pytest.raises(Exception) as failure:
        fetch.request(f"http://localhost:{local_server}/", timeout=2)
    assert not isinstance(failure.value, fetch.Refused)


@pytest.mark.parametrize("url", [
    "http://127.0.0.1/", "http://10.0.0.5/", "http://169.254.169.254/latest/meta-data", "http://[::1]/", "http://[::ffff:127.0.0.1]/",
    "http://[64:ff9b::7f00:1]/", "http://[64:ff9b::a9fe:a9fe]/", "http://[2002:7f00:1::]/", "http://0.0.0.0/", "http://100.64.0.1/",
    "http://93.184.216.34:22/", "http://93.184.216.34:6379/", "http://example.com:99999/", "http://[::1", "http://a..b/", "ftp://example.com/", "file:///etc/passwd",
])
def test_addresses_that_are_refused(url):
    assert fetch.is_public_url(url)[0] is False


def test_public_addresses_are_allowed_also_through_nat64():
    assert fetch.is_public_url("http://93.184.216.34/")[0]
    assert fetch._is_public("64:ff9b::5db8:d822")


def test_robots_txt_applies_to_pages_jobxray_finds_but_not_to_a_pasted_link():
    from tests.helpers import _SavedResponse

    scraper = Scraper(get=lambda u: _SavedResponse(u, "<p>hello</p>"), guard=lambda u: (True, ""), robots=lambda u: False)
    assert not scraper.fetch("https://a.example/").ok
    assert scraper.fetch("https://a.example/", from_person=True).ok


# H6, H17, H18: what is kept, and for how long


@pytest.mark.parametrize(("text", "gone"), [
    ("Aadhaar 2345 6789 0123", "6789"), ("PAN ABCDE1234F", "ABCDE1234F"), ("Your OTP is 482913", "482913"), ("482913 is your login OTP", "482913"),
    ("card 4111 1111 1111 1111", "4111"), ("call +91 98765 43210", "43210"), ("passport no K1234567", "K1234567"), ("password: hunter2", "hunter2"),
])
def test_private_numbers_are_removed(text, gone):
    assert gone not in redact(text) and "removed]" in redact(text)


@pytest.mark.parametrize("text", [
    "https://www.linkedin.com/jobs/view/9876543210", "hr.desk@okaxis", "9876543210@ybl", "Stipend ₹25,000 - ₹30,000, 12-10-2026", "PIN code 560001", "Batch 2025, 2026", "$1,234,567,890",
])
def test_evidence_is_not_removed(text):
    assert redact(text) == text


def test_the_model_never_sees_private_numbers():
    from app.investigation.extract import Extraction
    from app.investigation.pipeline import run_investigation
    from tests.helpers import ScriptedClient, saved_scraper

    seen = []

    class Recording(ScriptedClient):
        def structured(self, system, user, output_format, max_tokens=8000):
            seen.append(user)
            return super().structured(system, user, output_format, max_tokens)

    run_investigation("Acme job offer. My Aadhaar is 2345 6789 0123.", Recording(Extraction(company=None, role=None, claims=[], funnel_stages=[])), saved_scraper({}))
    assert seen and not any("6789" in s for s in seen)


def test_results_survive_a_restart_can_be_deleted_and_expire(client, monkeypatch):
    job_id = client.post("/api/investigations", json=OFFER).json()["id"]
    assert len(job_id) >= 24
    store.close()  # as after a restart: only the file is left
    assert client.get(f"/api/investigations/{job_id}").json()["status"] == "done"
    assert client.delete(f"/api/investigations/{job_id}").status_code == 204
    assert client.get(f"/api/investigations/{job_id}").status_code == 404
    other = store.create([], None)
    real = time.time
    monkeypatch.setattr("app.store.time.time", lambda: real() + config.RESULT_HOURS * 3600 + 1)
    assert store.get(other) is None
    store.clean_up(every=0)
    assert store.health() == {}


def test_work_whose_server_died_says_so(monkeypatch):
    job_id = store.create([], None)
    real = time.time
    monkeypatch.setattr("app.store.time.time", lambda: real() + SILENT_SECONDS + 5)
    assert store.get(job_id)["error"] == INTERRUPTED
    store.still_working([job_id])  # a waiting job gives signs of life
    assert store.get(job_id)["status"] == "running"


def test_a_cancelled_investigation_stops_working():
    jobs, reached = Jobs(run_inline=True), []

    def work(progress):
        running = store._run("SELECT id FROM investigations")[0]["id"]
        store.delete(running)
        progress.start("extract")
        reached.append("after cancel")

    jobs.start(Progress("text"), work, str)
    assert reached == [] and jobs.taken == 0


def test_the_database_never_holds_the_message_or_the_address(client):
    client.post("/api/investigations", json={"text": "Acme is hiring; a very private sentence"}, headers={"X-Forwarded-For": "203.0.113.9"})
    dump = json.dumps([[dict(r) for r in store._run(f"SELECT * FROM {t}")] for t in ("investigations", "counters", "lookups")])
    assert "very private sentence" not in dump and "testclient" not in dump and "203.0.113.9" not in dump


# H16: logs


def test_a_crash_is_logged_without_the_persons_text(caplog):
    logging.getLogger("jobxray").propagate = True
    try:
        with caplog.at_level(logging.INFO, logger="jobxray"):
            jobs = Jobs(run_inline=True)
            job_id = jobs.start(Progress("text"), lambda p: json.loads("private words"), main.explain)
    finally:
        logging.getLogger("jobxray").propagate = False
    assert jobs.get(job_id).error.startswith("Analysis could not finish")
    lines = [JsonLines().format(r) for r in caplog.records]
    assert any('"error": "JSONDecodeError"' in line for line in lines)
    assert not any("private words" in line for line in lines)


def test_health_and_headers(client):
    health = client.get("/healthz")
    assert health.status_code == 200 and health.json()["database"] is True
    assert health.headers["x-content-type-options"] == "nosniff" and "content-security-policy" in health.headers
    assert client.get("/docs").status_code == 404 and client.get("/openapi.json").status_code == 404
    assert client.get("/api/config").json()["max_screenshots"] == config.MAX_SCREENSHOTS


def test_a_sound_file_is_not_a_webp():
    with pytest.raises(InputUnreadable, match="not a valid image"):
        validate_image(data_url(b"RIFF\x00\x00\x00\x00WAVEfmt ", "webp"))


# The bot check


def _solve(puzzle):
    import hashlib
    from itertools import count

    for n in count():
        if int.from_bytes(hashlib.sha256(f"{puzzle['salt']}:{n}".encode()).digest(), "big") >> (256 - puzzle["bits"]) == 0:
            return {**puzzle, "answer": n}


def test_a_check_needs_a_solved_puzzle_that_works_once(client, monkeypatch):
    monkeypatch.setattr(config, "BOT_CHECK_BITS", 8)
    assert client.post("/api/investigations", json=OFFER).status_code == 403
    puzzle = client.get("/api/puzzle").json()
    proof = _solve(puzzle)
    assert client.post("/api/investigations", json={**OFFER, "proof": {**proof, "answer": proof["answer"] + 1, "bits": 1}}).status_code == 403  # made easier
    assert client.post("/api/investigations", json={**OFFER, "proof": {**proof, "expires": proof["expires"] + 999}}).status_code == 403  # made longer
    assert client.post("/api/investigations", json={**OFFER, "proof": proof}).status_code == 202
    assert client.post("/api/investigations", json={**OFFER, "proof": proof}).status_code == 403  # used


def test_a_salary_range_is_not_unexplained_money():
    from app.evidence.scan import scan

    assert scan("The annual US base salary range for this role is $172,600 - $258,800.") == []


def test_on_a_function_host_the_request_stays_open_until_the_check_is_done(monkeypatch):
    """The id is the first line; the rest is spaces, so the whole body is still JSON."""
    import asyncio
    import json

    from app import main

    monkeypatch.setattr(main.config, "HOLD_REQUEST", True)
    monkeypatch.setattr(main, "solved", lambda proof: True)
    monkeypatch.setattr(main, "limit_visitor", lambda request: None)
    monkeypatch.setattr(main, "limit_everyone", lambda: None)
    monkeypatch.setattr(main.store, "copy_recent", lambda *a, **k: None)
    monkeypatch.setattr(main.store, "keyed_hash", lambda value: "h")
    polls = iter([True, True, False])
    monkeypatch.setattr(main.jobs, "start", lambda *a, **k: "abc")
    monkeypatch.setattr(main.jobs, "working", lambda job_id: next(polls))

    async def no_wait(_seconds):
        return None

    monkeypatch.setattr(asyncio, "sleep", no_wait)
    body = main.InvestigationRequest(text="Is this internship offer from Acme genuine? They want me to join next week.")
    reply = main.start_investigation(body, request=None)

    async def read():
        return b"".join([part async for part in reply.body_iterator])

    sent = asyncio.new_event_loop().run_until_complete(read())
    assert reply.status_code == 202 and sent.startswith(b'{"id": "abc"}\n') and sent.endswith(b"  ") and json.loads(sent) == {"id": "abc"}
