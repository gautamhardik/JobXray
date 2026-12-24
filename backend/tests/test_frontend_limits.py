"""The page's default limits are the server's limits."""

import re
from pathlib import Path

from app import config


def test_the_page_and_the_server_agree():
    text = (Path(__file__).parents[2] / "frontend" / "lib" / "api.ts").read_text(encoding="utf-8")
    block = text.split("DEFAULT_LIMITS: Limits = {")[1].split("}")[0]
    values = {k: v.strip() for k, v in re.findall(r"(\w+): ([^,]+),", block)}
    number = lambda v: eval(v.replace("_", ""))  # noqa: E731 - "2 * 1024 * 1024"
    assert number(values["max_input_chars"]) == config.MAX_INPUT_CHARS
    assert number(values["max_image_bytes"]) == config.MAX_IMAGE_BYTES
    assert number(values["max_screenshots"]) == config.MAX_SCREENSHOTS
