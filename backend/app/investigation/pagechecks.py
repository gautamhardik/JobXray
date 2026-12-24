"""What an official page says about fees and recruiting channels, read by code.

These checks do not need the model to notice the sentence. They run on every
official page JobXray opens.
"""

import re

from pydantic import BaseModel

from app.evidence.no_fee import CHANNEL_POLICY, NO_FEE_POLICY
from app.evidence.scan import sentences
from app.text import clean
from app.web.scraper import FetchResult


class MessageFacts(BaseModel):
    """What the message does, as far as an official policy could contradict it."""

    payment_requested: bool = False
    chat_app: bool = False
    webmail: bool = False


def _passage(pattern: re.Pattern, text: str) -> tuple[str, re.Match] | None:
    for sentence in sentences(text):
        match = pattern.search(clean(sentence))
        if match:
            return sentence[:300], match
    return None


def policy_records(page: FetchResult, facts: MessageFacts) -> list[dict]:
    """Ledger fields for each official statement that contradicts the message."""
    if not page.ok:
        return []
    records = []
    common = {
        "claim_id": "recruitment_policy", "claim": "How the company recruits and whether it charges candidates", "source_type": "official_page",
        "source_url": page.url, "reliability": "official", "supports_or_contradicts": "contradicts", "status": "contradiction",
    }
    fee = _passage(NO_FEE_POLICY, page.text) if facts.payment_requested else None
    if fee:
        records.append({**common, "excerpt": fee[0], "observation": "The official site says it does not charge candidates, which contradicts the payment request."})
    channel = _passage(CHANNEL_POLICY, page.text) if facts.chat_app or facts.webmail else None
    if channel:
        named = channel[1].group(3)
        chat = bool(re.search(r"whatsapp|telegram|chat|messaging|social", named))
        if (chat and facts.chat_app) or (not chat and facts.webmail):
            records.append({**common, "excerpt": channel[0], "observation": f"The official site says it does not recruit through {'chat apps' if chat else 'personal email accounts'}, which this message does."})
    return records


def quote_contradicts(quote: str, facts: MessageFacts) -> bool:
    """A policy quote the model picked is a contradiction only if it answers something the message really does."""
    text = clean(quote)
    if facts.payment_requested and NO_FEE_POLICY.search(text):
        return True
    channel = CHANNEL_POLICY.search(text)
    if not channel:
        return False
    chat = bool(re.search(r"whatsapp|telegram|chat|messaging|social", channel.group(3)))
    return facts.chat_app if chat else facts.webmail
