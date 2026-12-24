"""Status and decision rules. Plain Python, no model.

The same evidence always produces the same status and decision.
See spec.md > Decisions and Open Issues > Derived implementation decisions.
"""

from typing import Literal

from pydantic import BaseModel

from app.evidence.ledger import EvidenceRecord, Status

Decision = Literal["STOP", "VERIFY FIRST", "PROCEED"]

SEVERITY: dict[str, str] = {
    "STOP": "Critical concern",
    "VERIFY FIRST": "Significant uncertainty",
    "PROCEED": "Low concern",
}

NEXT_STEP: dict[str, str] = {
    "STOP": (
        "Do not pay or share documents. Verify the opportunity directly through the "
        "company's official careers page or recruitment contact, found by you, not from the message."
    ),
    "VERIFY FIRST": (
        "Don't pay or share sensitive information yet. Confirm the opportunity through "
        "the company's official website before you continue."
    ),
    "PROCEED": "The opportunity matches the company's official listing. Apply through that official channel.",
}


class OfficialCheck(BaseModel):
    """What the official-source check found. Empty until slice 4 runs it."""

    domain_established: bool = False
    relevant_page_inspected: bool = False
    supports_claim: bool = False
    contradicts_claim: bool = False


def opportunity_status(check: OfficialCheck) -> Status:
    """Status of the claim "this opportunity is offered by this company".

    Unverified only when the relevant official page was actually inspected.
    Anything that could not be established or reached is Unknown, never fake.
    """
    if not check.domain_established:
        return "unknown"
    if check.contradicts_claim:
        return "contradiction"
    if check.supports_claim:
        return "verified"
    if check.relevant_page_inspected:
        return "unverified"
    return "unknown"


class DecisionResult(BaseModel):
    decision: Decision
    severity: str
    next_step: str
    rule: str


NO_SITE_NEXT_STEP = (
    "JobXray couldn't find this company's official website. Find it yourself, not from the message: "
    "look up the company's LinkedIn page and, in India, the MCA company register (mca.gov.in), and ask "
    "for an offer letter from a company email address before you pay or share anything."
)
CONTRADICTED_NEXT_STEP = (
    "Do not go ahead on this message alone. Ask the company through its official website whether this opening "
    "exists, and do not pay or share anything until it says yes."
)
OUTDATED_NEXT_STEP = (
    "This post may be outdated. Check the company's official careers page to confirm the opening is "
    "still there before you apply or share anything."
)


def decide(
    payment_requested: bool,
    opportunity: Status,
    direct_contradiction_on_payment_or_identity: bool = False,
    credentials_requested: bool = False,
    cautions: list[str] | None = None,
    outdated: bool = False,
    task_scheme: bool = False,
    no_official_site: bool = False,
) -> DecisionResult:
    """Turn evidence statuses into Proceed, Verify First, or Stop.

    cautions are plain sentences (an outdated post, a personal email, a form link,
    documents asked for); any one of them holds back a Proceed but never causes a Stop.
    """
    cautions = list(dict.fromkeys(cautions or []))
    if task_scheme and opportunity == "verified":
        cautions.append("The work is paid simple online tasks (likes, ratings, reviews).")
    if credentials_requested:
        decision, rule = "STOP", "A one-time password, PIN, card details or a password is requested; no genuine hiring process needs these."
    elif direct_contradiction_on_payment_or_identity:
        decision, rule = "STOP", "An official source directly contradicts a payment or identity claim."
    elif payment_requested and opportunity == "verified":
        decision, rule = "STOP", (
            "You are asked to pay. The role is listed by the company, but scammers copy real listings, and a genuine employer does not charge candidates."
        )
    elif payment_requested:
        decision, rule = "STOP", "A payment is requested and the opportunity is not verified by an official source."
    elif task_scheme and opportunity != "verified":
        decision, rule = "STOP", "Being paid for simple online tasks (likes, ratings, reviews) is a known scam pattern, and the opportunity is not verified by an official source."
    elif opportunity == "contradiction":
        decision, rule = "VERIFY FIRST", "The company's own website contradicts this opportunity."
    elif opportunity == "verified" and not cautions:
        decision, rule = "PROCEED", "An official source confirms the opportunity, with no payment request."
    elif opportunity == "verified":
        decision, rule = "VERIFY FIRST", "An official source lists the opportunity, but something needs checking first."
    else:
        decision, rule = "VERIFY FIRST", "The opportunity could not be confirmed by an official source."
    if decision != "STOP" and cautions:
        rule = f"{rule} {' '.join(cautions)}"
    next_step = NEXT_STEP[decision]
    if decision == "VERIFY FIRST" and opportunity == "contradiction":
        next_step = CONTRADICTED_NEXT_STEP
    elif decision == "VERIFY FIRST" and outdated:
        next_step = OUTDATED_NEXT_STEP
    elif decision == "VERIFY FIRST" and no_official_site:
        next_step = NO_SITE_NEXT_STEP
    return DecisionResult(decision=decision, severity=SEVERITY[decision], next_step=next_step, rule=rule)


def _weight(record: EvidenceRecord) -> int:
    if record.status == "contradiction" or record.claim_id in ("credentials", "task_scheme"):
        return 0
    if record.claim_id in ("payment", "freshness"):
        return 1
    if record.claim_id == "opportunity":
        return 2
    if record.claim_id in ("channel", "sensitive_request", "chat", "company_check", "no_interview", "money_mentioned", "code_mentioned"):
        return 3
    if record.status in ("unverified", "unknown"):
        return 4
    if record.status == "verified":
        return 5
    return 6  # other facts from the pasted text


def top_evidence(records: list[EvidenceRecord], decision: Decision, limit: int = 3) -> list[EvidenceRecord]:
    """The 2-3 records that most directly drove the decision."""
    if decision == "PROCEED":
        ranked = sorted(records, key=lambda r: (r.status != "verified", int(r.id[1:])))
    else:
        ranked = sorted(records, key=lambda r: (_weight(r), int(r.id[1:])))
    return ranked[:limit]
