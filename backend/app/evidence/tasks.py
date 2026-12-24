"""Task-based work: being paid to like videos, rate hotels, or review products.

No genuine employer pays for likes, ratings, or "prepaid tasks"; it is the opening
move of the task scam, which asks for money a few tasks later. The model labels a
claim as a task scheme; this check confirms the excerpt really describes one.
"""

import re

from app.text import clean

_ACT = r"(?:lik(?:e|es|ing)|subscrib(?:e|ing)|follow(?:ing)?|rat(?:e|es|ing|ings)|reviews?|reviewing|5[- ]star|five[- ]star|thumbs[- ]up)"
_THING = r"(?:videos?|channels?|youtube|instagram|telegram|google maps|hotels?|restaurants?|products?|apps?|movies?|posts?|pages?|accounts?)"
TASK_WORK = re.compile(
    rf"\b{_ACT}\b[^.]{{0,60}}\b{_THING}\b|\b{_THING}\b[^.]{{0,40}}\b{_ACT}\b|\bper (?:like|review|rating|follow|subscri\w+|task)\b"
    r"|\b(?:prepaid|merchant|premium|optimi[sz]ation|recharge) tasks?\b|\border grabbing\b|\bproduct boost\w*\b|लाइक|सब्सक्राइब",
    re.I,
)


def is_task_scheme(text: str) -> bool:
    return bool(TASK_WORK.search(clean(text)))
