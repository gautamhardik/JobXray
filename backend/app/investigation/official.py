"""The official-site check: calls 2 and 3, and the fetches between them.

Order: establish the company's site, read its careers pages, ask its jobs
platform, let the model report what the pages say, and search only if all that
did not show the role. The model points; code confirms (app/evidence/roles.py).
Every outcome lands in the ledger.
"""

import re

from pydantic import BaseModel

from app.evidence.ledger import Ledger, Status
from app.evidence.roles import role_in
from app.evidence.status import OfficialCheck, opportunity_status
from app.investigation.extract import CheckedExtraction
from app.investigation.lookup import discover_domain, find_listing
from app.investigation.observe import CheckedObservations, inspectable, observe
from app.investigation.pagechecks import MessageFacts, policy_records, quote_contradicts
from app.investigation.plan import DomainCheck, PlanProposal, career_links, check_domain, normalize_url, propose
from app.investigation.progress import Progress
from app.llm.llm_client import LLMClient, ModelBudgetExceeded, ModelCallError
from app.web import reputation
from app.web.domains import ATS_HOSTS, CAREERS_SITES, host_of, on_domain, registrable, same_company
from app.web.jobboards import find_on_boards
from app.web.scraper import FetchBudgetExceeded, FetchResult, PageLink, Scraper
from app.web.search import Search

JOB_LIST_LINK = re.compile(
    r"\b(?:search|view|browse|see|explore|find|all|open|current|latest)\b[^/]{0,25}\b(?:jobs?|openings?|positions?|roles?|vacanc\w+|opportunit\w+)\b|job-?search|search-?jobs|/openings|/jobs/?$|current-openings", re.I
)


class OfficialOutcome(BaseModel):
    status: Status
    policy_contradiction: bool = False
    dropped_quotes: int = 0
    domain_established: bool = False
    domain: str | None = None  # set only when the official domain is established
    trusted: bool = False  # something outside the company's own site supports the domain
    outside_view: str = ""
    sisters: list[str] = []
    listing_text: str = ""  # the page or listing that confirmed the role
    links: list[PageLink] = []  # official links not yet read, offered to the self-challenge
    notes: list[str] = []


def opportunity_claim(extraction: CheckedExtraction) -> str:
    return f"{extraction.role or 'This opportunity'} is offered by {extraction.company or 'the named company'}"


def establish_domain(
    extraction: CheckedExtraction, proposed: str | None, message_domains: set[str], scraper: Scraper, search: Search
) -> tuple[DomainCheck, str]:
    """The company's site and how it was found. A domain the message mentions needs outside support."""
    company = extraction.company or ""
    vouch = reputation.look_up(company, proposed)
    suggested = vouch.suggestion if vouch.suggestion and registrable(vouch.suggestion) != registrable(proposed or "x.invalid") else None
    first: DomainCheck | None = None
    # An outside source that names a different site is believed over the model.
    for domain, how in ((suggested, "Found through an outside listing of the company. "), (proposed, "")):
        if not domain:
            continue
        support = reputation.look_up(company, domain) if domain == suggested else vouch
        if suggested and domain == proposed:
            continue
        check = check_domain(domain, company, scraper, support, registrable(domain) in message_domains)
        if check.established:
            return check, how
        first = first or check
    found = discover_domain(company, proposed, scraper, search, message_domains)
    if found is not None:
        return found, "Found through a web search for the company. "
    return first or check_domain(None, company, scraper), ""


def challenge_links(pages: list[FetchResult], domain: str, limit: int = 25) -> list[PageLink]:
    """Official or jobs-platform links from the official pages that were not already fetched."""
    seen = {normalize_url(p.url) for p in pages} | {normalize_url(p.requested_url) for p in pages}
    links: list[PageLink] = []
    for page in pages:
        for link in page.links:
            key = normalize_url(link.url)
            if key in seen or not (same_company(link.url, domain) or on_domain(host_of(link.url), ATS_HOSTS)):
                continue
            seen.add(key)
            links.append(link)
            if len(links) >= limit:
                return links
    return links


def read_careers(domain: DomainCheck, role: str | None, scraper: Scraper) -> list[FetchResult]:
    """The careers pages, in a browser where they need JavaScript, plus one page of openings if they link to it."""
    careers: list[FetchResult] = list(domain.probed_careers)

    def read(url: str) -> FetchResult:
        page = scraper.fetch(url)
        if not inspectable(page) and (page.ok or page.status in (403, 429, 503)) and scraper.can_render:
            rendered = scraper.fetch_rendered(page.url)
            if inspectable(rendered):
                return rendered
        return page

    try:
        careers = [scraper.fetch_rendered(p.url) if p.ok and not inspectable(p) and scraper.can_render else p for p in careers]
        for url in career_links(domain.homepage, domain.domain or "") if domain.homepage else []:
            if all(normalize_url(url) not in (normalize_url(p.url), normalize_url(p.requested_url)) for p in careers):
                careers.append(read(url))
        if role and not any(role_in(role, p.text) for p in careers) and scraper.remaining >= 5:
            read_already = {normalize_url(u) for p in careers for u in (p.url, p.requested_url)}
            openings = next(
                (link.url for p in careers for link in p.links
                 if JOB_LIST_LINK.search(f"{link.text} {link.url}") and normalize_url(link.url) not in read_already
                 and same_company(link.url, domain.domain or "")), None,
            )
            if openings:
                careers.append(read(openings))
    except FetchBudgetExceeded:
        pass
    return careers


def check_official_sources(
    extraction: CheckedExtraction,
    client: LLMClient,
    scraper: Scraper,
    ledger: Ledger,
    progress: Progress,
    search: Search,
    facts: MessageFacts,
    message_domains: set[str],
) -> OfficialOutcome:
    claim = opportunity_claim(extraction)

    def unknown(observation: str, outcome: OfficialOutcome | None = None, **source) -> OfficialOutcome:
        source = source or {"source_type": "none", "reliability": "unknown"}
        ledger.add(claim_id="opportunity", claim=claim, observation=observation, status="unknown", **source)
        for key in ("domain", "official_pages"):
            if not any(s.key == key and s.state in ("done", "skipped") for s in progress.snapshot()):
                progress.skip(key, observation)
        return outcome or OfficialOutcome(status="unknown")

    progress.start("domain")
    if not extraction.company:
        return unknown("No company is named, so no official source can be checked.")
    notes: list[str] = []
    try:
        proposal = propose(extraction, client)  # call 2
    except (ModelCallError, ModelBudgetExceeded):
        proposal = PlanProposal(official_domain=None, questions=[])  # outside sources may still know the site
        notes.append("The AI model did not answer every step, so parts of the official-site check may be missing.")
    try:
        domain, how = establish_domain(extraction, proposal.official_domain, message_domains, scraper, search)
    except FetchBudgetExceeded:
        return unknown("The page-fetch budget ran out before the official site was checked.")

    ledger.add(
        claim_id="official_domain",
        claim=f"Official website of {extraction.company}" + (f": {domain.domain}" if domain.domain else ""),
        source_type="official_page" if domain.established and domain.homepage else "none",
        source_url=domain.homepage.url if domain.homepage else None,
        reliability="official" if domain.established else "unknown",
        observation=" ".join(p for p in (
            how.strip(), domain.reason, domain.outside_view, "; ".join(f"{'✓' if s.passed else '✗'} {s.name}" for s in domain.signals),
        ) if p),
        status="verified" if domain.established else "unknown",
    )
    if not domain.established or domain.homepage is None:
        outcome = OfficialOutcome(status="unknown", notes=notes)
        return unknown("The company's official website could not be established, so the opportunity could not be checked against it.", outcome)
    progress.done("domain", domain.domain)

    progress.start("official_pages")
    careers = read_careers(domain, extraction.role, scraper)
    readable: list[FetchResult] = []
    for page in careers:
        # A careers link that ended on somebody else's site is not an official page.
        official = same_company(page.url, domain.domain or "") or on_domain(host_of(page.url), ATS_HOSTS) or registrable(host_of(page.url)) in domain.sisters
        if official and inspectable(page) and all(page.text != r.text for r in readable):
            readable.append(page)  # the same page under two addresses is read once
    official_pages = [p for p in [domain.homepage, *careers] if p.ok and (p is domain.homepage or p in readable)]
    outcome = OfficialOutcome(
        status="unknown", domain_established=True, domain=domain.domain, trusted=domain.trusted, outside_view=domain.outside_view,
        sisters=domain.sisters, links=challenge_links(official_pages, domain.domain or ""), notes=notes,
    )

    def verified(url: str, excerpt: str | None, observation: str, listing_text: str) -> None:
        outcome.status, outcome.listing_text = "verified", listing_text
        ledger.add(
            claim_id="opportunity", claim=claim, source_type="official_page", source_url=url, excerpt=excerpt, reliability="official",
            observation=observation, supports_or_contradicts="supports", status="verified",
        )

    # The role, looked for by code: on the pages, then on the company's jobs platform.
    if extraction.role:
        page, passage = next(((p, found) for p in readable if (found := role_in(extraction.role, p.text))), (None, None))
        if page:
            verified(page.url, passage, "The company's official careers pages list this opportunity.", page.text)
        else:
            known = CAREERS_SITES.get(registrable(domain.domain or ""))
            board_links = [PageLink(url=known, text="")] if known else []
            board_links += [link for p in official_pages for link in p.links]
            job = find_on_boards(extraction.role, board_links, scraper)
            if job:
                verified(job.url, job.title, "The company's jobs platform, linked from its official site, lists this opportunity.", f"{job.title} {job.location}")

    # What the pages say about the role, pay and hiring, as reported by the model (call 3).
    checked = CheckedObservations(observations=[], dropped_quotes=0)
    pages = [domain.homepage, *readable]
    if readable:
        try:
            checked = observe(extraction, pages, client)
        except (ModelCallError, ModelBudgetExceeded):
            outcome.notes.append("The AI model could not read the official pages, so only JobXray's own checks were used on them.")
    outcome.dropped_quotes = checked.dropped_quotes
    by_id = {f"P{i}": p for i, p in enumerate(pages, start=1)}
    conflict = next((o for o in checked.observations if o.topic == "role" and o.finding == "conflicts" and o.quote.strip()), None)
    if conflict and extraction.role:  # also against a match found by code: a page that denies the role can still name it
        outcome.status = "contradiction"
        ledger.add(
            claim_id="opportunity", claim=claim, source_type="official_page", source_url=by_id[conflict.page_id].url, excerpt=conflict.quote,
            reliability="official", observation=f"The company's official pages contradict this opportunity. {conflict.explanation}",
            supports_or_contradicts="contradicts", status="contradiction",
        )

    listing = None
    if outcome.status == "unknown" and extraction.role:
        listing = find_listing(extraction.role, domain.domain or "", scraper, search)
        if listing and listing.verified:
            verified(listing.url, listing.excerpt, f"The company's official site lists this opportunity. {listing.observation}", listing.page_text)

    if outcome.status == "unknown":
        if readable:
            outcome.status = opportunity_status(OfficialCheck(domain_established=True, relevant_page_inspected=True))
            ledger.add(
                claim_id="opportunity", claim=claim, source_type="official_page", source_url=readable[0].url, reliability="official",
                observation="The official careers pages that were read do not list this opportunity." + (f" {listing.observation}" if listing else ""),
                status="unverified",
            )
        else:
            detail = (
                "No careers or jobs page was found on the official site."
                if not careers
                else "The official careers pages could not be read (they may need JavaScript or blocked the request)."
            ) + (f" {listing.observation}" if listing else "")
            unknown(detail, outcome, source_type="official_page", source_url=domain.homepage.url, reliability="official")
    if outcome.status != "unknown":
        progress.done("official_pages", f"{len(readable)} page{'s' if len(readable) != 1 else ''} read · {outcome.status}")

    record_policies(outcome, checked, by_id, official_pages, ledger, facts)
    return outcome


def record_policies(outcome: OfficialOutcome, checked: CheckedObservations, by_id: dict[str, FetchResult], pages: list[FetchResult], ledger: Ledger, facts: MessageFacts) -> None:
    """What the official pages say about fees, recruiting and pay. Code decides whether that contradicts the message."""
    quotes: set[str] = set()
    for page in pages:
        for fields in policy_records(page, facts):
            if fields["excerpt"] not in quotes:
                quotes.add(fields["excerpt"])
                outcome.policy_contradiction = True
                ledger.add(**fields)
    for seen in checked.observations:
        if seen.finding == "not_mentioned" or seen.topic == "role" or any(seen.quote in q or q in seen.quote for q in quotes):
            continue
        quotes.add(seen.quote)
        policy = seen.topic == "recruitment_policy"
        contradicts = policy and quote_contradicts(seen.quote, facts)
        outcome.policy_contradiction = outcome.policy_contradiction or contradicts
        if seen.finding == "conflicts" and not contradicts:
            status, side = "unverified", "neither"  # the model sees a conflict that code cannot confirm
        else:
            status, side = ("contradiction", "contradicts") if contradicts else ("verified", "supports")
        ledger.add(
            claim_id="recruitment_policy" if policy else "stipend",
            claim="How the company recruits and whether it charges candidates" if policy else "Stipend or pay for the role",
            source_type="official_page", source_url=by_id[seen.page_id].url, excerpt=seen.quote or None, reliability="official",
            observation=seen.explanation, supports_or_contradicts=side, status=status,
        )
