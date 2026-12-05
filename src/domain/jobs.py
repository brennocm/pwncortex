"""In-process background jobs with status persisted in the ``jobs`` table.

Each job runs in a worker thread with its own DB session. With
``PWNCORTEX_JOBS_SYNC=1`` (tests) jobs run inline in the caller's thread.
"""

import datetime
import json
import logging
import traceback
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlalchemy.orm import Session

from src.data import database
from src.data.models import Import, Job
from src.domain.common import env_flag

_log = logging.getLogger("pwncortex.jobs")
_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="pwncortex-job")


class JobError(Exception):
    """Raised by job functions for an expected failure with a user-facing message."""


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=None)


class JobContext:
    def __init__(self, job_id: str, db: Session):
        self.job_id = job_id
        self.db = db

    def progress(self, pct: int, message: str | None = None) -> None:
        # Kept in memory: writing it to SQLite would contend with the job's own
        # open write transaction. The API merges it into the job row on read.
        _live[self.job_id] = (max(0, min(100, int(pct))), (message or "")[:250] or None)


_live: dict[str, tuple[int, str | None]] = {}


def live_progress(job_id: str) -> tuple[int, str | None] | None:
    return _live.get(job_id)


JobFn = Callable[..., Any]


def submit(db: Session, kind: str, project_id: str | None, fn: JobFn, *args, **kwargs) -> Job:
    """Create the job row and schedule ``fn(ctx, *args, **kwargs)``."""
    job = Job(kind=kind, project_id=project_id, status="queued")
    db.add(job)
    db.commit()
    db.refresh(job)
    if env_flag("PWNCORTEX_JOBS_SYNC"):
        _run(job.id, fn, args, kwargs)
        db.refresh(job)
    else:
        _executor.submit(_run, job.id, fn, args, kwargs)
    return job


def _run(job_id: str, fn: JobFn, args, kwargs) -> None:
    db = database.SessionLocal()
    try:
        job = db.get(Job, job_id)
        if not job:
            return
        job.status = "running"
        job.started_at = _now()
        db.commit()
        ctx = JobContext(job_id, db)
        try:
            result = fn(ctx, *args, **kwargs)
            db.commit()
            job = db.get(Job, job_id)
            job.status = "done"
            job.progress = 100
            job.result_json = json.dumps(result, default=str) if result is not None else None
        except JobError as exc:
            db.rollback()
            job = db.get(Job, job_id)
            job.status = "failed"
            job.error = str(exc)
        except Exception as exc:  # noqa: BLE001 - jobs must never kill the worker
            db.rollback()
            _log.error("Job %s (%s) failed:\n%s", job_id, fn.__name__, traceback.format_exc())
            job = db.get(Job, job_id)
            job.status = "failed"
            job.error = f"Erro inesperado: {type(exc).__name__}. Veja os logs da API."
        job.finished_at = _now()
        db.commit()
    finally:
        _live.pop(job_id, None)
        db.close()


def fail_interrupted(db: Session) -> int:
    """At startup: jobs left running/queued by a previous process are marked failed."""
    rows = db.query(Job).filter(Job.status.in_(["queued", "running"])).all()
    for job in rows:
        job.status = "failed"
        job.error = "Interrompido por reinício do servidor."
        job.finished_at = _now()
    # imports carry their own status; a failed import can be undone or retried
    db.query(Import).filter(Import.status.in_(["queued", "running"])).update(
        {"status": "failed", "warnings": json.dumps(["Interrompido por reinício do servidor."])},
        synchronize_session=False,
    )
    db.commit()
    return len(rows)
