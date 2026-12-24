"""Call 2 and the official-domain check.

The model only proposes a domain. Code decides whether it is established, from
several first-party identity signals on the fetched site; a company-name match
alone never establishes it. Then code discovers careers or jobs pages.
See spec.md > Components > Backend > app/investigation/plan.py.
"""

import re
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import BaseModel

from app.investigation.extract import CheckedExtraction
from app.llm.llm_client import LLMClient
from app.text import fence
from app.web.domains import ATS_HOSTS, CAREERS_SITES, HOSTING_PLATFORMS, host_of, label_of, on_domain, registrable, same_company, same_site
from app.web.reputation import Vouch
from app.web.scraper import FetchBudgetExceeded, FetchResult, Scraper

PROMPT = (Path(__file__).parent.parent / "prompts" / "plan.md").read_text(encoding="utf-8")

LOOKALIKE_WORDS = re.compile(r"(career|careers|jobs|job|hiring|recruit|recruitment|hr|intern|internship|offer|apply|onboarding|joining)")
CAREER_WORDS = re.compile(r"career|\bjobs?\b|join[- ]?us|work[- ]with[- ]us|hiring", re.I)
# Weaker hints, used only when no link matches CAREER_WORDS.
CAREER_FALLBACK_WORDS = re.compile(r"internship|graduates|early[- ]careers|opportunit", re.I)
ABOUT_WORDS = re.compile(r"about|contact|company|who[- ]we[- ]are|investor|press|newsroom", re.I)

class PlanProposal(BaseModel):
    official_domain: str | None
    questions: list[str]


class DomainSignal(BaseModel):
    name: str
    passed: bool
    detail: str


class DomainCheck(BaseModel):
    domain: str | None
    established: bool
    signals: list[DomainSignal]
    homepage: FetchResult | None = None
    probed_careers: list[FetchResult] = []  # careers pages found at a usual address, already fetched
    reason: str
    trusted: bool = False  # something outside the site itself supports it, so it can back a PROCEED
    outside_view: str = ""  # what outside sources say, in one sentence
    sisters: list[str] = []  # other sites the homepage presents as the company's own careers site


def propose(extraction: CheckedExtraction, client: LLMClient) -> PlanProposal:
    claims = "\n".join(f"- {c.kind}: {c.value}" for c in extraction.claims)
    user = (
        fence("claimed_company", extraction.company or "") + "\n"
        + fence("claimed_role", extraction.role or "not stated") + "\n"
        + fence("other_claims", claims)
    )
    proposal = client.structured(system=PROMPT, user=user, output_format=PlanProposal)
    proposal.official_domain = clean_domain(proposal.official_domain)
    return proposal


def clean_domain(value: str | None) -> str | None:
    if not value:
        return None
    value = value.strip().lower()
    host = host_of(value)
    return host if re.fullmatch(r"(?:[\w-]+\.)+[\w-]{2,}", host) else None


def _company_tokens(company: str) -> list[str]:
    stop = {"pvt", "ltd", "limited", "inc", "llc", "the", "and", "of", "private", "technologies", "technology", "solutions", "services", "group", "india", "global"}
    # Department words that come with a recruiter's signature ("Amazon HR"), not part of the company's name.
    stop |= {"hr", "team", "careers", "career", "recruitment", "recruiting", "talent", "acquisition", "hiring", "department"}
    words = [w for w in re.findall(r"[a-z0-9]+", company.lower()) if w not in stop and len(w) > 1]
    if words:
        return words
    # Acronyms like "TCS" from "Tata Consultancy Services"
    return [w for w in re.findall(r"[a-z0-9]+", company.lower()) if len(w) > 1]


def _word(token: str, text: str) -> bool:
    """token at the start of a word, so "ola" is not found in "Motorola"."""
    return bool(re.search(rf"\b{re.escape(token)}", text))


def _outside_view(vouch: Vouch) -> str:
    age = ""
    if vouch.age_days is not None:
        years = vouch.age_days // 365
        age = f"The domain was registered {'about ' + str(years) + ' years' if years >= 2 else str(vouch.age_days) + ' days'} ago."
    named = f"{vouch.source} names this as the company's website." if vouch.independent else "No outside source names this as the company's website."
    return f"{named} {age}".strip()


def check_domain(domain: str | None, company: str, scraper: Scraper, vouch: Vouch | None = None, in_message: bool = False) -> DomainCheck:
    """vouch: what outside sources say. in_message: the message under investigation points at this very domain."""
    vouch = vouch or Vouch()
    if not domain:
        return DomainCheck(domain=None, established=False, signals=[], reason="No official domain could be proposed for this company.")

    base = registrable(domain)
    host_label = base.split(".")[0]
    lookalike = (
        on_domain(domain, HOSTING_PLATFORMS)
        or ("-" in host_label and bool(LOOKALIKE_WORDS.search(host_label)))
    )
    if lookalike:
        signal = DomainSignal(name="Not a look-alike or hosting domain", passed=False, detail=f"{domain} looks like a hosting or recruitment look-alike domain.")
        return DomainCheck(domain=domain, established=False, signals=[signal], reason="The proposed domain looks like a look-alike, not a company's own site.")

    if in_message and not vouch.independent:
        signal = DomainSignal(name="Known apart from the message", passed=False, detail=f"Only the message points to {domain}.")
        return DomainCheck(
            domain=domain, established=False, signals=[signal], outside_view=_outside_view(vouch),
            reason=f"Only the message itself points to {domain}, and a message cannot vouch for its own website.",
        )

    trust = {"trusted": vouch.trusted(in_message), "outside_view": _outside_view(vouch)}
    homepage = scraper.fetch(f"https://{domain}/")
    if not homepage.ok and homepage.status is None and domain == base and scraper.remaining > 6:
        with_www = scraper.fetch(f"https://www.{domain}/")  # some sites answer only there
        homepage = with_www if with_www.ok else homepage
    if homepage.ok and registrable(host_of(homepage.url)) != base:
        # What another site says is not this company's word, however the visitor got there.
        homepage = homepage.model_copy(update={"ok": False, "failure": f"The homepage sends visitors to another site ({host_of(homepage.url)})."})
    signals = [DomainSignal(name="Not a look-alike or hosting domain", passed=True, detail=f"{domain} is not a hosting platform or recruitment look-alike.")]
    if not homepage.ok:
        signals.append(DomainSignal(name="Homepage reachable", passed=False, detail=homepage.failure or "Not reachable."))
        if vouch.independent:  # big sites often turn automated readers away
            return DomainCheck(
                domain=domain, established=True, signals=signals, homepage=homepage, probed_careers=probe_careers(domain, scraper),
                reason="Confirmed from outside, but its homepage could not be read.", **trust,
            )
        return DomainCheck(domain=domain, established=False, signals=signals, homepage=homepage, reason="The official site could not be reached.")
    signals.append(DomainSignal(name="Homepage reachable", passed=True, detail=f"{homepage.url} returned HTTP {homepage.status}."))

    tokens = _company_tokens(company)
    title = (homepage.title or "").lower()
    body = homepage.text.lower()
    acronym = "".join(w[0] for w in re.findall(r"[a-z0-9]+", company.lower()) if len(w) > 2)
    identity = (
        all(_word(t, title) or _word(t, body) for t in tokens)
        and (any(_word(t, title) for t in tokens) or sum(len(re.findall(rf"\b{re.escape(t)}", body)) for t in tokens) >= 2 or (len(acronym) >= 2 and acronym in host_label))
    )
    signals.append(DomainSignal(name="Company identity on the site", passed=identity, detail=f"Looked for {', '.join(tokens) or company} in the title and page text."))

    links = homepage.links
    own = [link for link in links if same_site(link.url, domain)]
    share = len(own) / len(links) if links else 0.0
    signals.append(DomainSignal(name="Links stay on the same site", passed=share >= 0.5, detail=f"{len(own)} of {len(links)} links stay on {base}."))

    careers = career_links(homepage, domain)
    probed = [] if careers else probe_careers(domain, scraper)
    found = careers[0] if careers else (probed[0].url if probed else None)
    signals.append(DomainSignal(name="Careers or jobs section", passed=bool(found), detail=found or "No careers or jobs page found on the site."))

    about = any(ABOUT_WORDS.search(f"{link.text} {link.url}") for link in own)
    signals.append(DomainSignal(name="About or contact information", passed=about, detail="Found an about or contact link." if about else "No about or contact link found."))

    supporting = sum(s.passed for s in signals[3:])
    agree = identity and supporting >= 2
    established = agree or vouch.independent
    reason = (
        "Several first-party identity signals agree."
        if agree
        else "Confirmed from outside, although the homepage itself shows few signs."
        if established
        else "Not enough first-party identity signals agree, so the official site is not established."
    )
    return DomainCheck(domain=domain, established=established, signals=signals, homepage=homepage, probed_careers=probed, reason=reason, sisters=sister_sites(homepage, domain), **trust)


def probe_careers(domain: str, scraper: Scraper) -> list[FetchResult]:
    """Big companies often keep jobs off the homepage (careers.google.com). Try the usual addresses."""
    base = registrable(domain)
    for url in (f"https://careers.{base}/", f"https://{domain}/careers"):
        try:
            page = scraper.fetch(url)
        except FetchBudgetExceeded:
            return []
        if page.ok and same_site(page.url, domain) and CAREER_WORDS.search(page.url):
            return [page]
    return []


def sister_sites(homepage: FetchResult, domain: str) -> list[str]:
    """A careers link on the official homepage to another site that carries the company's name (flipkartcareers.com)."""
    name = label_of(domain)
    return list(dict.fromkeys(
        registrable(host_of(link.url)) for link in homepage.links
        if len(name) >= 3 and name in label_of(host_of(link.url)) and CAREER_WORDS.search(f"{link.text} {link.url}") and not same_site(link.url, domain)
    ))


def normalize_url(url: str) -> str:
    """Drop default ports, fragments, trailing slashes and .html, so the same page is fetched once."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
        if parts.port and parts.port not in (80, 443):
            host = f"{host}:{parts.port}"
    except ValueError:
        return url
    path = parts.path.rstrip("/").removesuffix(".html").removesuffix(".htm")
    query = f"?{parts.query}" if parts.query else ""
    return f"{parts.scheme}://{host}{path}{query}"


def career_links(homepage: FetchResult, domain: str, limit: int = 2) -> list[str]:
    """Careers or jobs links on the official homepage: same site or a known jobs platform."""

    sisters = sister_sites(homepage, domain)

    def candidates(pattern: re.Pattern) -> list[str]:
        found: list[str] = []
        seen: set[str] = set()
        for link in homepage.links:
            on_site = same_company(link.url, domain) or registrable(host_of(link.url)) in sisters
            on_ats = on_domain(host_of(link.url), ATS_HOSTS)
            key = normalize_url(link.url)
            if (on_site or on_ats) and pattern.search(f"{link.text} {link.url}") and key not in seen:
                seen.add(key)
                found.append(link.url)
            if len(found) >= limit:
                break
        return found

    known = CAREERS_SITES.get(registrable(domain))
    return ([known] if known else []) or candidates(CAREER_WORDS) or candidates(CAREER_FALLBACK_WORDS)
