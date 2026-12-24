"""One JSON line per event, without the person's text.

Errors are logged as their type and where they happened. The message of an
exception is left out, because it can quote the input.
"""

import json
import logging
import sys
import time
import traceback
from pathlib import Path

_PLAIN = set(logging.makeLogRecord({}).__dict__) | {"message", "asctime", "taskName"}
_ROOT = str(Path(__file__).resolve().parents[1])


class JsonLines(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line = {"time": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(record.created)), "level": record.levelname, "logger": record.name, "event": record.getMessage()}
        line.update({k: v for k, v in record.__dict__.items() if k not in _PLAIN})
        if record.exc_info and record.exc_info[0]:
            frames = traceback.extract_tb(record.exc_info[2])
            line["error"] = record.exc_info[0].__name__
            line["at"] = [f"{f.filename.replace(_ROOT, '').lstrip('/\\')}:{f.lineno}" for f in frames if _ROOT in f.filename and ".venv" not in f.filename][-4:]
        return json.dumps(line, ensure_ascii=False, default=str)


def set_up() -> None:
    logger = logging.getLogger("jobxray")
    if not logger.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(JsonLines())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    # These log full addresses, which can hold an API key or what the person is checking.
    for noisy in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
