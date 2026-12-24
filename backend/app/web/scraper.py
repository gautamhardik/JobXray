"""Fetch a page, keep its readable text and links, never raise on failure.

Every fetch counts against the per-investigation budget (MAX_FETCHES) and the
investigation's clock. Address checks and size limits are in app/web/fetch.py.
"""

import json
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin

from pydantic import BaseModel, Field

from app.config import MAX_FETCHES, MAX_RENDERED_FETCHES, RENDER_PAGES
from app.limits import Deadline
from app.web import fetch
from app.web.fetch import RawResponse, Refused, TooLarge, is_public_url
from app.web.page import parse, tidy_url

PAGE_TEXT_LIMIT = 40_000
MAX_REDIRECTS = 4
WEB_PAGE_TYPES = ("html", "text/plain", "xml")


class FetchBudgetExceeded(Exception):
    """Raised instead of a fetch that would exceed the budget or the clock."""


class PageLink(BaseModel):
    url: str
    text: str


class FetchResult(BaseModel):
    requested_url: str
    url: str
    ok: bool
    status: int | None = None
    title: str | None = None
    text: str = ""
    links: list[PageLink] = Field(default_factory=list)
    failure: str | None = None
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


def _render(url: str) -> RawResponse:
    from app.web.browser import render

    return render(url)


class Scraper:
    """One instance per investigation, so the counters are per investigation."""

    def __init__(
        self,
        max_fetches: int = MAX_FETCHES,
        get: Callable[[str], RawResponse] | None = None,
        guard: Callable[[str], tuple[bool, str]] = is_public_url,
        render: Callable[[str], RawResponse] | None | str = "default",
        max_rendered: int = MAX_RENDERED_FETCHES,
        robots: Callable[[str], bool] | None = None,
        deadline: Deadline | None = None,
    ):
        self.max_fetches = max_fetches
        self.fetches = 0
        self.rendered = 0
        self.max_rendered = max_rendered
        self.deadline = deadline
        self._live = get is None
        self._get = get or fetch.request
        self._guard = guard
        self._robots = robots or (fetch.robots_allow if get is None else lambda url: True)
        # Looked up when called, so tests can swap the real browser out.
        self._render = (lambda url: _render(url)) if render == "default" and RENDER_PAGES else (None if render == "default" else render)

    @property
    def remaining(self) -> int:
        return 0 if self.deadline and self.deadline.passed else self.max_fetches - self.fetches

    @property
    def can_render(self) -> bool:
        return self._render is not None and self.rendered < self.max_rendered and self.remaining > 0

    def _spend(self) -> None:
        if self.remaining <= 0:
            raise FetchBudgetExceeded(f"Fetch budget of {self.max_fetches} or the time limit reached.")
        self.fetches += 1

    def fetch_rendered(self, url: str) -> FetchResult:
        """Read a page in a real browser. Counts against both budgets."""
        if not self.can_render:
            raise FetchBudgetExceeded("Browser-fetch budget reached.")
        self._spend()
        self.rendered += 1
        allowed, reason = self._guard(url)
        if not allowed:
            return _failed(url, url, reason)
        try:
            response = self._render(url)
        except Exception:  # browser launch, navigation timeout, crash
            return _failed(url, url, "The page could not be opened in the browser.")
        allowed, reason = self._guard(response.url or url)
        if not allowed:
            return _failed(url, response.url, reason)
        return _result(url, response.url or url, response)

    def fetch(self, url: str, from_person: bool = False) -> FetchResult:
        """from_person: the person pasted this very link, so it is their request and robots.txt does not apply."""
        self._spend()
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            allowed, reason = self._guard(current)
            if not allowed:
                return _failed(url, current, reason)
            if not from_person and not self._robots(current):
                return _failed(url, current, "The site asks automated readers not to open this page.")
            try:
                response = self._get(current)
            except Refused as refused:
                return _failed(url, current, str(refused))
            except TooLarge:
                return _failed(url, current, "The page is too large to read.")
            except Exception:  # DNS, TLS, timeout, connection errors
                return _failed(url, current, "The page could not be reached.")
            if response.status in (301, 302, 303, 307, 308) and response.headers.get("location"):
                try:
                    current = tidy_url(urljoin(current, response.headers["location"]))
                except ValueError:
                    return _failed(url, current, "The page redirected to an address that is not valid.")
                continue
            return _result(url, current, response)
        return _failed(url, current, "The page redirected too many times.")

    def fetch_json(self, url: str, body: dict | None = None) -> Any | None:
        """A public jobs API, or None when it does not answer. Counts as a fetch."""
        self._spend()
        if not self._live or not self._guard(url)[0]:
            return None
        try:
            headers = {"Accept": "application/json", **({"Content-Type": "application/json"} if body is not None else {})}
            response = fetch.request(
                url, "GET" if body is None else "POST", headers, None if body is None else json.dumps(body).encode(), fetch.MAX_JSON_BYTES
            )
            return json.loads(response.body) if response.status == 200 else None
        except Exception:
            return None


def _failed(requested: str, url: str, failure: str, status: int | None = None) -> FetchResult:
    return FetchResult(requested_url=requested, url=url, ok=False, status=status, failure=failure)


def _result(requested: str, url: str, response: RawResponse) -> FetchResult:
    if response.status >= 300:
        return _failed(requested, url, f"The site refused or blocked the request (HTTP {response.status}).", response.status)
    content_type = response.headers.get("content-type", "").lower()
    if content_type and not any(t in content_type for t in WEB_PAGE_TYPES):
        kind = "a PDF" if "pdf" in content_type else "an image" if content_type.startswith("image/") else "a file"
        return _failed(requested, url, f"The link opens {kind}, not a web page.", response.status)
    title, text, links = parse(fetch.decode(response), url)
    return FetchResult(
        requested_url=requested, url=tidy_url(url), ok=True, status=response.status, title=title,
        text=text[:PAGE_TEXT_LIMIT], links=[PageLink(url=u, text=t) for u, t in links],
    )
