"""Call 1: pull claims and recruitment-funnel stages out of the pasted text.

Every excerpt the model returns is checked against the pasted text; excerpts that
are not really there are dropped and counted.
See spec.md > Components > Backend > app/investigation/extract.py.
"""

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.evidence.no_fee import is_no_fee_statement
from app.evidence.quotes import quote_in_text
from app.evidence.sensitive import is_refusal
from app.llm.llm_client import LLMClient
from app.text import fence, normalise

PROMPT = (Path(__file__).parent.parent / "prompts" / "extract.md").read_text(encoding="utf-8")

ClaimKind = Literal[
    "company",
    "role",
    "stipend",
    "fee",
    "application_link",
    "sensitive_request",
    "task_scheme",
    "posted_date",
    "deadline",
    "eligible_batch",
    "location",
    "other",
]
StageName = Literal[
    "opportunity",
    "recruiter_contact",
    "private_to_group",
    "group_orientation",
    "training_pitch",
    "payment_request",
]

# Funnel order: the sequence is the investigative signal (scope.md > The Unique Kernel).
FUNNEL_ORDER: list[str] = [
    "opportunity",
    "recruiter_contact",
    "private_to_group",
    "group_orientation",
    "training_pitch",
    "payment_request",
]

STAGE_LABELS = {
    "opportunity": "Opportunity offered",
    "recruiter_contact": "Recruiter contact",
    "private_to_group": "Moved from private chat to a group",
    "group_orientation": "Group orientation or call",
    "training_pitch": "Training or program pitch",
    "payment_request": "Payment request",
}


class ExtractedClaim(BaseModel):
    kind: ClaimKind
    value: str
    excerpt: str


class ExtractedStage(BaseModel):
    stage: StageName
    excerpt: str


class Extraction(BaseModel):
    company: str | None
    role: str | None
    claims: list[ExtractedClaim]
    funnel_stages: list[ExtractedStage]
    several_opportunities: bool = False


class CheckedExtraction(BaseModel):
    company: str | None
    role: str | None
    claims: list[ExtractedClaim]
    funnel_stages: list[ExtractedStage]
    dropped_quotes: int
    dropped_risks: list[str] = []  # kinds of risky claims whose quote could not be found in the text
    several_opportunities: bool = False

    def looks_like_an_offer(self) -> bool:
        """Anything at all that a job or internship offer would contain."""
        offer_kinds = {"company", "role", "stipend", "fee", "application_link", "sensitive_request", "task_scheme"}
        return bool(self.funnel_stages) or bool(self.dropped_risks) or any(c.kind in offer_kinds for c in self.claims)


RISKY = ("fee", "sensitive_request", "task_scheme")


def named_in(value: str, quote: str) -> bool:
    """The company or role is really in the quote, in full, as its words, or as initials (TCS)."""
    value, quote = normalise(value), normalise(quote)
    if not value:
        return False
    words = re.findall(r"\w+", value)
    quoted = re.findall(r"\w+", quote)
    if value in quote or (words and all(w in quoted for w in words)):
        return True
    initials = "".join(w[0] for w in words if len(w) > 2)
    quoted_initials = "".join(w[0] for w in quoted if len(w) > 2)
    return (len(initials) >= 2 and initials in quoted) or (len(value) >= 2 and " " not in value and value in quoted_initials)


def _backed(raw_value: str | None, claims: list["ExtractedClaim"], kind: str) -> str | None:
    """The name the model gave, only if a surviving quote of that kind contains it."""
    own = [c for c in claims if c.kind == kind]
    for value in [raw_value, *(c.value for c in own)]:
        if value and any(named_in(value, c.excerpt) for c in own):
            return value.strip()[:120]
    return None


_NOT_PART_OF_A_TITLE = {
    "the", "our", "a", "an", "for", "as", "new", "paid", "unpaid", "summer", "winter", "remote", "virtual", "online", "exciting", "urgent", "hiring",
    "full", "part", "time", "position", "role", "post", "job", "opening", "vacancy", "dear", "hi", "hello", "congratulations",
}


def _whole_title(role: str | None, text: str, company: str | None) -> str | None:
    """"Analyst Internship" where the message says "Marketing Analyst Internship" is the longer title: the words
    written with capitals straight before it belong to it, so a different role on the company's site does not match."""
    if not role:
        return role
    found = re.search(rf"((?:\b[A-Z][\w&/-]*[ \t]+){{1,3}}){re.escape(role)}", text, re.I)
    if not found:
        return role
    names = set(re.findall(r"\w+", (company or "").lower()))
    lead: list[str] = []
    for word in reversed(found.group(1).split()):
        if not word[0].isupper() or word.lower() in _NOT_PART_OF_A_TITLE or word.lower() in names:
            break
        lead.insert(0, word)
    return f"{' '.join(lead)} {role}"[:120] if lead else role


def extract(text: str, client: LLMClient) -> CheckedExtraction:
    raw = client.structured(
        system=PROMPT,
        user=fence("pasted_messages", text),
        output_format=Extraction,
    )
    return check_quotes(raw, text)


def check_quotes(raw: Extraction, text: str) -> CheckedExtraction:
    """Keep only claims and stages whose excerpt really appears in the pasted text."""
    claims = [c for c in raw.claims if quote_in_text(c.excerpt, text)]
    # A "we never charge candidates" sentence is never a payment request, whatever the model labelled it.
    for claim in claims:
        if claim.kind == "fee" and is_no_fee_statement(claim.excerpt):
            claim.kind = "other"
            claim.value = f"No-fee statement: {claim.excerpt}"
        # "We never ask for your OTP" is a warning, not a request.
        if claim.kind == "sensitive_request" and is_refusal(claim.excerpt):
            claim.kind = "other"
            claim.value = f"Safety statement: {claim.excerpt}"

    stages: list[ExtractedStage] = []
    seen: set[str] = set()
    for stage in raw.funnel_stages:
        if stage.stage == "payment_request" and is_no_fee_statement(stage.excerpt):
            continue
        if stage.stage not in seen and quote_in_text(stage.excerpt, text):
            stages.append(stage)
            seen.add(stage.stage)
    stages.sort(key=lambda s: FUNNEL_ORDER.index(s.stage))

    dropped = (len(raw.claims) - len(claims)) + sum(
        1 for s in raw.funnel_stages if not quote_in_text(s.excerpt, text)
    )

    # A company or role counts only if a surviving quote really names it.
    company = _backed(raw.company, claims, "company")
    role = _whole_title(_backed(raw.role, claims, "role"), text, company)
    risks = [c.kind for c in raw.claims if c.kind in RISKY and not quote_in_text(c.excerpt, text)]
    risks += ["fee" for s in raw.funnel_stages if s.stage == "payment_request" and not quote_in_text(s.excerpt, text)]

    return CheckedExtraction(
        company=company,
        role=role,
        claims=claims,
        funnel_stages=stages,
        dropped_quotes=dropped,
        dropped_risks=list(dict.fromkeys(risks)),
        several_opportunities=raw.several_opportunities,
    )
