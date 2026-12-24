"""Text cleaning shared by the quote check and the raw-text scan.

Scam messages hide words from filters with styled letters (𝐑𝐬), zero-width
characters, look-alike Cyrillic letters and spaced-out words (O T P). Everything
that compares text goes through here first, so both sides are treated the same.
"""

import re
import unicodedata

_SPACE = re.compile(r"\s+")
_PUNCTUATION = str.maketrans({
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u02bc": "'", "`": "'", "\u00b4": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u00ab": '"', "\u00bb": '"',
    "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2212": "-",
    **{chr(0x0966 + n): str(n) for n in range(10)},  # Devanagari digits
})
# Cyrillic and Greek letters drawn like Latin ones; replaced only inside words that also contain Latin letters.
_CONFUSABLE = str.maketrans("аеорсхуіјѕԁһӏкмнтвοαεικνρτυχı", "aeopcxyijsdhlkmhtboaeiknptuxi")
_WORD = re.compile(r"\w+")
# "o t p", "o.t.p", "f . e . e": single characters with the same gap between them, never across a real word.
_SPACED_LETTERS = re.compile(r"(?<![a-z0-9])[a-z0-9]( ?[.\-_*] ?| )[a-z0-9](?![a-z0-9])(?:\1[a-z0-9](?![a-z0-9]))+")
_SPACED_RS = re.compile(r"(?<!\w)r[ .]s(?!\w)")
_GAPS = re.compile(r"[ \t]{2,}")


def _fix_word(match: re.Match) -> str:
    word = match.group(0)
    return word.translate(_CONFUSABLE) if re.search(r"[a-z]", word) and not word.isascii() else word


def clean(text: str) -> str:
    """Plain lower-case letters, ordinary punctuation, no invisible characters. Line breaks are kept."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf").translate(_PUNCTUATION).casefold()
    return _WORD.sub(_fix_word, text)


def normalise(text: str) -> str:
    """clean(), with every run of white space made one space."""
    return _SPACE.sub(" ", clean(text)).strip()


def join_spaced_letters(cleaned: str) -> str:
    """"o t p", "o.t.p" and "f . e . e" become "otp" and "fee"; long gaps become one space."""
    joined = _SPACED_LETTERS.sub(lambda m: re.sub(r"[ .\-_*]", "", m.group(0)), cleaned)
    return _GAPS.sub(" ", _SPACED_RS.sub("rs", joined))


def fence(name: str, body: str) -> str:
    """Wrap untrusted text in tags it cannot close: any look-alike of the tag inside it is removed first."""
    safe = re.sub(rf"<\s*/?\s*{re.escape(name)}\b[^>]*>?", "[tag removed]", body, flags=re.I)
    return f"<{name}>\n{safe}\n</{name}>"
