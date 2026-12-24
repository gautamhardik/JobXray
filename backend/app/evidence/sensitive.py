"""Requests for sensitive information, told apart by what is asked for.

Secrets that unlock money or accounts (an OTP, a PIN, card details, a password)
are never needed to hire anyone, so asking for them is a Stop on its own.
Identity and bank documents can be legitimate after a confirmed offer, so they
only hold back a Proceed. A sentence warning people NOT to share these is not a request.
"""

import re

from app.evidence.scan import credential_ask, only_denies
from app.text import clean, join_spaced_letters

CREDENTIAL = re.compile(
    r"\b(otps?|one[- ]time password|verification code|upi pin|atm pin|card pin|m-?pin|cvv|card number|card details|"
    r"net ?banking|password|login details|remote access|anydesk|teamviewer)\b|ओटीपी|पासवर्ड|सीवीवी",
    re.I,
)
REFUSAL = re.compile(
    r"\b(never|do not|don't|does not|doesn't|will not|won't|not)\s+(ask|share|request|collect|need|require|give|disclose|reveal)\w*\b|\b(?:mat|na)\s+(?:share|bata\w*|de\w*)|\bshare na kar\w*|मत|न करें|ना करें",
    re.I,
)


def is_refusal(text: str) -> bool:
    """A warning or denial, unless the same sentence also makes the request."""
    return bool(REFUSAL.search(clean(text))) and only_denies(text)


def asks_for_credentials(text: str) -> bool:
    return credential_ask(text) or (bool(CREDENTIAL.search(join_spaced_letters(clean(text)))) and not only_denies(text))
