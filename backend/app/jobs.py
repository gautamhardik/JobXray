"""Investigations run in the background and are read by id.

State lives in the store, so any server process can answer a poll and finished
results survive a restart. The queue is short and has a limit: beyond it, new
investigations are refused with a clear message instead of piling up in memory.
"""

import json
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Literal

from pydantic import BaseModel

from app.config import MAX_WAITING, WORKERS
from app.investigation.progress import Progress, Step
from app.investigation.result import InvestigationResult
from app.store import Store, store

HEARTBEAT_SECONDS = 30
# Wording that marks an answer made while the model or a check was unavailable (pipeline.py, facts.py).
NOT_A_FULL_ANSWER = ("The AI model was not available", "checks could not run")
log = logging.getLogger("jobxray.jobs")


class Busy(Exception):
    """Every worker is taken and the waiting list is full."""


class Cancelled(Exception):
    """The person cancelled or deleted this investigation."""


class InvestigationStatus(BaseModel):
    id: str
    status: Literal["running", "done", "failed"]
    steps: list[Step]
    result: InvestigationResult | None = None
    error: str | None = None
    expires_at: float


class Jobs:
    def __init__(self, workers: int = WORKERS, waiting: int = MAX_WAITING, run_inline: bool = False, keep: Store = store):
        self._executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="investigation")
        self._places = threading.BoundedSemaphore(workers + waiting)
        self._alive: set[str] = set()
        self._closing = threading.Event()
        self._pulse: threading.Thread | None = None
        self._lock = threading.Lock()
        self.store = keep
        self.run_inline = run_inline  # tests run investigations synchronously

    @property
    def taken(self) -> int:
        return len(self._alive)

    def working(self, job_id: str) -> bool:
        """Whether this process is still running or holding this investigation."""
        with self._lock:
            return job_id in self._alive

    def _beat(self) -> None:
        while not self._closing.wait(HEARTBEAT_SECONDS):
            with self._lock:
                working = list(self._alive)
            try:
                self.store.still_working(working)
            except Exception as error:
                log.error("heartbeat failed", exc_info=error)

    def start(
        self, progress: Progress, work: Callable[[Progress], InvestigationResult], explain: Callable[[Exception], str], input_hash: str | None = None
    ) -> str:
        if not self._places.acquire(blocking=False):
            raise Busy
        try:
            job_id = self.store.create([s.model_dump() for s in progress.snapshot()], input_hash)
        except Exception:
            self._places.release()
            raise
        with self._lock:
            self._alive.add(job_id)
            if self._pulse is None and not self.run_inline:
                self._pulse = threading.Thread(target=self._beat, daemon=True, name="heartbeat")
                self._pulse.start()

        def save(steps: list[Step]) -> None:
            if not self.store.save_steps(job_id, [s.model_dump() for s in steps]):
                raise Cancelled

        def run() -> None:
            began = time.monotonic()
            outcome = "done"
            try:
                save(progress.snapshot())  # cancelled while waiting?
                progress.on_change = save
                result = work(progress)
                dumped = result.model_dump_json()
                self.store.finish(job_id, result=dumped, reusable=not any(mark in dumped for mark in NOT_A_FULL_ANSWER))
                log.info("investigation finished", extra={
                    "job": job_id[:6], "decision": result.decision, "seconds": round(time.monotonic() - began, 1),
                    "model_calls": result.model_calls, "fetches": result.fetches, "searches": result.searches,
                })
            except Cancelled:
                outcome = "cancelled"
                log.info("investigation cancelled", extra={"job": job_id[:6]})
            except Exception as error:  # every failure becomes a plain message, never a partial result
                outcome = type(error).__name__
                expected = explain(error) == str(error)
                log.log(logging.INFO if expected else logging.ERROR, "investigation failed", extra={
                    "job": job_id[:6], "kind": outcome, "seconds": round(time.monotonic() - began, 1),
                }, exc_info=None if expected else error)
                try:
                    self.store.finish(job_id, error=explain(error))
                except Exception as broken:
                    log.error("could not save the failure", extra={"job": job_id[:6]}, exc_info=broken)
            finally:
                with self._lock:
                    self._alive.discard(job_id)
                self._places.release()

        if self.run_inline:
            run()
        else:
            self._executor.submit(run)
        return job_id

    def get(self, job_id: str) -> InvestigationStatus | None:
        row = self.store.get(job_id)
        if row is None:
            return None
        return InvestigationStatus(
            id=job_id, status=row["status"], steps=json.loads(row["steps"]), error=row["error"], expires_at=row["expires_at"],
            result=InvestigationResult.model_validate_json(row["result"]) if row["status"] == "done" else None,
        )

    def stop(self) -> None:
        self._closing.set()
        self._executor.shutdown(wait=False, cancel_futures=True)
