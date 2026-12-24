"""What the message says and asks for, recorded as evidence.

Two readers are combined: the model's quoted claims, and a scan of the raw text
by code (app/evidence/scan.py). Either one can raise a concern; neither can
cancel the other's.
"""

from pydantic import BaseModel

from app.evidence.channels import WEBMAIL, check_channels, emails_in
from app.evidence.freshness import check_freshness
from app.evidence.ledger import Ledger
from app.evidence.quotes import quote_in_text
from app.evidence.roles import location_missing
from app.evidence.scan import Ask
from app.evidence.sensitive import asks_for_credentials
from app.evidence.tasks import is_task_scheme
from app.investigation.extract import CheckedExtraction
from app.investigation.official import OfficialOutcome
from app.investigation.pagechecks import MessageFacts
from app.investigation.result import Origin
from app.web.domains import on_domain

CLAIM_LABELS = {
    "company": "Company",
    "role": "Role",
    "stipend": "Stipend or pay",
    "fee": "Payment requested",
    "application_link": "Application link",
    "sensitive_request": "Sensitive information requested",
    "task_scheme": "Paid online tasks",
    "posted_date": "Posted",
    "deadline": "Application deadline",
    "eligible_batch": "Eligible batch",
    "location": "Location",
    "other": "Claim",
}
ORIGIN_OBSERVATION = {
    "pasted_text": "Stated in the text you provided.",
    "linked_page": "Stated on the page you linked.",
    "screenshot": "Stated in your screenshot (as transcribed).",
}
OWN_CHECK = "Found by JobXray's own check of the wording."
RISK_NAMES = {"fee": "a request for money", "sensitive_request": "a request for sensitive information", "task_scheme": "paid online tasks"}


INCOMPLETE = "Some of JobXray's checks could not run, so this is not a full answer."


class Signals(BaseModel):
    """Findings the rules weigh."""

    payment: bool = False
    credentials: bool = False
    task_scheme: bool = False
    impersonation: bool = False
    outdated: bool = False
    cautions: list[str] = []
    notes: list[str] = []


def observed_in(origin: Origin, excerpt: str) -> str:
    """Where a quote came from: the main source, or the text typed alongside it."""
    if origin.added_text and quote_in_text(excerpt, origin.added_text) and not quote_in_text(excerpt, origin.transcription or ""):
        return "Stated in the text you added."
    return ORIGIN_OBSERVATION[origin.source_type]


def record_message(ledger: Ledger, extraction: CheckedExtraction, asks: list[Ask], origin: Origin) -> Signals:
    """Every surviving claim becomes a Fact, then whatever the scan found that the model did not."""
    signals = Signals()
    other_count = 0

    def fact(claim_id: str, claim: str, excerpt: str, note: str = "") -> None:
        ledger.add(
            claim_id=claim_id, claim=claim, source_type=origin.source_type, source_url=origin.source_url, excerpt=excerpt,
            reliability=origin.reliability, observation=f"{observed_in(origin, excerpt)} {note}".strip(), status="fact",
        )

    for claim in extraction.claims:
        claim_id = claim.kind
        if claim.kind == "fee":
            claim_id, signals.payment = "payment", True
        elif claim.kind == "sensitive_request" and asks_for_credentials(f"{claim.value}: {claim.excerpt}"):
            claim_id, signals.credentials = "credentials", True
        elif claim.kind == "sensitive_request":
            signals.cautions.append("Sensitive documents are requested.")
        elif claim.kind == "task_scheme" and is_task_scheme(claim.excerpt):
            signals.task_scheme = True
        elif claim.kind in ("other", "task_scheme"):
            other_count += 1
            claim_id = f"other-{other_count}"
        fact(claim_id, f"{CLAIM_LABELS[claim.kind]}: {claim.value}", claim.excerpt)

    stage = next((s for s in extraction.funnel_stages if s.stage == "payment_request"), None)
    if stage and not signals.payment:  # a payment-request stage with no fee claim still counts
        signals.payment = True
        fact("payment", "Payment requested", stage.excerpt)

    found = {(a.kind, a.strong): a for a in asks}
    if ("payment", True) in found and not signals.payment:
        signals.payment = True
        fact("payment", "Payment requested", found["payment", True].excerpt, OWN_CHECK)
    if ("credentials", True) in found and not signals.credentials:
        signals.credentials = True
        fact("credentials", "A code, PIN, password or card details requested", found["credentials", True].excerpt, OWN_CHECK)
    if ("task_scheme", True) in found and not signals.task_scheme:
        signals.task_scheme = True
        fact("task_scheme", "Paid online tasks", found["task_scheme", True].excerpt, OWN_CHECK)
    if ("payment", False) in found and not signals.payment:
        signals.cautions.append("Money is mentioned in a way that may mean you have to pay.")
        fact("money_mentioned", "Money is mentioned", found["payment", False].excerpt, OWN_CHECK)
    if ("credentials", False) in found and not signals.credentials:
        signals.cautions.append("A code, card, password or app install is mentioned. Never share a code or install an app for a recruiter.")
        fact("code_mentioned", "A code, card, password or app is mentioned", found["credentials", False].excerpt, OWN_CHECK)
    if ("documents", False) in found and "Sensitive documents are requested." not in signals.cautions:
        signals.cautions.append("Sensitive documents are requested.")
        fact("sensitive_request", "Identity or bank documents requested", found["documents", False].excerpt, OWN_CHECK)
    if ("chat", False) in found:
        signals.cautions.append("The recruiter uses a chat app, where anyone can claim to be a company.")
        fact("chat", "Contact through a chat app", found["chat", False].excerpt, OWN_CHECK)
    if ("no_interview", False) in found:
        signals.cautions.append("A job is offered without a normal interview.")
        fact("no_interview", "Selection without an interview", found["no_interview", False].excerpt, OWN_CHECK)

    # A risky claim whose quote is not in the text is not evidence, but it must not vanish quietly either.
    for kind in extraction.dropped_risks:
        already = {"fee": signals.payment, "sensitive_request": signals.credentials or "Sensitive documents are requested." in signals.cautions, "task_scheme": signals.task_scheme}
        if not already[kind]:
            signals.cautions.append(f"The AI model reported {RISK_NAMES[kind]} but could not quote it exactly. Read the message again for this.")
    return signals


def message_facts(signals: Signals, asks: list[Ask], text: str) -> MessageFacts:
    return MessageFacts(
        payment_requested=signals.payment,
        chat_app=any(a.kind == "chat" for a in asks),
        webmail=any(on_domain(domain, WEBMAIL) for _, domain in emails_in(text)),
    )


def record_surroundings(ledger: Ledger, signals: Signals, extraction: CheckedExtraction, text: str, origin: Origin, official: OfficialOutcome) -> None:
    """How current the post is, who is writing, the recruitment sequence, and what outside sources say. No model."""
    stale = check_freshness(extraction.claims, text)
    if stale:
        signals.outdated = True
        signals.cautions.append(stale.observation)
        ledger.add(
            claim_id="freshness", claim="How current the post is", source_type=origin.source_type, source_url=origin.source_url,
            excerpt=stale.excerpt, reliability=origin.reliability, observation=stale.observation,
            supports_or_contradicts="contradicts", status="fact",
        )

    links = [c.value for c in extraction.claims if c.kind == "application_link"]
    for finding in check_channels(text, extraction.company, official.domain, links, frozenset(official.sisters)):
        impersonation = finding.kind == "impersonation"
        signals.impersonation = signals.impersonation or impersonation
        if not impersonation:
            signals.cautions.append(finding.observation)
        ledger.add(
            claim_id="identity" if impersonation else "channel", claim=finding.claim, source_type=origin.source_type,
            source_url=origin.source_url, excerpt=finding.excerpt, reliability=origin.reliability, observation=finding.observation,
            supports_or_contradicts="contradicts" if impersonation else "neither",
            status="contradiction" if impersonation else ("unverified" if official.domain else "fact"),
        )

    stages = {s.stage for s in extraction.funnel_stages}
    if {"private_to_group", "training_pitch"} & stages and not signals.payment:
        signals.cautions.append("The steps match a common scam sequence (moved to a group, or sold a training) that usually ends in a request for money.")
    elif len(stages) >= 4 and not signals.payment:
        signals.cautions.append("Several steps match a common scam sequence that usually ends in a request for money.")

    if official.domain_established and not official.trusted:
        signals.cautions.append("Nothing outside the company's own website confirms that this company is established.")
        ledger.add(
            claim_id="company_check", claim=f"Whether {extraction.company} is an established company", source_type="none", reliability="unknown",
            observation=official.outside_view or "No outside source could be reached.", status="unknown",
        )
    place = next((c.value for c in extraction.claims if c.kind == "location"), None)
    if official.status == "verified" and official.listing_text and location_missing(place, official.listing_text):
        signals.cautions.append(f"The official listing does not mention {place}.")

    signals.notes.extend(official.notes)
    if origin.cut_short:
        signals.cautions.append("The page is longer than JobXray reads in full.")
        signals.notes.append("The page is very long. Only its first part was checked in full; the rest was only searched for requests for money or codes.")
    if origin.unclear_lines:
        signals.cautions.append("Part of the screenshot could not be read.")
        signals.notes.append(f"{origin.unclear_lines} line{'s' if origin.unclear_lines > 1 else ''} of the screenshot could not be read clearly. Compare the text below with it, and paste anything that is missing.")
    if official.notes:  # a step that could not run may have found a problem
        signals.cautions.append(INCOMPLETE)
    if extraction.several_opportunities:
        where = f" at {extraction.company}" if extraction.company else ""
        signals.notes.append(
            f"This post lists several opportunities. JobXray checked only {extraction.role or 'the first one'}{where}. Paste the others one at a time."
        )
