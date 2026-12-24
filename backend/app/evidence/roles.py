"""Is this role really on this page? Decided by code, for every source of a listing.

All the telling words of the role must appear close together on one line, at the
same level: "Data Analyst" is not confirmed by "Senior Data Analyst", nor by a
sentence that mentions data in one place and analysts in another.
"""

import re

from app.text import clean

GENERIC_ROLE_WORDS = {
    "intern", "interns", "internship", "internships", "trainee", "job", "jobs", "opening", "openings", "vacancy",
    "fresher", "freshers", "remote", "wfh", "part", "time", "full", "work", "from", "home", "the", "a", "an",
    "of", "for", "and", "in", "at", "program", "programme", "role", "position", "paid", "online", "hybrid", "onsite",
}
LEVELS = {"senior", "sr", "lead", "principal", "staff", "head", "director", "manager", "vp", "chief", "architect"}
CLOSED = re.compile(
    r"\b(?:no longer (?:accepting|open|available|hiring)|applications? (?:are |is )?(?:now )?closed|(?:position|job|role|vacancy|opening) (?:is |has been |has )?(?:closed|filled|expired)"
    r"|not (?:currently )?hiring|we(?:'re| are) not hiring|do not (?:offer|have|hire))\b"
)


# A line that names the role to deny it, or to warn about it.
NOT_OFFERED = re.compile(r"\b(?:not|no|never|without|don't|doesn't|isn't|aren't|beware|fake|fraud\w*|scams?|bogus|unauthori[sz]ed|impersonat\w*|warning|caution|former|past|previous|discontinued|cancell?ed)\b")


def role_words(role: str) -> list[str]:
    return [w for w in re.findall(r"[a-z0-9+#]+", clean(role)) if w not in GENERIC_ROLE_WORDS]


def _word_pattern(word: str) -> str:
    """The word in its working forms, so "Development" finds "Developer" and "Engineering" finds "Engineer",
    but "Analyst" does not find "analyse"."""
    base = re.sub(r"(?:ment|ing|ers?|s)$", "", word) if len(word) >= 7 else word.removesuffix("s") if len(word) >= 5 and not word.endswith("ss") else word
    return rf"(?<![a-z0-9]){re.escape(base)}(?:ment|ing|ers?|eers?|s|es)?(?![a-z0-9])"


def role_in(role: str, text: str) -> str | None:
    """The line that lists this role, or None."""
    words = role_words(role)
    if not words:
        return None
    patterns = [_word_pattern(w) for w in words]
    between = r"(?:[^a-z0-9\n]|\b(?:and|of|in|for|the|to|at)\b){0,20}?"  # "Analyst - Business", never "Software Test Engineer"
    loose = [re.compile(between.join(order)) for order in (patterns, patterns[::-1])]
    exact = [re.compile(r"[ /,&-]{1,3}".join(patterns))]  # in running prose the title must be written out
    wants_intern = bool(re.search(r"\b(?:intern|trainee)", clean(role)))
    levels = LEVELS & set(re.findall(r"[a-z]+", clean(role)))
    lines = text.splitlines()
    for number, line in enumerate(lines):
        low = clean(line)
        if len(words) == 1 and len(low) > 90:  # one ordinary word in a long sentence proves nothing
            continue
        match = next((m for m in (o.search(low) for o in (loose if len(low) <= 100 else exact)) if m), None)
        if not match:
            continue
        around = low[max(0, match.start() - 30): match.end() + 20]
        if (LEVELS & set(re.findall(r"[a-z]+", around))) - levels:
            continue
        has_intern = bool(re.search(r"\b(?:intern|interns|internships?|trainees?)\b", low[max(0, match.start() - 60): match.end() + 60]))
        if has_intern != wants_intern:
            continue
        if CLOSED.search(low) or NOT_OFFERED.search(low) or any(CLOSED.search(clean(near)) for near in lines[number + 1: number + 3]):
            continue
        return line.strip()[:200]
    return None


def location_missing(location: str | None, listing_text: str) -> bool:
    """The message names a place that the listing never mentions."""
    if not location:
        return False
    places = [w for w in re.findall(r"[a-z]{4,}", clean(location)) if w not in {"remote", "india", "work", "from", "home", "hybrid", "onsite", "office", "location", "anywhere"}]
    listing = clean(listing_text)
    same = {"bengaluru": "bangalore", "bangalore": "bengaluru", "gurugram": "gurgaon", "gurgaon": "gurugram", "mumbai": "bombay"}
    return bool(places) and not any(p in listing or same.get(p, p) in listing for p in places)
