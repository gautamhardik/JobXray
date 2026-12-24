"""Limits and settings for JobXray, kept in one place. Every setting has a safe default."""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


def _list(name: str, default: str) -> list[str]:
    return [v.strip() for v in (os.getenv(name) or default).split(",") if v.strip()]


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name) or default)
    except ValueError:
        return default


def _flag(name: str, default: bool) -> bool:
    return (os.getenv(name) or ("1" if default else "0")) != "0"


# What one investigation may use
MAX_INPUT_CHARS = 10_000
MAX_URL_CHARS = 2_000
MAX_FETCHES = 14
MAX_RENDERED_FETCHES = 2  # pages read in a real browser (for careers pages that need JavaScript)
MAX_SEARCHES = 2
SEARCH_CACHE_DAYS = 7
MAX_MODEL_CALLS = 4
MAX_MODEL_CALLS_IMAGE = 5  # one extra call to transcribe screenshots
MODEL_TIMEOUT_SECONDS = 60.0
RUN_SECONDS = _int("RUN_SECONDS", 240)  # one investigation, start to finish
MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_SCREENSHOTS = 3
CHALLENGE_ROUNDS = 1

# What the server accepts
MAX_BODY_BYTES = MAX_SCREENSHOTS * (MAX_IMAGE_BYTES * 4 // 3 + 200) + 4 * MAX_INPUT_CHARS + 10_000
WORKERS = _int("WORKERS", 3)
MAX_WAITING = _int("MAX_WAITING", 6)  # investigations waiting for a worker before new ones are refused
PER_VISITOR_HOUR = _int("PER_VISITOR_HOUR", 5)
PER_VISITOR_DAY = _int("PER_VISITOR_DAY", 10)
PER_DAY_TOTAL = _int("PER_DAY_TOTAL", 60)  # all visitors together, to protect the model quota
RESULT_HOURS = _int("RESULT_HOURS", 24)  # results are deleted after this
BOT_CHECK_BITS = _int("BOT_CHECK_BITS", 14)  # size of the puzzle a browser solves before each check; 0 turns it off
TRUSTED_PROXIES = _int("TRUSTED_PROXIES", 0)  # how many proxies in front of the server add to X-Forwarded-For
# A Vercel function can only write to /tmp, and each copy has its own, so set DATABASE_URL to PostgreSQL there.
_LOCAL_DB = "/tmp/jobxray.db" if os.getenv("VERCEL") else (Path(__file__).resolve().parents[1] / "data" / "jobxray.db").as_posix()  # noqa: S108
DATABASE_URL = os.getenv("DATABASE_URL") or f"sqlite:///{_LOCAL_DB}"
ENABLE_DOCS = _flag("ENABLE_DOCS", False)
FRONTEND_ORIGINS = [o.rstrip("/") for o in _list("FRONTEND_ORIGINS", "http://localhost:3000")]  # a browser never sends the slash

# Model. Tried in order: free models are withdrawn without notice, so never depend on one.
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
TEXT_MODELS = _list("OPENROUTER_MODEL", "nvidia/nemotron-3.5-super-vl:free,z-ai/glm-5.3:free,prime-intellect/intellect-4:free")
# "local" reads screenshots on this server and sends the picture nowhere. "model" sends them to VISION_MODELS
# instead; the page and the privacy text then have to say so.
SCREENSHOT_READER = "model" if (os.getenv("SCREENSHOT_READER") or ("model" if os.getenv("VERCEL") else "local")).lower() == "model" else "local"
VISION_MODELS = _list("VISION_MODEL", "nvidia/nemotron-3.5-super-vl:free,particle-ai/particle-1:free,google/gemma-4-31b-it:free,google/gemma-4-26b-a4b-it:free")
# How long the model may think while reading the message. The other steps only pick links or repeat what a page
# says, and code checks both, so models that can skip thinking do so there (measured: 84 s down to 15 s).
MODEL_EFFORT = (os.getenv("MODEL_EFFORT") or "low").strip().lower()
CAN_SKIP_THINKING = _list("CAN_SKIP_THINKING", "nvidia/nemotron-3.5-super-vl:free,particle-ai/particle-1:free")
# "deny" uses only providers that do not keep prompts. Few free models qualify, so the default is "allow" and the app says so.
DATA_COLLECTION = "deny" if (os.getenv("OPENROUTER_DATA_COLLECTION") or "allow").lower() == "deny" else "allow"

SERPAPI_API_KEY = os.getenv("SERPAPI_API_KEY", "")  # optional; without it the search fallback is off
ON_VERCEL = bool(os.getenv("VERCEL"))
RENDER_PAGES = _flag("RENDER_PAGES", not ON_VERCEL)  # no browser can run inside a Vercel function
# A function host stops a program once its request is answered. With this on, the request that starts a check
# stays open, sending a space now and then, until the check is done.
HOLD_REQUEST = _flag("HOLD_REQUEST", ON_VERCEL)
INDEPENDENT_CHECKS = _flag("INDEPENDENT_CHECKS", True)  # Wikidata and domain-age lookups
REPORT_URL = os.getenv("REPORT_URL", "https://github.com/gautamhardik/JobXray/issues/new")
