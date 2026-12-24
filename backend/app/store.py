"""Where investigations, limits and lookups are kept: SQLite by default, PostgreSQL with DATABASE_URL.

Results survive a restart and can be read by any server process. They are deleted
after RESULT_HOURS, or at once when the person asks. The submitted message itself
is never stored; a result holds the short quotes it is built on.
"""

import hashlib
import hmac
import json
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine

from app.config import DATABASE_URL, RESULT_HOURS

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS investigations (
        id VARCHAR(64) PRIMARY KEY, status VARCHAR(16) NOT NULL, steps TEXT NOT NULL, result TEXT, error TEXT,
        input_hash VARCHAR(64), created_at DOUBLE PRECISION NOT NULL, updated_at DOUBLE PRECISION NOT NULL, expires_at DOUBLE PRECISION NOT NULL)""",
    "CREATE INDEX IF NOT EXISTS investigations_input ON investigations (input_hash)",
    "CREATE INDEX IF NOT EXISTS investigations_expiry ON investigations (expires_at)",
    "CREATE TABLE IF NOT EXISTS counters (name VARCHAR(160) PRIMARY KEY, n INTEGER NOT NULL, expires_at DOUBLE PRECISION NOT NULL)",
    "CREATE TABLE IF NOT EXISTS lookups (name VARCHAR(80) PRIMARY KEY, value TEXT NOT NULL, expires_at DOUBLE PRECISION NOT NULL)",
)
SILENT_SECONDS = 150  # no sign of life for this long: the server that ran it has stopped
INTERRUPTED = "This investigation was interrupted. Start it again."


def _engine_url(url: str) -> str:
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url.removeprefix(prefix)
    return url


class Store:
    def __init__(self, url: str = DATABASE_URL):
        self._url = _engine_url(url)
        self._engine: Engine | None = None
        self._lock = threading.Lock()
        self._cleaned = 0.0

    @property
    def engine(self) -> Engine:
        with self._lock:
            if self._engine is None:
                options: dict[str, Any] = {"pool_pre_ping": True, "hide_parameters": True}  # an error never prints stored text
                if self._url.startswith("sqlite"):
                    options["connect_args"] = {"timeout": 15, "check_same_thread": False}
                    if self._url.startswith("sqlite:///") and len(self._url) > 10:
                        Path(self._url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
                engine = create_engine(self._url, **options)
                if self._url.startswith("sqlite"):
                    @event.listens_for(engine, "connect")
                    def _pragmas(connection, _record):
                        connection.execute("PRAGMA journal_mode=WAL")
                        connection.execute("PRAGMA secure_delete=ON")
                with engine.begin() as db:
                    for statement in _SCHEMA:
                        db.execute(text(statement))
                self._engine = engine
            return self._engine

    def _run(self, sql: str, **values):
        with self.engine.begin() as db:
            done = db.execute(text(sql), values)
            return done.mappings().all() if done.returns_rows else done.rowcount

    def close(self) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None

    # Investigations

    def create(self, steps: list[dict], input_hash: str | None) -> str:
        self.clean_up()
        now, job_id = time.time(), secrets.token_urlsafe(18)
        self._run(
            "INSERT INTO investigations (id, status, steps, input_hash, created_at, updated_at, expires_at) VALUES (:id, 'running', :steps, :hash, :now, :now, :end)",
            id=job_id, steps=json.dumps(steps), hash=input_hash, now=now, end=now + RESULT_HOURS * 3600,
        )
        return job_id

    def save_steps(self, job_id: str, steps: list[dict]) -> bool:
        """False when the investigation was cancelled or deleted, so the work can stop."""
        return self._run(
            "UPDATE investigations SET steps = :steps, updated_at = :now WHERE id = :id AND status = 'running'",
            id=job_id, steps=json.dumps(steps), now=time.time(),
        ) > 0

    def still_working(self, job_ids: list[str]) -> None:
        """Called regularly for waiting and running work, so a long wait is not taken for a stopped server."""
        for job_id in job_ids:
            self._run("UPDATE investigations SET updated_at = :now WHERE id = :id AND status = 'running'", id=job_id, now=time.time())

    def finish(self, job_id: str, result: str | None = None, error: str | None = None, reusable: bool = True) -> None:
        self._run(
            "UPDATE investigations SET status = :status, result = :result, error = :error, updated_at = :now WHERE id = :id",
            id=job_id, status="failed" if error else "done", result=result, error=error, now=time.time(),
        )
        if not reusable:  # an answer made while a service was down is not handed to the next person who asks
            self._run("UPDATE investigations SET input_hash = NULL WHERE id = :id", id=job_id)

    def get(self, job_id: str) -> dict | None:
        rows = self._run("SELECT * FROM investigations WHERE id = :id AND expires_at > :now", id=job_id, now=time.time())
        if not rows:
            return None
        row = dict(rows[0])
        if row["status"] == "running" and time.time() - row["updated_at"] > SILENT_SECONDS:
            row.update(status="failed", error=INTERRUPTED)  # its server stopped before it finished
        return row

    def copy_recent(self, input_hash: str, max_age: float) -> str | None:
        """The same input was checked a short while ago: a new record with that result, or None."""
        rows = self._run(
            "SELECT * FROM investigations WHERE input_hash = :hash AND status = 'done' AND created_at > :since AND expires_at > :now ORDER BY created_at DESC LIMIT 1",
            hash=input_hash, since=time.time() - max_age, now=time.time(),
        )
        if not rows:
            return None
        job_id = self.create(json.loads(rows[0]["steps"]), None)  # no hash: a copy never extends the life of a result
        self.finish(job_id, result=rows[0]["result"])
        return job_id

    def delete(self, job_id: str) -> bool:
        return self._run("DELETE FROM investigations WHERE id = :id", id=job_id) > 0

    # Counters for limits

    def count(self, name: str, seconds: int) -> int:
        """Add one to a counter that ends with the current window; returns the new value."""
        window = int(time.time() // seconds)
        return self._run(
            "INSERT INTO counters (name, n, expires_at) VALUES (:name, 1, :end) ON CONFLICT (name) DO UPDATE SET n = counters.n + 1 RETURNING n",
            name=f"{name}:{seconds}:{window}", end=(window + 1) * seconds,
        )[0]["n"]

    def once(self, name: str, until: float) -> bool:
        """True the first time this name is seen before `until`; False every time after."""
        return self._run(
            "INSERT INTO counters (name, n, expires_at) VALUES (:name, 1, :end) ON CONFLICT (name) DO UPDATE SET n = counters.n + 1 RETURNING n",
            name=name, end=until,
        )[0]["n"] == 1

    # Saved lookups (names are hashed, so company names are not readable in the table)

    def _name(self, kind: str, key: str) -> str:
        return f"{kind}:{hashlib.sha256(key.encode()).hexdigest()[:40]}"

    def recall(self, kind: str, key: str) -> Any | None:
        rows = self._run("SELECT value FROM lookups WHERE name = :name AND expires_at > :now", name=self._name(kind, key), now=time.time())
        return json.loads(rows[0]["value"]) if rows else None

    def remember(self, kind: str, key: str, value: Any, seconds: float) -> None:
        self._run(
            "INSERT INTO lookups (name, value, expires_at) VALUES (:name, :value, :end) ON CONFLICT (name) DO UPDATE SET value = excluded.value, expires_at = excluded.expires_at",
            name=self._name(kind, key), value=json.dumps(value), end=time.time() + seconds,
        )

    def secret(self) -> bytes:
        """A random key made once per database. Visitor addresses are only ever stored hashed with it."""
        kept = getattr(self, "_secret", None)
        if kept:
            return kept  # it never changes, so the database is asked once per process
        self._run(
            "INSERT INTO lookups (name, value, expires_at) VALUES ('secret', :value, :end) ON CONFLICT (name) DO NOTHING",
            value=json.dumps(secrets.token_hex(32)), end=time.time() + 100 * 365 * 86400,
        )
        self._secret = json.loads(self._run("SELECT value FROM lookups WHERE name = 'secret'")[0]["value"]).encode()
        return self._secret

    def keyed_hash(self, value: str) -> str:
        return hmac.new(self.secret(), value.encode(), hashlib.sha256).hexdigest()

    # Upkeep

    def clean_up(self, every: float = 300) -> None:
        if time.time() - self._cleaned < every:
            return
        self._cleaned = time.time()
        for table in ("investigations", "counters", "lookups"):
            self._run(f"DELETE FROM {table} WHERE expires_at < :now", now=time.time())  # noqa: S608 - fixed table names
        if self._url.startswith("sqlite"):  # deleted text also leaves the write-ahead file
            with self.engine.connect() as db:
                db.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")

    def health(self) -> dict[str, int]:
        rows = self._run("SELECT status, COUNT(*) AS n FROM investigations GROUP BY status")
        return {row["status"]: row["n"] for row in rows}


store = Store()
