"""The only place that calls the model (OpenRouter).

Counts model calls against the per-investigation budget, asks for JSON that
matches a Pydantic schema, validates the reply, and turns failures into plain
messages. Free models are withdrawn without notice, so models are tried in order:
one that no longer exists is skipped and remembered.
"""

import copy
import json
import logging
import re
import threading
import time
from collections.abc import Callable
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.config import CAN_SKIP_THINKING, DATA_COLLECTION, MAX_MODEL_CALLS, MODEL_EFFORT, MODEL_TIMEOUT_SECONDS, OPENROUTER_API_KEY, TEXT_MODELS, VISION_MODELS
from app.limits import Deadline

T = TypeVar("T", bound=BaseModel)
R = TypeVar("R")
log = logging.getLogger("jobxray.model")

OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODELS_URL = "https://openrouter.ai/api/v1/models"
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")
DAILY_CAP = "free-models-per-day"
RETRIES_PER_INVESTIGATION = 4
WAIT_SECONDS = 6.0  # before asking a model that was busy once more
GONE_SECONDS = 600


class ModelBudgetExceeded(Exception):
    """Raised instead of a call that would exceed the call budget or the clock."""


class ModelCallError(Exception):
    """A model call failed. The message is safe to show to the person.
    retryable: a passing problem (timeout, server error, busy provider, garbled answer)."""

    def __init__(self, message: str, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class ModelGone(ModelCallError):
    """This model is not offered (any more); another may be."""


_shared: httpx.Client | None = None
_gone: dict[str, float] = {}  # model -> when to try it again
_lock = threading.Lock()


def _shared_client() -> httpx.Client:
    """One connection pool for the whole server."""
    global _shared
    with _lock:
        if _shared is None or _shared.is_closed:
            _shared = httpx.Client(timeout=MODEL_TIMEOUT_SECONDS)
        return _shared


def close_shared_client() -> None:
    if _shared is not None:
        _shared.close()


def usable(models: list[str]) -> list[str]:
    now = time.monotonic()
    return [m for m in models if _gone.get(m, 0) < now] or list(models)


def missing_models() -> list[str]:
    """Configured models OpenRouter no longer lists. Asks the public list; needs no key."""
    try:
        offered = {m["id"] for m in _shared_client().get(MODELS_URL, timeout=20).json()["data"]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return []
    missing = [m for m in dict.fromkeys(TEXT_MODELS + VISION_MODELS) if m not in offered]
    for model in missing:
        _gone[model] = time.monotonic() + GONE_SECONDS
        log.warning("configured model is not offered", extra={"model": model})
    return missing


class LLMClient:
    """One instance per investigation, so the call counter is per investigation."""

    def __init__(self, max_calls: int = MAX_MODEL_CALLS, http: httpx.Client | None = None, deadline: Deadline | None = None):
        self.max_calls = max_calls
        self.calls = 0
        self.retries_left = RETRIES_PER_INVESTIGATION
        self.deadline = deadline
        self._http = http

    def structured(self, system: str, user: str, output_format: type[T], max_tokens: int = 8000) -> T:
        """A reply that must match output_format's schema (calls 1-4)."""
        body = {
            "max_tokens": max_tokens,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": output_format.__name__, "strict": True, "schema": strict_schema(output_format)},
            },
        }
        return self._ask(TEXT_MODELS, body, lambda payload: parse_reply(payload, output_format))

    def read_image(self, system: str, instruction: str, image_data_url: str | list[str], max_tokens: int = 8000) -> str:
        """A plain-text reply about one or more images (screenshot transcription)."""
        urls = [image_data_url] if isinstance(image_data_url, str) else image_data_url
        content = [{"type": "text", "text": instruction}, *({"type": "image_url", "image_url": {"url": url}} for url in urls)]
        body = {"max_tokens": max_tokens, "messages": [{"role": "system", "content": system}, {"role": "user", "content": content}]}
        return self._ask(VISION_MODELS, body, parse_text_reply)

    def _ask(self, models: list[str], body: dict[str, Any], read: Callable[[dict[str, Any]], R]) -> R:
        """Try the models in order. A missing model costs nothing; a passing failure uses one of the
        investigation's retries and moves on. A retry gets its own call, so later steps keep theirs."""
        queue = usable(models)
        while True:
            model = queue.pop(0)
            try:
                return read(self._post({**body, "model": model}))
            except ModelGone:
                self.calls -= 1
                _gone[model] = time.monotonic() + GONE_SECONDS
                log.warning("model is not available", extra={"model": model})
                if not queue:
                    raise ModelCallError("None of JobXray's AI models are available right now. The site's owner needs to choose new ones.") from None
            except ModelCallError as error:
                log.warning("model call failed", extra={"model": model, "reason": str(error)})
                if not error.retryable or self.retries_left <= 0:
                    raise
                self.retries_left -= 1
                self.max_calls += 1
                if not queue:  # every model had its turn: give them a moment, then go round again
                    time.sleep(min(WAIT_SECONDS, self.deadline.remaining) if self.deadline else WAIT_SECONDS)
                    queue = usable(models)

    def _post(self, body: dict[str, Any]) -> dict[str, Any]:
        if self.calls >= self.max_calls:
            raise ModelBudgetExceeded(f"Model-call budget of {self.max_calls} reached.")
        if not OPENROUTER_API_KEY or not body.get("model"):
            raise ModelCallError("JobXray is not configured: set OPENROUTER_API_KEY and the model names.")
        timeout = min(MODEL_TIMEOUT_SECONDS, self.deadline.remaining) if self.deadline else MODEL_TIMEOUT_SECONDS
        if timeout < 3:
            raise ModelBudgetExceeded("The time limit was reached.")
        self.calls += 1

        if DATA_COLLECTION == "deny":
            body = {**body, "provider": {"data_collection": "deny"}}
        reads_message = body.get("response_format", {}).get("json_schema", {}).get("name") == "Extraction"
        effort = MODEL_EFFORT if reads_message or body["model"] not in CAN_SKIP_THINKING else "none"
        body = {**body, "reasoning": {"effort": effort, "exclude": True}}
        headers = {"Authorization": f"Bearer {OPENROUTER_API_KEY}", "X-Title": "JobXray"}
        try:
            # httpx's timeout is for each wait, and OpenRouter sends blanks while the model thinks, so the whole call is timed here.
            end = time.monotonic() + timeout
            with (self._http or _shared_client()).stream("POST", OPENROUTER_URL, json=body, headers=headers, timeout=timeout) as response:
                parts = []
                for part in response.iter_bytes():
                    parts.append(part)
                    if time.monotonic() > end:
                        raise httpx.ReadTimeout("The whole call took too long.")
            answer = b"".join(parts)
        except httpx.TimeoutException:
            raise ModelCallError("The model took too long to answer. Try again.", retryable=True) from None
        except httpx.HTTPError:
            raise ModelCallError("JobXray could not reach OpenRouter. Check the internet connection.") from None

        try:
            payload = json.loads(answer)
        except ValueError:
            payload = None
        # A provider's failure can also arrive inside a 200 reply.
        error = payload.get("error") if isinstance(payload, dict) else None
        status = response.status_code
        if status == 200 and isinstance(error, dict):
            code = error.get("code")
            status = code if isinstance(code, int) and code >= 400 else 502
        if status != 200:
            raise _failure(status, str(error or answer.decode("utf-8", "replace")))
        if not isinstance(payload, dict):
            raise ModelCallError("The model returned an unreadable answer. Try again.", retryable=True)
        return payload


def _failure(status: int, detail: str) -> ModelCallError:
    if status == 401:
        return ModelCallError("JobXray could not sign in to OpenRouter. Check the API key.")
    if status == 402:
        return ModelCallError("The OpenRouter account has no credit available for this request.")
    if status == 404 or (status == 400 and "model" in detail.lower()):
        return ModelGone("This AI model is not available.")
    if status == 429:
        if DAILY_CAP in detail:
            return ModelCallError(
                "JobXray's free daily model limit is used up (it resets at 00:00 UTC, 05:30 IST). Meanwhile, try the example."
            )
        return ModelCallError("The free model is busy right now. Try again in a minute.", retryable=True)
    return ModelCallError(f"OpenRouter returned an error ({status}). Try again.", retryable=status >= 500 or status == 408)


def _content(payload: dict[str, Any], cut_off: str) -> str:
    try:
        choice = payload["choices"][0]
        content = choice["message"]["content"] or ""
    except (KeyError, IndexError, TypeError):
        raise ModelCallError("The model returned an empty answer. Try again.", retryable=True) from None
    if choice.get("finish_reason") == "length":
        raise ModelCallError(cut_off, retryable=True)
    if not isinstance(content, str):
        raise ModelCallError("The model returned an unreadable answer. Try again.", retryable=True)
    return content.strip()


def parse_text_reply(payload: dict[str, Any]) -> str:
    return _content(payload, "The answer was cut off before it finished. Try a smaller screenshot.")


def parse_reply(payload: dict[str, Any], output_format: type[T]) -> T:
    """Validate the model's JSON against the schema. Anything else is an error, never a guess."""
    content = _content(payload, "The analysis was cut off before it finished. Try a shorter paste.")
    try:
        return output_format.model_validate_json(_FENCE.sub("", content))
    except ValidationError:
        raise ModelCallError("The model's answer did not match the expected format. Try again.", retryable=True) from None


def strict_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic's JSON schema with every object closed and every property required (strict mode)."""
    schema = copy.deepcopy(model.model_json_schema())

    def close(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                node["additionalProperties"] = False
                node["required"] = list(node["properties"].keys())
            node.pop("title", None)
            for value in node.values():
                close(value)
        elif isinstance(node, list):
            for item in node:
                close(item)

    close(schema)
    return schema
