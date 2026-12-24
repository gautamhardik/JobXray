"""The shapes an investigation is made of and returns."""

from datetime import datetime

from pydantic import BaseModel

from app.evidence.ledger import EvidenceRecord, Reliability, SourceType
from app.investigation.challenge import CheckedHypothesis


class Origin(BaseModel):
    """Where the investigated text came from."""

    source_type: SourceType = "pasted_text"
    source_url: str | None = None
    reliability: Reliability = "user-provided"
    transcription: str | None = None
    cut_short: bool = False  # the page was longer than JobXray reads in full
    unclear_lines: int = 0  # lines of a screenshot that were seen but not read
    added_text: str | None = None  # text the person typed alongside their screenshots or link


class FunnelStage(BaseModel):
    stage: str
    label: str
    excerpt: str


class Funnel(BaseModel):
    detected: int
    total: int
    stages: list[FunnelStage]


class Challenge(BaseModel):
    hypotheses: list[CheckedHypothesis]
    changed: bool
    first_decision: str
    note: str


class InvestigationResult(BaseModel):
    decision: str
    severity: str
    next_step: str
    rule: str
    summary: str
    company: str | None
    role: str | None
    funnel: Funnel
    evidence: list[EvidenceRecord]
    top_evidence: list[str]
    dropped_quotes: int
    model_calls: int
    fetches: int
    searches: int = 0
    source: Origin
    challenge: Challenge
    cached_at: datetime | None = None  # set only on the saved example; never on a live run
    notes: list[str] = []  # limits of this run the person should know about
