"""Remove what JobXray does not need before anything leaves the server.

Identity numbers, card numbers, codes and phone numbers are replaced before the
text is sent to a model, stored or shown. Company names, links, e-mail addresses
and payment addresses stay, because they are the evidence.
Screenshots are read on this server, and the text read from them is cleaned the same way.
"""

import re
import unicodedata

_KEEP = re.compile(r"https?://\S+|www\.\S+|\S+@\S+", re.I)
_CARD = re.compile(r"(?<!\d)(?:\d[ .-]?){12,18}\d(?!\d)")
_AADHAAR = re.compile(r"(?<!\d)[2-9]\d{3}[ .-]?\d{4}[ .-]?\d{4}(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", re.I)
_PASSPORT = re.compile(r"(\bpassport\b[^\n]{0,20}?)\b[A-Z]\d{7}\b", re.I)
_CODE_WORD = r"(?:o\W?t\W?p|(?<!pin )(?<!postal )(?<!zip )code|pin(?! ?code)|passcode|cvv|ओटीपी|ओ टी पी|कोड|पिन(?! ?कोड))"
# The word, at most four short words ("received is", "for login"), then the digits.
_CODE = re.compile(rf"((?<![a-z]){_CODE_WORD}(?![a-z])(?:\s+(?:is|no|number|was|received|sent|for|login|your|the|to|verify|verification|hai|aaya|है)){{0,4}}?\s*[:\-=]?\s*)\d{{3,8}}\b", re.I)
_CODE_FIRST = re.compile(rf"\b\d{{4,8}}(?=\s+(?:is\s+)?(?:your\s+|the\s+)?(?:\w+\s+){{0,2}}{_CODE_WORD}(?![a-z]))", re.I)
_PASSWORD = re.compile(r"(\bpassword\s*(?:is|[:=])\s*)\S+", re.I)
_PHONE = re.compile(r"(?<![\d₹$€£.,])(?:\+\d{1,3}[ -]?)?(?:\(?\d{3,5}\)?[ .-]?)\d{3,5}(?:[ .-]?\d{1,5})?(?!\d)")


_MONEY_BEFORE = re.compile(r"(?:₹|\$|€|£|\b(?:rs|inr|usd|fee|fees|stipend|salary|pay|ctc|amount|deposit))\.?\s*(?:is|of|:|-)?\s*$", re.I)


def _luhn(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def _card(match: re.Match) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    return "[card number removed]" if 13 <= len(digits) <= 19 and _luhn(digits) else match.group(0)


def _phone(match: re.Match) -> str:
    digits = re.sub(r"\D", "", match.group(0))
    before = match.string[max(0, match.start() - 14): match.start()]
    # "10000-15000" and "INR 15000 - 20000" are amounts, not telephone numbers.
    if re.fullmatch(r"\d{4,6}\s?-\s?\d{4,6}", match.group(0).strip()) and digits.endswith("00"):
        return match.group(0)
    mobile = len(digits) == 10 and digits[0] in "6789" and not re.search(r"[₹$€£]|\b(?:rs|inr|usd)\.?\s*$", before, re.I)
    if _MONEY_BEFORE.search(before) and not match.group(0).lstrip().startswith("+") and not mobile:
        return match.group(0)
    return "[phone number removed]" if 10 <= len(digits) <= 13 else match.group(0)


def redact(text: str) -> str:
    kept: list[str] = []

    def hold(match: re.Match) -> str:
        kept.append(match.group(0))
        return f"\x00{len(kept) - 1}\x01"

    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")  # invisible characters hide a number from the patterns
    text = _KEEP.sub(hold, text.replace("\x00", "").replace("\x01", ""))
    text = _CARD.sub(_card, text)
    text = _AADHAAR.sub("[identity number removed]", text)
    text = _PAN.sub("[identity number removed]", text)
    text = _PASSPORT.sub(r"\1[identity number removed]", text)
    text = _CODE.sub(r"\1[code removed]", text)
    text = _CODE_FIRST.sub("[code removed]", text)
    text = _PASSWORD.sub(r"\1[password removed]", text)
    text = _PHONE.sub(_phone, text)
    return re.sub(r"\x00(\d+)\x01", lambda m: kept[int(m.group(1))], text)
