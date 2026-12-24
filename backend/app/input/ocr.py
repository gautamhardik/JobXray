"""Read the text in a screenshot on this server. The picture is not sent anywhere.

Uses RapidOCR (PP-OCR models, run locally). A first pass reads Latin letters; if
it finds writing it cannot make sense of, a second pass reads Devanagari and the
better reading of each line is kept. Lines that were only wrapped by the width of
a chat bubble are joined again, so "pay Rs 500 to / hr@okaxis" is one sentence.
"""

import base64
import io
import logging
import re
import threading
import time
from dataclasses import dataclass

from PIL import Image

log = logging.getLogger("jobxray.ocr")

MAX_PIXELS = 25_000_000
SLICE = 1600  # tall screenshots are read in slices, or their text would be shrunk too far
OVERLAP = 160
CLEAR = 0.80  # below this a line is a guess
FORMATS = ("PNG", "JPEG", "WEBP")
_DEVANAGARI = re.compile(r"[\u0900-\u097f]")
_NONSENSE = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]")  # what the first model makes of Hindi
_engines: dict[str, object] = {}
_lock = threading.Lock()  # one reading at a time: it uses all the memory it is given


MIN_SIDE = 736
MAX_WIDTH = 2400
MAX_SLICES = 6
READ_SECONDS = 75
WAIT_SECONDS = 90


class Busy(Exception):
    """Other screenshots are being read and this one waited too long."""


class Unreadable(Exception):
    """Not an image this server can open."""


@dataclass
class Line:
    text: str
    score: float
    left: float
    top: float
    right: float
    bottom: float

    @property
    def height(self) -> float:
        return self.bottom - self.top


@dataclass
class Reading:
    text: str
    unclear: int  # lines that were seen but could not be read with confidence


def open_image(data_url: str) -> Image.Image:
    try:
        picture = Image.open(io.BytesIO(base64.b64decode(data_url.split(",", 1)[1])), formats=FORMATS)
        if picture.width * picture.height > MAX_PIXELS:  # checked from the header, before the pixels are unpacked
            raise Unreadable
        if picture.height > MAX_SLICES * (SLICE - OVERLAP) or picture.width > 12 * max(picture.height, MIN_SIDE):
            raise Unreadable  # a strip, not a screenshot
        rgba = picture.convert("RGBA")
        if rgba.width > MAX_WIDTH:
            rgba = rgba.resize((MAX_WIDTH, max(1, round(rgba.height * MAX_WIDTH / rgba.width))))
        # The reader enlarges a picture until its short side is 736 px. A sliver would become gigabytes,
        # so small pictures are set on a white page of at least that size instead.
        flat = Image.new("RGB", (max(rgba.width, MIN_SIDE), max(rgba.height, MIN_SIDE)), "white")
        flat.paste(rgba, mask=rgba.getchannel("A"))
        return flat
    except Unreadable:
        raise
    except Exception:  # damaged or hostile files fail in many ways
        raise Unreadable from None


def _engine(kind: str):
    if kind not in _engines:
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

        params = {"Global.log_level": "error", "Global.text_score": 0.0, "EngineConfig.onnxruntime.intra_op_num_threads": 2}
        if kind == "devanagari":  # fetched when the Docker image is built, where its SHA-256 is checked
            params |= {"Rec.lang_type": LangRec.DEVANAGARI, "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE}
        _engines[kind] = RapidOCR(params=params)
    return _engines[kind]


def _pass(kind: str, picture: Image.Image, offset: int) -> list[Line]:
    import numpy

    found = _engine(kind)(numpy.asarray(picture)[:, :, ::-1])
    if found.boxes is None:
        return []
    return [
        Line(text.strip(), float(score), float(min(p[0] for p in box)), float(min(p[1] for p in box)) + offset, float(max(p[0] for p in box)), float(max(p[1] for p in box)) + offset)
        for box, text, score in zip(found.boxes, found.txts, found.scores, strict=False) if text and text.strip()
    ]


def _overlap(a: Line, b: Line) -> float:
    """How much of the smaller line the two share (0 to 1)."""
    width = min(a.right, b.right) - max(a.left, b.left)
    height = min(a.bottom, b.bottom) - max(a.top, b.top)
    if width <= 0 or height <= 0:
        return 0.0
    return width * height / max(1.0, min((a.right - a.left) * a.height, (b.right - b.left) * b.height))


def _better(first: list[Line], second: list[Line]) -> list[Line]:
    """For each place, the reading that makes sense."""
    kept = list(first)
    for line in second:
        twins = [k for k in kept if _overlap(k, line) > 0.5]
        if not twins:
            kept.append(line)
        elif _DEVANAGARI.search(line.text) and all(_NONSENSE.search(t.text) or t.score < line.score for t in twins):
            kept = [k for k in kept if k not in twins] + [line]
    return kept


def _repair(text: str) -> str:
    """Letters this reader is known to confuse in words that matter here."""
    text = re.sub(r"\bAl\b(?=\s+[A-Z]|$)", "AI", text)
    text = re.sub(r"\bUPl\b", "UPI", text)
    return re.sub(r"[{\[](?=\d{1,3},\d{3}\b)", "₹", text)


def _join(lines: list[Line]) -> str:
    """Reading order, with wrapped lines put back together."""
    lines = sorted(lines, key=lambda line: (line.top, line.left))
    rows: list[Line] = []
    for line in lines:  # pieces of one row
        if rows and abs((rows[-1].top + rows[-1].bottom) - (line.top + line.bottom)) / 2 < 0.45 * min(rows[-1].height, line.height) and line.left >= rows[-1].right - 4:
            last = rows[-1]
            rows[-1] = Line(f"{last.text} {line.text}", min(last.score, line.score), last.left, min(last.top, line.top), line.right, max(last.bottom, line.bottom))
        else:
            rows.append(line)
    out: list[str] = []
    for number, row in enumerate(rows):
        before = rows[number - 1] if number else None
        block_right = max(r.right for r in rows[max(0, number - 6): number + 6] if abs(r.left - row.left) < 2 * row.height)
        wrapped = (
            before is not None
            and abs(before.left - row.left) < row.height
            and row.top - before.bottom < 0.55 * row.height
            and before.right - before.left > 0.62 * (block_right - before.left)
            and not re.search(r"[.!?।:]$", before.text)
        )
        if wrapped:
            out[-1] += f" {row.text}"
        else:
            out.append(row.text)
    return "\n".join(_repair(line) for line in out)


def read(data_url: str) -> Reading:
    picture = open_image(data_url)
    if not _lock.acquire(timeout=WAIT_SECONDS):
        raise Busy
    lines: list[Line] = []
    missed = 0
    began = time.monotonic()
    try:
        top = 0
        while True:
            if time.monotonic() - began > READ_SECONDS:
                missed += 1  # the rest was not read, and the result says so
                break
            part = picture.crop((0, top, picture.width, min(picture.height, top + SLICE)))
            found = _pass("latin", part, top)
            if any(line.score < CLEAR or _NONSENSE.search(line.text) for line in found):
                try:
                    found = _better(found, _pass("devanagari", part, top))
                except Exception as error:  # the extra model could not be loaded: keep the first reading
                    log.warning("devanagari pass failed", exc_info=error)
            lines += [line for line in found if all(_overlap(line, old) < 0.4 for old in lines)]
            if top + SLICE >= picture.height:
                break
            top += SLICE - OVERLAP
    finally:
        _lock.release()
    clear = [line for line in lines if line.score >= 0.6 and not _NONSENSE.search(line.text)]
    heights = sorted(line.height for line in clear) or [16.0]
    small = max(7.0, 0.45 * heights[len(heights) // 2])  # specks are not text; small print is
    return Reading(text=_join(clear), unclear=missed + len([x for x in lines if x not in clear and x.height > small and len(x.text) > 2]))
