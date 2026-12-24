"""Does a host imitate the company's official site?

"impersonation" is an accusation and leads to a STOP, so it needs a clear pattern:
the official name spelled with look-alike letters, used as a sub-domain of another
site, or joined to a hiring word. Anything less certain is "suspicious", which only
holds back a PROCEED. Real second sites (metacareers.com) are recognised first.
"""

import re
import unicodedata
from typing import Literal

import idna

from app.text import _CONFUSABLE
from app.web.domains import SISTER_DOMAINS, label_of, registrable

_HIRING = r"careers?|jobs?|hiring|hire|recruit(?:s|er|ers|ing|ment)?|hr|interns?|internships?|offers?|apply|onboarding|joining|selection|placements?|vacanc(?:y|ies)|openings?|work|portal|desk|interview|talent|staffing|employment|workfromhome|wfh"
_FILLER = r"india|in|usa|us|uk|global|intl|online|official|team|dept|now|group|corp|inc|ltd|pvt|tech|the|my|for|at|\d+|-"
_DRESSED = re.compile(rf"(?:{_HIRING}|{_FILLER})+")
_HIRING_PART = re.compile(_HIRING)
_SWAPS = (("rn", "m"), ("vv", "w"), ("0", "o"), ("1", "l"), ("i", "l"), ("5", "s"), ("3", "e"), ("@", "a"))


def _skeleton(label: str) -> str:
    for shown, real in _SWAPS:
        label = label.replace(shown, real)
    return label


def _shown(label: str) -> str:
    """How an international name looks to a person: xn--... decoded, foreign letters read as the Latin ones they resemble."""
    if label.startswith("xn--"):
        try:
            label = idna.decode(label)
        except (idna.IDNAError, UnicodeError):
            return label
    if label.isascii():
        return label
    plain = "".join(c for c in unicodedata.normalize("NFKD", label) if not unicodedata.combining(c))
    return plain.translate(_CONFUSABLE)


def _distance(a: str, b: str) -> int:
    """Edits between two names, where swapping two neighbouring letters is one edit."""
    rows = [list(range(len(b) + 1))]
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            best = min(rows[-1][j] + 1, row[-1] + 1, rows[-1][j - 1] + (x != y))
            if i > 1 and j > 1 and x == b[j - 2] and a[i - 2] == y:
                best = min(best, rows[-2][j - 2] + 1)
            row.append(best)
        rows.append(row)
    return rows[-1][-1]


def compare(host: str, company_tokens: list[str], official: str, sisters: frozenset[str] = frozenset()) -> Literal["same", "impersonation", "suspicious", "unrelated"]:
    """host against the official domain. sisters: other sites the official pages themselves link to as their own."""
    base, real = registrable(host), registrable(official)
    if base == real or base in sisters or base in SISTER_DOMAINS.get(real, ()):
        return "same"
    label, name = _shown(label_of(host)), label_of(official)
    parts = host.split(".")[: -len(base.split("."))]
    if name in parts and len(name) >= 3 or f".{real}." in f".{host}.":
        return "impersonation"  # infosys.com.apply-now.xyz
    if label == name and label_of(host) != name:
        return "impersonation"  # drawn with foreign letters to look the same
    if label == name:
        return "suspicious"  # infosys.co: could be a country site, could be a squatter
    if len(name) >= 5 and (_skeleton(label) == _skeleton(name) or (len(name) >= 6 and _distance(label, name) == 1)):
        return "impersonation"  # lnfosys.com
    for token in dict.fromkeys([name, *company_tokens]):
        if len(token) < 3 or token not in label:
            continue
        rest = label.replace(token, "", 1).strip("-")
        clean_edge = label.startswith(token) or label.endswith(token)
        if clean_edge and rest and _DRESSED.fullmatch(rest) and _HIRING_PART.search(rest):
            return "impersonation"  # tcs-careers-india.in, infosysonboarding.in
        if len(token) >= 5 or (clean_edge and "-" in label):
            return "suspicious"
    if len(name) >= 5:
        for piece in label.split("-"):
            if piece != label and piece != name and _skeleton(piece) == _skeleton(name):
                return "impersonation"
    return "unrelated"


def looks_like(host: str, tokens: list[str], official: str) -> bool:
    return compare(host, tokens, official) == "impersonation"
