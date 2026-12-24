"""The investigation sequence.

Read, extract (call 1), scan the wording, check official sources (calls 2 and 3),
decide by rule, challenge the decision (call 4), decide again. The decision comes
from app/evidence/status.py, never from the model. If the model fails after the
text was read, JobXray still answers from what its own checks found.
"""

import re

from app.config import MAX_MODEL_CALLS_IMAGE, RUN_SECONDS
from app.evidence.channels import domains_in
from app.evidence.ledger import Ledger
from app.evidence.scan import scan, to_the_reader
from app.evidence.status import DecisionResult, decide, top_evidence
from app.input import InputUnreadable
from app.input.image import transcribe
from app.input.link import read_link
from app.investigation.challenge import plan_challenge, run_challenge
from app.investigation.extract import FUNNEL_ORDER, STAGE_LABELS, CheckedExtraction, extract
from app.investigation.facts import INCOMPLETE, message_facts, record_message, record_surroundings
from app.investigation.official import OfficialOutcome, check_official_sources
from app.investigation.progress import NoProgress, Progress
from app.investigation.result import Challenge, Funnel, FunnelStage, InvestigationResult, Origin
from app.limits import Deadline
from app.llm.llm_client import LLMClient, ModelBudgetExceeded, ModelCallError
from app.privacy import redact
from app.web.scraper import Scraper
from app.web.search import Search

MIN_WORDS = 3
JOB_WORDS = re.compile(
    r"\b(intern(ship)?s?|jobs?|hiring|hire|recruit\w*|vacanc\w*|stipend|salary|ctc|lpa|offer|role|position|"
    r"career\w*|apply|applicants?|selected|shortlisted|interview|onboarding|hr|batch|placement|opening|naukri|kaam|joining|earn|task)\b"
    r"|नौकरी|भर्ती|वेतन|इंटर्न|काम|चयन",
    re.I,
)
NOT_AN_OFFER = (
    "JobXray didn't find a job or internship offer in this. Paste the recruiter messages or job post you "
    "received, a link to the post, or a screenshot of it."
)
TOO_SHORT = "That's too short to investigate. Paste the full message or job post you received, or its link."
MODEL_DOWN = "The AI model was not available, so this result comes only from JobXray's fixed checks of the wording. Nothing was checked with the company."


def run_from_link(
    url: str, client: LLMClient | None = None, scraper: Scraper | None = None, progress: Progress | None = None, added_text: str | None = None
) -> InvestigationResult:
    """Read the linked page, then investigate it together with any message the person pasted around the link."""
    deadline = Deadline(RUN_SECONDS)
    client, scraper = client or LLMClient(deadline=deadline), scraper or Scraper(deadline=deadline)
    progress = progress or NoProgress("url")
    progress.start("read")
    added = (added_text or "").strip() or None
    try:
        page = read_link(url, scraper)
    except InputUnreadable:
        if not added or len(added.split()) < MIN_WORDS + 3:
            raise
        progress.done("read", "the link could not be opened, so only your text was read")
        result = run_investigation(added, client, scraper, Origin(), progress)
        result.notes.append("The link could not be opened, so only the text you pasted was checked.")
        return result
    progress.done("read", page.title)
    origin = Origin(source_type="linked_page", source_url=page.url, added_text=added, cut_short=bool(page.rest))
    # The message comes first: what the person was told matters more than the page.
    text = f"{added}\n\n{page.text}" if added else page.text
    return run_investigation(text, client, scraper, origin, progress, rest=page.rest)


def run_from_image(
    data_url: str | list[str], client: LLMClient | None = None, scraper: Scraper | None = None, progress: Progress | None = None, added_text: str | None = None
) -> InvestigationResult:
    """Up to three screenshots: read them, then investigate the transcription and any typed text."""
    deadline = Deadline(RUN_SECONDS)
    client, scraper = client or LLMClient(max_calls=MAX_MODEL_CALLS_IMAGE, deadline=deadline), scraper or Scraper(deadline=deadline)
    progress = progress or NoProgress("image")
    progress.start("read")
    transcription, unclear = transcribe(data_url, client)
    progress.done("read")
    added = (added_text or "").strip() or None
    text = f"{transcription}\n\n{added}" if added else transcription
    return run_investigation(text, client, scraper, Origin(source_type="screenshot", transcription=transcription, unclear_lines=unclear, added_text=added), progress)


def _extract(text: str, client: LLMClient, urgent: bool) -> tuple[CheckedExtraction, bool]:
    """(extraction, whether the model answered). With an urgent finding from the scan, a model failure is not the end."""
    try:
        extraction = extract(text, client)
        if extraction.looks_like_an_offer() or extraction.dropped_quotes:
            return extraction, True
        if not JOB_WORDS.search(text) and not urgent:
            raise InputUnreadable(NOT_AN_OFFER)
        # Job words but an empty answer: the free model sometimes misses. One retry, outside the budget.
        client.max_calls += 1
        return extract(text, client), True
    except (ModelCallError, ModelBudgetExceeded):
        if not urgent:
            raise
        return CheckedExtraction(company=None, role=None, claims=[], funnel_stages=[], dropped_quotes=0), False


def run_investigation(
    text: str, client: LLMClient | None = None, scraper: Scraper | None = None, origin: Origin | None = None,
    progress: Progress | None = None, search: Search | None = None, rest: str = "",
) -> InvestigationResult:
    deadline = Deadline(RUN_SECONDS)
    client, scraper = client or LLMClient(deadline=deadline), scraper or Scraper(deadline=deadline)
    search, origin, progress = search or Search(), origin or Origin(), progress or NoProgress()
    if origin.source_type == "pasted_text":
        if len(text.split()) < MIN_WORDS:
            raise InputUnreadable(TOO_SHORT)
        progress.done("read")

    # The scan reads the text as it came. Private numbers are then removed from everything that is sent, stored or shown.
    # On a linked page only the person's own words count in full: a job board's page is full of unrelated text.
    if origin.source_type == "linked_page":
        asks = scan(origin.added_text or "")
        known = {(a.kind, a.strong) for a in asks}
        # From the page: every clear request, and the weaker ones only where they speak to the reader.
        asks += [a for a in scan(f"{text}\n{rest}") if (a.strong or (a.kind in ("payment", "credentials") and to_the_reader(a.excerpt))) and (a.kind, a.strong) not in known]
    else:
        asks = scan(text)
    asks = [a.model_copy(update={"excerpt": redact(a.excerpt)}) for a in asks]
    text = redact(text)
    origin = origin.model_copy(update={k: redact(v) for k in ("transcription", "added_text") if (v := getattr(origin, k))})
    urgent = any(a.strong for a in asks)

    progress.start("extract")
    extraction, model_answered = _extract(text, client, urgent)
    progress.done("extract", f"{extraction.company or 'No company named'} · {extraction.role or 'no role named'}")
    stages = [FunnelStage(stage=s.stage, label=STAGE_LABELS[s.stage], excerpt=s.excerpt) for s in extraction.funnel_stages]
    funnel = Funnel(detected=len(stages), total=len(FUNNEL_ORDER), stages=stages)
    progress.done("funnel", f"{funnel.detected} of {funnel.total} stages")

    ledger = Ledger()
    signals = record_message(ledger, extraction, asks, origin)
    if not model_answered:
        signals.notes.append(MODEL_DOWN)
    facts = message_facts(signals, asks, text)
    message_domains = domains_in(text) | (domains_in(origin.source_url) if origin.source_url else set())
    official = check_official_sources(extraction, client, scraper, ledger, progress, search, facts, message_domains)
    record_surroundings(ledger, signals, extraction, text, origin, official)

    def judge(opportunity: str, policy_contradiction: bool) -> DecisionResult:
        return decide(
            payment_requested=signals.payment,
            opportunity=opportunity,
            direct_contradiction_on_payment_or_identity=policy_contradiction or signals.impersonation,
            credentials_requested=signals.credentials,
            cautions=signals.cautions,
            outdated=signals.outdated,
            task_scheme=signals.task_scheme,
            no_official_site=not official.domain_established,
        )

    first = judge(official.status, official.policy_contradiction)
    progress.start("challenge")
    try:
        plan = plan_challenge(first.decision, first.rule, ledger.records, official.links, client)
    except (ModelCallError, ModelBudgetExceeded) as error:
        signals.cautions.append(INCOMPLETE)
        result = judge(official.status, official.policy_contradiction)
        challenge = Challenge(hypotheses=[], changed=False, first_decision=first.decision, note=f"The self-challenge could not run: {error}")
    else:
        outcome = run_challenge(plan, first.decision, official.links, extraction.role, facts, scraper, next_id=len(ledger.records) + 1)
        ledger.records.extend(outcome.new_records)
        if outcome.closed_found:
            signals.outdated = True
            signals.cautions.append("The company's own site says this opening is closed.")
        found = outcome.role_found and official.domain_established and official.status != "contradiction"
        result = judge("verified" if found else official.status, official.policy_contradiction or outcome.policy_contradiction)
        if first.decision == "STOP" and result.decision != "STOP":
            result = first  # the challenge can raise a concern or confirm a listing; it never talks a STOP down
        changed = result.decision != first.decision
        note = "Assessment changed after contradictory evidence was found." if changed else "No credible contradictory evidence found."
        challenge = Challenge(hypotheses=outcome.hypotheses, changed=changed, first_decision=first.decision, note=note)
    progress.done("challenge", challenge.note)

    progress.start("decide")
    top = top_evidence(ledger.records, result.decision)
    progress.done("decide", f"{result.decision} · {result.severity}")
    return InvestigationResult(
        decision=result.decision, severity=result.severity, next_step=result.next_step, rule=result.rule,
        summary=f"{result.rule} {funnel.detected} of {funnel.total} recruitment-funnel stages detected.",
        company=extraction.company, role=extraction.role, funnel=funnel, evidence=ledger.records, top_evidence=[r.id for r in top],
        dropped_quotes=extraction.dropped_quotes + official.dropped_quotes, model_calls=client.calls, fetches=scraper.fetches,
        searches=search.searches, source=origin, challenge=challenge, notes=signals.notes,
    )


__all__ = ["InvestigationResult", "Origin", "OfficialOutcome", "run_from_image", "run_from_link", "run_investigation"]
