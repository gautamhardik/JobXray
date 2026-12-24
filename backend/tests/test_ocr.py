"""Screenshots read on this server, with the real reader and its bundled model."""

import base64
import io
import struct
import zlib
from pathlib import Path

import numpy
import pytest
from PIL import Image

from app.evidence.scan import scan
from app.input import InputUnreadable, ocr
from app.input.image import transcribe
from app.input.ocr import Line, Unreadable, _better, _join
from app.investigation.extract import Extraction
from app.investigation.pipeline import run_from_image
from tests.helpers import ScriptedClient, saved_scraper

FIXTURES = Path(__file__).parent / "fixtures"


def url(data: bytes, kind="png") -> str:
    return f"data:image/{kind};base64,{base64.b64encode(data).decode()}"


@pytest.fixture(autouse=True)
def local(monkeypatch):
    monkeypatch.setattr("app.config.SCREENSHOT_READER", "local")


class NoPictures(ScriptedClient):
    def read_image(self, *args, **kwargs):
        raise AssertionError("a picture was sent to a model")


def test_a_dark_chat_is_read_and_stopped_without_sending_the_picture():
    client = NoPictures(Extraction(company=None, role=None, claims=[], funnel_stages=[]))
    result = run_from_image(url((FIXTURES / "chat_dark.png").read_bytes()), client, saved_scraper({}))
    assert result.decision == "STOP"
    text = result.source.transcription
    assert "registration fee by UPI to hr.desk@okaxis today." in text  # wrapped by the bubble, joined again
    assert "₹1,999" in text and "Data Analyst Internship" in text


def test_the_longer_sample_is_read_line_for_line():
    text, unclear = transcribe(url((FIXTURES / "fee_screenshot.png").read_bytes()), None)
    assert unclear == 0
    for part in ("Business Analyst Internship", "https://chat.whatsapp.com/example-invite", "Registration fee for the training is"):
        assert part in text
    assert any(a.kind == "payment" and a.strong for a in scan(text))


def test_a_blank_picture_says_so():
    blank = io.BytesIO()
    Image.new("RGB", (300, 300), "white").save(blank, "PNG")
    with pytest.raises(InputUnreadable, match="couldn't read any text"):
        transcribe(url(blank.getvalue()), None)


def test_a_picture_that_unpacks_to_something_huge_is_refused_from_its_header():
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    huge = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 60_000, 60_000, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(b"\x00" * 1000)) + chunk(b"IEND", b"")
    with pytest.raises(Unreadable):
        ocr.open_image(url(huge))
    with pytest.raises(Unreadable):
        ocr.open_image(url(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64))


def test_hindi_replaces_nonsense_and_unclear_lines_block_a_proceed(monkeypatch):
    nonsense, hindi = Line("天1,500計", 0.79, 0, 0, 200, 30), Line("शुल्क ₹1,500 जमा करें", 0.95, 0, 0, 200, 30)
    assert _better([nonsense], [hindi]) == [hindi]
    english = Line("Seat will be cancelled", 0.99, 0, 0, 200, 30)
    assert _better([english], [Line("Seat wil be cancelled", 0.9, 0, 0, 200, 30)]) == [english]
    monkeypatch.setattr(ocr, "read", lambda data: ocr.Reading("Nexora Technologies Business Analyst Internship", 2))
    client = ScriptedClient(Extraction(company=None, role=None, claims=[], funnel_stages=[]))
    result = run_from_image(url((FIXTURES / "chat_dark.png").read_bytes()), client, saved_scraper({}))
    assert "could not be read" in result.rule and any("2 lines" in n for n in result.notes)


def test_separate_bubbles_and_short_lines_stay_apart():
    rows = [Line("Stripe", 1, 10, 0, 60, 20), Line("AI Engineer", 1, 10, 22, 100, 42), Line("The annual US base salary range for", 1, 10, 80, 400, 100), Line("this role is $172,600", 1, 10, 103, 260, 123)]
    assert _join(rows).splitlines() == ["Stripe", "AI Engineer", "The annual US base salary range for this role is $172,600"]


def _hindi_reader_loads() -> bool:
    """A reader of its own, so trying it cannot change the one the app keeps."""
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    try:
        RapidOCR(params={"Global.log_level": "error", "Rec.lang_type": LangRec.DEVANAGARI, "Rec.ocr_version": OCRVersion.PPOCRV5, "Rec.model_type": ModelType.MOBILE})(
            numpy.full((48, 320, 3), 255, "uint8"), use_det=False, use_cls=False, use_rec=True)
    except Exception:
        return False
    return True


def test_hindi_for_real():
    if not _hindi_reader_loads():
        pytest.skip("the Devanagari model is not here and could not be downloaded")
    text, _ = transcribe(url((FIXTURES / "chat_hindi.png").read_bytes()), None)


def test_the_accepted_pillow_advisory_stays_out_of_reach():
    """CVE-2026-137940 needs a TIFF and ImageMath. No fixed version existed on 2026-12-23, so CI ignores it: keep this true."""
    tiff = io.BytesIO()
    Image.new("I", (4, 4)).save(tiff, "TIFF")
    for kind in ("png", "webp", "tiff"):
        with pytest.raises(Unreadable):
            ocr.open_image(url(tiff.getvalue(), kind))
    app = Path(__file__).parents[1] / "app"
    assert not [p.name for p in app.rglob("*.py") if "ImageMath" in p.read_text(encoding="utf-8")]
