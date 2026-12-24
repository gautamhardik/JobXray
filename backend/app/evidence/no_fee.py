"""Recognise statements that a company does NOT charge candidates.

A no-fee statement in the message is not a payment request, unless the same
sentence goes on to ask for money. An official no-fee statement contradicts one.
"""

import re

from app.evidence.scan import only_denies
from app.text import clean

NO_FEE_POLICY = re.compile(
    r"(never|do not|don't|does not|doesn't|will not|won't|not)\s+(charge|ask|request|collect|require|demand|solicit)\w*\b[^.]{0,80}\b(fee|fees|money|payment|payments|deposit)"
    r"|\b(no|zero)\s+(registration\s+|application\s+|recruitment\s+)?(fee|fees|charges?)\b[^.]{0,60}\b(candidate|applicant|recruit|hiring|interview|job)"
    r"|\b(free of (cost|charge)|no cost to (you|candidates|applicants))\b"
    r"|\b(fees?|charges?)\s*(?:[:\-]|is|are)?\s*(?:none|nil|zero|free|n/?a|not applicable|(?:₹|rs\.?|inr)\s?0\b)"
    r"|(?:koi|kisi)\b[^.]{0,30}\b(?:fees?|charges?|paise)\b[^.]{0,20}\bnah?in?\b|कोई[^।]{0,20}(?:शुल्क|फीस)[^।]{0,20}नहीं|निःशुल्क",
    re.I,
)
# "We do not recruit through WhatsApp", "we only write from company email addresses".
CHANNEL_POLICY = re.compile(
    r"(never|do not|don't|does not|doesn't|will not|won't|not)\s+(?:\w+\s+){0,4}?(recruit|hire|contact|interview|communicate|conduct|send|make|reach|use|offer|extend)\w*\b[^.]{0,80}\b(whatsapp|telegram|gmail|yahoo|chat apps?|messaging apps?|social media|personal e?mail|free e?mail)",
    re.I,
)


def is_no_fee_statement(text: str) -> bool:
    return bool(NO_FEE_POLICY.search(clean(text))) and only_denies(text)
