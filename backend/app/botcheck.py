"""A small puzzle the browser solves before each check, so a script cannot start thousands for free.

No outside service and nothing to click: the server hands out a signed random text,
the browser looks for a number that gives the right kind of hash, and each puzzle
works once. It slows bulk abuse down; the limits per visitor and per day do the rest.
"""

import hashlib
import hmac
import secrets
import time

from pydantic import BaseModel, Field

from app import config
from app.store import store

VALID_SECONDS = 600


class Puzzle(BaseModel):
    salt: str = Field(max_length=64)
    bits: int = Field(ge=0, le=30)
    expires: int
    signature: str = Field(max_length=64)


class Proof(Puzzle):
    answer: int = Field(ge=0, le=2**40)


def _sign(salt: str, bits: int, expires: int) -> str:
    return store.keyed_hash(f"puzzle:{salt}:{bits}:{expires}")


def new_puzzle() -> Puzzle:
    salt, expires = secrets.token_hex(12), int(time.time()) + VALID_SECONDS
    bits = min(config.BOT_CHECK_BITS, 24)
    return Puzzle(salt=salt, bits=bits, expires=expires, signature=_sign(salt, bits, expires))


def solved(proof: Proof | None) -> bool:
    if config.BOT_CHECK_BITS <= 0:
        return True
    if proof is None or proof.bits != min(config.BOT_CHECK_BITS, 24) or proof.expires < time.time():
        return False
    if not hmac.compare_digest(proof.signature.encode(), _sign(proof.salt, proof.bits, proof.expires).encode()):
        return False
    digest = int.from_bytes(hashlib.sha256(f"{proof.salt}:{proof.answer}".encode()).digest(), "big")
    if digest >> (256 - proof.bits):
        return False
    return store.once(f"puzzle:{proof.salt}", proof.expires + 60)  # each puzzle works once
