"""Search fallbacks for the official-site check. Plain code; search only points, pages decide.

1. discover_domain: when the model's proposed domain can't be established, search
   for the company's website and run the same identity checks on what comes back.
   A domain found this way still has to pass every check; the message itself is
   never a source of the domain, so a scammer can't vouch for their own site.
2. find_listing: when the careers pages don't show the role, search the official
   site for it, then read the page (in a browser if it needs JavaScript). Only a
   page that really shows the role counts; a search snippet alone never does.
See spec.md > Components > Backend > app/investigation/lookup.py.
"""

import re

from pydantic import BaseModel

from app.evidence.roles import role_in, role_words
from app.investigation.observe import inspectable
from app.investigation.plan import DomainCheck, _company_tokens, check_domain, clean_domain
from app.web import reputation
from app.web.domains import HOSTING_PLATFORMS, JOB_PLATFORMS, on_domain, registrable, same_company
from app.web.scraper import FetchBudgetExceeded, FetchResult, Scraper
from app.web.search import Search, SearchBudgetExceeded

# Sites that write about companies rather than being them.
NOT_A_COMPANY_SITE = (
    *JOB_PLATFORMS, *HOSTING_PLATFORMS, "facebook.com", "instagram.com", "twitter.com", "x.com", "youtube.com",
    "wikipedia.org", "ambitionbox.com", "crunchbase.com", "zaubacorp.com", "tofler.in", "justdial.com",
    "quora.com", "reddit.com", "medium.com", "bloomberg.com", "zoominfo.com", "economictimes.indiatimes.com",
)
MAX_DOMAIN_CANDIDATES = 2
MAX_LISTING_PAGES = 2


class ListingFinding(BaseModel):
    verified: bool
    url: str
    excerpt: str | None = None
    observation: str
    page_text: str = ""  # what the listing says, for the location check


def _acronym(company: str) -> str:
    return "".join(w[0] for w in re.findall(r"[a-z0-9]+", company.lower()) if len(w) > 2)


def _names_company(host: str, company: str) -> bool:
    label = registrable(host).split(".")[0]
    tokens = [t for t in _company_tokens(company) if len(t) >= 3]
    acronym = _acronym(company)
    return any(t in label for t in tokens) or (len(acronym) >= 2 and label == acronym)


def domain_candidates(answer, company: str, tried: str | None) -> list[str]:
    """Websites from the results that are plausibly the company's own, best first."""
    urls = ([answer.website] if answer.website else []) + [r.url for r in answer.results]
    seen = {registrable(tried)} if tried else set()
    out: list[str] = []
    for url in urls:
        host = clean_domain(url)
        if not host or on_domain(host, NOT_A_COMPANY_SITE):
            continue
        base = registrable(host)
        if base in seen or not _names_company(host, company):
            continue
        seen.add(base)
        out.append(base)  # the company's homepage lives at the main domain, not at erp. or jobs.
    return out[:MAX_DOMAIN_CANDIDATES]


def discover_domain(company: str, tried: str | None, scraper: Scraper, search: Search, message_domains: set[str] = frozenset()) -> DomainCheck | None:
    """An established official domain found through search, or None."""
    try:
        answer = search.search(f"\"{company}\" official website")  # quoted: exact name, not a lookalike word
    except SearchBudgetExceeded:
        return None
    if answer is None:
        return None
    for host in domain_candidates(answer, company, tried):
        try:
            vouch = reputation.look_up(company, host)
            if not vouch.independent and answer.website and registrable(clean_domain(answer.website) or "") == host:
                vouch = vouch.model_copy(update={"independent": True, "source": "Google's company panel"})
            check = check_domain(host, company, scraper, vouch, host in message_domains)
        except FetchBudgetExceeded:
            return None
        if check.established:
            return check
    return None


def _read(url: str, scraper: Scraper) -> FetchResult | None:
    try:
        page = scraper.fetch(url)
        if not inspectable(page) and scraper.can_render:
            page = scraper.fetch_rendered(page.url if page.ok else url)
        return page
    except FetchBudgetExceeded:
        return None


def find_listing(role: str, domain: str, scraper: Scraper, search: Search) -> ListingFinding | None:
    """The role on a page of the official site, found through search and confirmed by reading the page."""
    if not role_words(role):
        return None
    try:
        answer = search.search(f"site:{registrable(domain)} {role}")
    except SearchBudgetExceeded:
        return None
    if answer is None:
        return None
    hits = [
        r for r in answer.results
        if same_company(r.url, domain) and role_in(role, f"{r.title}\n{r.snippet}")
    ]
    seen_only: str | None = None
    for hit in hits[:MAX_LISTING_PAGES]:
        page = _read(hit.url, scraper)
        if page is None:
            break
        # A result that redirects somewhere else is not a page of the official site.
        passage = role_in(role, page.text) if page.ok and same_company(page.url, domain) else None
        if passage:
            return ListingFinding(
                verified=True,
                url=page.url,
                excerpt=passage,
                page_text=page.text,
                observation="Found through a web search of the official site, then confirmed by reading the page.",
            )
        seen_only = seen_only or hit.url
    if seen_only:
        return ListingFinding(
            verified=False,
            url=seen_only,
            observation=(
                "A web search shows this role on the official site, but the page itself did not confirm it, "
                "so it does not count as verification."
            ),
        )
    return None
