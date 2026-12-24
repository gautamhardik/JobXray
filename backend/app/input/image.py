"""Screenshot input: turn the picture into text, on this server unless set otherwise.

The person sees the transcription, and every excerpt is checked against it.
An unreadable image is an error, never a guess.
See spec.md > Components > Backend > app/input/image.py.
"""

import base64
import binascii
import re
from pathlib import Path

from app import config
from app.config import MAX_IMAGE_BYTES, MAX_INPUT_CHARS, MAX_SCREENSHOTS
from app.input import InputUnreadable
from app.llm.llm_client import LLMClient, ModelCallError

PROMPT = (Path(__file__).parent.parent / "prompts" / "transcribe.md").read_text(encoding="utf-8")
DATA_URL = re.compile(r"^data:image/(png|jpeg|jpg|webp);base64,(.+)$", re.S)
NO_TEXT = "JobXray couldn't read any text in that screenshot. Paste the text instead."
TOO_BIG = f"That screenshot is larger than {MAX_IMAGE_BYTES // 1024 // 1024} MB. Crop it or take a smaller one."
SIGNATURES = {
    "png": (b"\x89PNG\r\n\x1a\n",),
    "jpeg": (b"\xff\xd8\xff",),
    "jpg": (b"\xff\xd8\xff",),
    "webp": (b"RIFF",),
}


def validate_image(data_url: str) -> None:
    """PNG, JPEG, or WebP as a base64 data URL, at most MAX_IMAGE_BYTES. Checked before any model call."""
    match = DATA_URL.match(data_url.strip())
    if not match:
        raise InputUnreadable("Only PNG, JPEG, or WebP screenshots can be investigated.")
    kind, encoded = match.groups()
    if len(encoded) * 3 // 4 > MAX_IMAGE_BYTES:
        raise InputUnreadable(TOO_BIG)
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise InputUnreadable("That screenshot could not be read. Try pasting it again.") from None
    if len(raw) > MAX_IMAGE_BYTES:
        raise InputUnreadable(TOO_BIG)
    if not raw.startswith(SIGNATURES[kind]) or (kind == "webp" and raw[8:12] != b"WEBP"):
        raise InputUnreadable("That file is not a valid image.")


def transcribe(data_urls: str | list[str], client: LLMClient) -> tuple[str, int]:
    """(text of up to MAX_SCREENSHOTS screenshots in the order given, lines that could not be read clearly)."""
    urls = [data_urls] if isinstance(data_urls, str) else list(data_urls)
    if not urls:
        raise InputUnreadable("Add a screenshot before investigating.")
    if len(urls) > MAX_SCREENSHOTS:
        raise InputUnreadable(f"Add at most {MAX_SCREENSHOTS} screenshots at a time.")
    for url in urls:
        validate_image(url)
    text, unclear = _with_model(urls, client) if config.SCREENSHOT_READER == "model" else _here(urls)
    if len(text.split()) < 3:
        raise InputUnreadable(NO_TEXT)
    # Text that does not fit is not thrown away quietly: it counts as a part that was not read.
    return text[:MAX_INPUT_CHARS], unclear + (1 if len(text) > MAX_INPUT_CHARS else 0)


def _here(urls: list[str]) -> tuple[str, int]:
    """Read on this server; the pictures go nowhere else."""
    from app.input import ocr

    texts, unclear = [], 0
    for url in urls:
        try:
            reading = ocr.read(url)
        except ocr.Unreadable:
            raise InputUnreadable("That screenshot could not be opened, or is too long or too narrow to read. Take a new one of just the messages, or paste the text instead.") from None
        except ocr.Busy:
            raise InputUnreadable("JobXray is reading other screenshots right now. Try again in a minute, or paste the text instead.") from None
        unclear += reading.unclear
        # Overlapping screenshots repeat messages: each line is kept once.
        known = {line for text in texts for line in text.splitlines()}
        texts.append("\n".join(line for line in reading.text.splitlines() if len(line) < 25 or line not in known))
    return "\n".join(t for t in texts if t), unclear


def _with_model(urls: list[str], client: LLMClient) -> tuple[str, int]:
    instruction = (
        "Transcribe all the text in this screenshot."
        if len(urls) == 1
        else f"Transcribe all the text in these {len(urls)} screenshots, in order. They are one conversation or post."
    )
    try:
        text = client.read_image(PROMPT, instruction, [u.strip() for u in urls])
    except ModelCallError as error:
        if not error.retryable:
            raise
        raise InputUnreadable("The free services that read screenshots are busy right now. Copy the text of the message and paste it instead, or try again later.") from None
    return ("" if text.strip().strip(".\"'`*") == "NO_TEXT" else text), 0
