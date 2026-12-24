"""Ask a company's own jobs platform for the role.

Careers landing pages rarely list single jobs. Many companies keep them on a jobs
platform with a public listing service. Only a board that the official site links
to is asked, so a scammer's board cannot stand in for the company's.
"""

import re
from urllib.parse import quote, urlsplit

from pydantic import BaseModel

from app.evidence.roles import role_in, role_words
from app.web.domains import host_of, on_domain
from app.web.scraper import FetchBudgetExceeded, PageLink, Scraper

MAX_BOARDS = 2


class Job(BaseModel):
    title: str
    url: str
    location: str = ""


def _first(path: str, skip: tuple[str, ...] = ()) -> str | None:
    parts = [p for p in path.split("/") if p and p not in skip and not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", p)]
    return parts[0] if parts and re.fullmatch(r"[\w.-]{1,80}", parts[0]) else None


def _board(url: str) -> tuple[str, ...] | None:
    """(platform, company id, ...) for a link to a jobs platform."""
    host, parts = host_of(url), urlsplit(url)
    if on_domain(host, ("greenhouse.io",)):
        named = re.search(r"[?&]for=([\w-]+)", url)
        token = named.group(1) if named else _first(parts.path, ("embed", "job_board"))
        return ("greenhouse", token) if token else None
    if host == "jobs.lever.co":
        token = _first(parts.path)
        return ("lever", token) if token else None
    if host == "jobs.ashbyhq.com":
        token = _first(parts.path)
        return ("ashby", token) if token else None
    if on_domain(host, ("smartrecruiters.com",)):
        token = _first(parts.path)
        return ("smartrecruiters", token) if token else None
    if on_domain(host, ("myworkdayjobs.com",)):
        token = _first(parts.path)
        return ("workday", host, token) if token else None
    if host == "amazon.jobs":
        return ("amazon", "amazon")
    return None


def _jobs(board: tuple[str, ...], role: str, scraper: Scraper) -> list[Job]:
    platform, token = board[0], board[1]
    words = " ".join(role_words(role))
    try:
        if platform == "greenhouse":
            data = scraper.fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{token}/jobs")
            return [Job(title=j["title"], url=j["absolute_url"], location=(j.get("location") or {}).get("name") or "") for j in (data or {}).get("jobs", [])]
        if platform == "lever":
            data = scraper.fetch_json(f"https://api.lever.co/v0/postings/{token}?mode=json")
            return [Job(title=j["text"], url=j["hostedUrl"], location=(j.get("categories") or {}).get("location") or "") for j in data or []]
        if platform == "ashby":
            data = scraper.fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{token}")
            return [Job(title=j["title"], url=j["jobUrl"], location=j.get("location") or "") for j in (data or {}).get("jobs", [])]
        if platform == "smartrecruiters":
            data = scraper.fetch_json(f"https://api.smartrecruiters.com/v1/companies/{token}/postings?limit=100&q={quote(words)}")
            return [
                Job(title=j["name"], url=f"https://jobs.smartrecruiters.com/{token}/{j['id']}", location=(j.get("location") or {}).get("city") or "")
                for j in (data or {}).get("content", [])
            ]
        if platform == "workday":
            tenant, site = token.split(".")[0], board[2]
            data = scraper.fetch_json(f"https://{token}/wday/cxs/{tenant}/{site}/jobs", {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": words})
            return [Job(title=j["title"], url=f"https://{token}/{site}{j['externalPath']}", location=j.get("locationsText") or "") for j in (data or {}).get("jobPostings", []) if j.get("title")]
        if platform == "amazon":
            data = scraper.fetch_json(f"https://www.amazon.jobs/en/search.json?base_query={quote(words)}&result_limit=50")
            return [Job(title=j["title"], url=f"https://www.amazon.jobs{j['job_path']}", location=j.get("normalized_location") or "") for j in (data or {}).get("jobs", [])]
    except (KeyError, TypeError, AttributeError, ValueError):  # the service changed its answer
        return []
    return []


def find_on_boards(role: str, links: list[PageLink], scraper: Scraper) -> Job | None:
    """The role on a jobs platform the official site links to, or None."""
    if not role_words(role):
        return None
    boards = list(dict.fromkeys(b for b in (_board(link.url) for link in links) if b))
    for board in boards[:MAX_BOARDS]:
        try:
            jobs = _jobs(board, role, scraper)
        except FetchBudgetExceeded:
            return None
        found = next((j for j in jobs if role_in(role, j.title)), None)
        if found:
            return found
    return None
