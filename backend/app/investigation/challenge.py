"""Call 4: challenge the first assessment, then check the targeted pages with fixed rules.

The model writes counter-hypotheses and picks pages, but only from links found
on the official site. Code fetches them and decides what they show: whether the
claimed role appears or is closed, and whether the company's stated policy
contradicts the message. A changed decision only ever comes from a new record,
and a STOP is never lowered (see pipeline.py).
"""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.evidence.ledger import EvidenceRecord
from app.evidence.no_fee import NO_FEE_POLICY  # noqa: F401 - part of this module's interface
from app.evidence.roles import CLOSED, role_in, role_words
from app.investigation.pagechecks import MessageFacts, policy_records
from app.llm.llm_client import LLMClient
from app.text import clean, fence
from app.web.domains import host_of, registrable
from app.web.scraper import FetchBudgetExceeded, FetchResult, PageLink, Scraper

PROMPT = (Path(__file__).parent.parent / "prompts" / "challenge.md").read_text(encoding="utf-8")

Kind = Literal[
    "alternate_official_source",
    "alternate_title",
    "authorized_intermediary",
    "innocent_explanation",
    "contradicting_evidence",
]


class Hypothesis(BaseModel):
    question: str
    kind: Kind
    link_ids: list[str]
    alternate_titles: list[str]


class ChallengePlan(BaseModel):
    hypotheses: list[Hypothesis]


class CheckedHypothesis(BaseModel):
    question: str
    kind: Kind
    checked_urls: list[str]
    finding: str


class ChallengeOutcome(BaseModel):
    hypotheses: list[CheckedHypothesis]
    new_records: list[EvidenceRecord] = []
    role_found: bool = False
    policy_contradiction: bool = False
    closed_found: bool = False


def limits(first_decision: str) -> tuple[int, int]:
    """Proportional challenge: (max hypotheses, max pages). Lighter when the first look is low risk."""
    return (2, 2) if first_decision == "PROCEED" else (3, 3)


def plan_challenge(
    first_decision: str,
    first_rule: str,
    evidence: list[EvidenceRecord],
    links: list[PageLink],
    client: LLMClient,
) -> ChallengePlan:
    max_hypotheses, max_pages = limits(first_decision)
    lines = "\n".join(f"- [{r.status}] {r.claim}: {r.observation}" for r in evidence)
    link_list = "\n".join(f"L{i}: {link.text or '(no text)'} — {link.url}" for i, link in enumerate(links, start=1)) or "(no official links available)"
    user = (
        fence("first_assessment", f"{first_decision}: {first_rule}") + "\n"
        + fence("evidence", lines) + "\n"
        + fence("official_links", link_list) + "\n"
        + f"Write at most {max_hypotheses} hypotheses and choose at most {max_pages} links in total."
    )
    return client.structured(system=PROMPT, user=user, output_format=ChallengePlan)


def _closed_listing(role: str, text: str) -> str | None:
    """The page has the role and says it is closed."""
    if role_in(role, text):
        return None
    lines = text.splitlines()
    for number, line in enumerate(lines):
        window = clean(" ".join(lines[number: number + 3]))
        if CLOSED.search(window) and all(word[:5] in window for word in role_words(role)) and role_words(role):
            return line.strip()[:200]
    return None


def run_challenge(
    plan: ChallengePlan,
    first_decision: str,
    links: list[PageLink],
    role: str | None,
    facts: MessageFacts,
    scraper: Scraper,
    next_id: int,
) -> ChallengeOutcome:
    max_hypotheses, max_pages = limits(first_decision)
    by_id = {f"L{i}": link for i, link in enumerate(links, start=1)}
    fetched: dict[str, FetchResult] = {}
    outcome = ChallengeOutcome(hypotheses=[])

    def record(**fields) -> None:
        nonlocal next_id
        outcome.new_records.append(EvidenceRecord(id=f"E{next_id}", **fields))
        next_id += 1

    for hypothesis in plan.hypotheses[:max_hypotheses]:
        checked: list[str] = []
        findings: list[str] = []
        for link_id in hypothesis.link_ids:
            link = by_id.get(link_id)
            if link is None:
                findings.append(f"{link_id} is not an official link, so it was ignored.")
                continue
            if link.url not in fetched:
                if len(fetched) >= max_pages:
                    break
                try:
                    fetched[link.url] = scraper.fetch(link.url)
                except FetchBudgetExceeded:
                    findings.append("The page-fetch budget ran out.")
                    break
            page = fetched[link.url]
            checked.append(page.url)
            if not page.ok:
                findings.append(f"{page.url} could not be read.")
                continue
            if registrable(host_of(page.url)) != registrable(host_of(link.url)):
                findings.append(f"{link.url} leads away from the official site, so it was not counted.")
                continue

            passage = role_in(role, page.text) if role else None
            if passage and not outcome.role_found:
                outcome.role_found = True
                findings.append(f"Found “{role}” on {page.url}.")
                record(
                    claim_id="opportunity",
                    claim=f"{role} is listed on the official site",
                    source_type="official_page",
                    source_url=page.url,
                    excerpt=passage,
                    reliability="official",
                    observation=f"Self-challenge: the official page lists “{role}”.",
                    supports_or_contradicts="supports",
                    status="verified",
                )
            closed = _closed_listing(role, page.text) if role else None
            if closed and not outcome.closed_found:
                outcome.closed_found = True
                findings.append(f"{page.url} says this opening is closed.")
                record(
                    claim_id="freshness", claim="Whether the opening is still open", source_type="official_page", source_url=page.url,
                    excerpt=closed, reliability="official", observation="Self-challenge: the official page says this opening is closed.",
                    supports_or_contradicts="contradicts", status="contradiction",
                )
            # Another title is only a lead for the person to follow. It never confirms the claimed role.
            similar = next((t for t in hypothesis.alternate_titles if role_in(t, page.text)), None)
            if similar and not passage:
                findings.append(f"{page.url} lists a similar title, “{similar}”, but not the claimed role.")

            for fields in policy_records(page, facts):
                if not outcome.policy_contradiction:
                    outcome.policy_contradiction = True
                    findings.append(fields["observation"])
                    record(**{**fields, "observation": f"Self-challenge: {fields['observation']}"})

        if not findings:
            findings.append("Nothing on the checked pages changes the assessment." if checked else "No official page was available to check this.")
        outcome.hypotheses.append(
            CheckedHypothesis(question=hypothesis.question, kind=hypothesis.kind, checked_urls=checked, finding=" ".join(findings))
        )
    return outcome
