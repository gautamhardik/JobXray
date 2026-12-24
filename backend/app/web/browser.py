"""Read a page after its JavaScript has run, in headless Chromium.

The browser has no network of its own: it is pointed at a proxy that does not
exist, and every request it makes is answered by app/web/fetch.py, which checks
the address and connects only to the address it checked.

It runs in a process of its own. A page can keep a browser busy for ever, and a
process can be stopped from outside where a thread cannot.
"""

import base64
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urljoin

from app.web import fetch

WAIT_MS = 3500
TIMEOUT_MS = 20_000
HARD_SECONDS = 45  # the whole render, after which the process is stopped
TURN_SECONDS = 60  # how long one render waits for another to finish
MAX_REQUESTS = 60  # what one page may ask for
_SKIPPED = {"image", "media", "font", "stylesheet", "websocket", "eventsource", "ping", "manifest"}
_DROP = {"host", "content-length", "connection", "user-agent", "accept-encoding"}
_one_at_a_time = threading.Semaphore(1)  # a browser needs a few hundred MB
_seen = {"requests": 0, "document": None}  # in the rendering process: one page's requests, and where its document really came from


def answer(route) -> None:
    """Fetch what the browser asked for, following redirects ourselves so every hop is checked."""
    asked = route.request
    if asked.url.startswith(("data:", "blob:")):
        return route.continue_()
    _seen["requests"] += 1
    if asked.resource_type in _SKIPPED or _seen["requests"] > MAX_REQUESTS:
        return route.abort()
    headers = {k: v for k, v in asked.headers.items() if k not in _DROP and not k.startswith(("sec-", ":"))}
    url, method, data = asked.url, asked.method, asked.post_data_buffer
    try:
        for _ in range(5):
            got = fetch.request(url, method, headers, data, timeout=10)
            target = got.headers.get("location")
            if got.status not in (301, 302, 303, 307, 308) or not target:
                break
            url = urljoin(url, target)  # a relative address keeps its own query, not the old one
            if got.status in (301, 302, 303):
                method, data = "GET", None
        if getattr(asked, "resource_type", "") == "document" and _is_top(asked):
            _seen["document"] = url  # the browser still shows the first address; this is the one that answered
        kept = {k: v for k, v in got.headers.items() if k not in ("content-encoding", "content-length", "transfer-encoding")}
        return route.fulfill(status=got.status, headers=kept, body=got.body)
    except Exception:  # refused, too large, timed out: the page simply does not get it
        return route.abort()


def _is_top(asked) -> bool:
    try:
        return asked.frame.parent_frame is None
    except Exception:
        return False


def _render_here(url: str) -> dict:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=True, proxy={"server": "http://127.0.0.1:9"},
            chromium_sandbox=os.getenv("BROWSER_SANDBOX") == "1",  # needs a host that allows it; containers usually do not
            args=["--force-webrtc-ip-handling-policy=disable_non_proxied_udp", "--host-resolver-rules=MAP * ~NOTFOUND"],
        )
        try:
            context = browser.new_context(service_workers="block", accept_downloads=False, locale="en-US")
            context.route("**/*", answer)
            context.route_web_socket("**/*", lambda socket: socket.close())
            page = context.new_page()
            response = page.goto(url, wait_until="commit", timeout=TIMEOUT_MS)
            end = time.monotonic() + WAIT_MS / 1000
            while time.monotonic() < end:
                page.wait_for_timeout(250)
            html = page.content()
            return {"url": _seen["document"] or page.url, "status": response.status if response else 200, "html": base64.b64encode(html.encode()).decode()}
        finally:
            browser.close()


def _stop(process: subprocess.Popen) -> None:
    """End the rendering process and the browser it started."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, timeout=15, check=False)  # noqa: S603, S607
        else:
            os.killpg(process.pid, 9)
    except (OSError, subprocess.SubprocessError):
        process.kill()
    process.wait(timeout=10)


def render(url: str) -> fetch.RawResponse:
    if not _one_at_a_time.acquire(timeout=TURN_SECONDS):
        raise TimeoutError("another page is still being rendered")
    try:
        process = subprocess.Popen(  # noqa: S603 - our own module, and the address is one argument, never a shell line
            [sys.executable, "-m", "app.web.browser", url], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            cwd=Path(__file__).resolve().parents[2], start_new_session=os.name != "nt",
            # The browser opens pages a stranger chose, so it is not handed the keys. Empty, not absent: .env must not refill them.
            env={**os.environ, "OPENROUTER_API_KEY": "", "SERPAPI_API_KEY": "", "DATABASE_URL": ""},
        )
        try:
            out, _ = process.communicate(timeout=HARD_SECONDS)
        except subprocess.TimeoutExpired:
            _stop(process)
            raise TimeoutError("the page took too long to render") from None
        if process.returncode != 0:
            raise RuntimeError("the page could not be rendered")
        got = json.loads(out)
        return fetch.RawResponse(got["url"], got["status"], {"content-type": "text/html; charset=utf-8"}, base64.b64decode(got["html"]))
    finally:
        _one_at_a_time.release()


if __name__ == "__main__":
    sys.stdout.write(json.dumps(_render_here(sys.argv[1])))
