"""Protections every request passes through: a body size limit and response headers."""

import asyncio
import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send

HEADERS = [
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"cache-control", b"no-store"),
    (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'"),
    (b"strict-transport-security", b"max-age=31536000"),
]


class SafeHeaders:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        docs = scope["path"] in ("/docs", "/openapi.json")  # only served with ENABLE_DOCS=1

        async def with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message["headers"], *(h for h in HEADERS if not (docs and h[0] == b"content-security-policy"))]}
            await send(message)

        await self.app(scope, receive, with_headers)


BODY_SECONDS = 45
MAX_BODIES_AT_ONCE = 24  # each may hold a few MB while it arrives


class BodyLimit:
    """Refuse a body that is too large while it arrives, before it fills memory."""

    reading = 0

    def __init__(self, app: ASGIApp, max_bytes: int):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS", "DELETE"):
            return await self.app(scope, receive, send)
        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > self.max_bytes:
            return await self._refuse(send)
        if BodyLimit.reading >= MAX_BODIES_AT_ONCE:
            return await self._refuse(send, 503, "JobXray is busy. Try again in a moment.")
        parts: list[bytes] = []
        size, more = 0, True
        BodyLimit.reading += 1
        try:
            async with asyncio.timeout(BODY_SECONDS):  # a sender that stalls does not hold memory for ever
                while more:
                    message = await receive()
                    if message["type"] == "http.disconnect":
                        return None
                    size += len(message.get("body", b""))
                    if size > self.max_bytes:
                        return await self._refuse(send)
                    parts.append(message.get("body", b""))
                    more = message.get("more_body", False)
        except TimeoutError:
            return await self._refuse(send, 408, "The request took too long to arrive.")
        finally:
            BodyLimit.reading -= 1
        body, sent = b"".join(parts), False
        parts.clear()

        async def replay() -> Message:
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}

        await self.app(scope, replay, send)

    async def _refuse(self, send: Send, status: int = 413, detail: str = "That is too large to investigate. Use fewer or smaller screenshots.") -> None:
        body = json.dumps({"detail": detail}).encode()
        await send({"type": "http.response.start", "status": status, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})
