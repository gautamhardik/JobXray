"""Quote check: a quoted passage counts only if it really appears in its source.

Letter case, white space, quotation marks, styled letters and invisible
characters are evened out first (app/text.py); wording is not.
"""

from app.text import normalise


def quote_in_text(quote: str, source: str) -> bool:
    quote = normalise(quote)
    return bool(quote) and quote in normalise(source)
