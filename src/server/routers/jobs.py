from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain.common import jload
from src.domain.jobs import live_progress
from src.domain.schemas import JobOut
from src.server.deps import get_or_404, require_auth

router = APIRouter(tags=["jobs"], dependencies=[Depends(require_auth)])


def job_out(job: models.Job) -> dict:
    progress, message = job.progress, job.message
    live = live_progress(job.id) if job.status == "running" else None
    if live:
        progress, message = live[0], live[1] or message
    return {
        "id": job.id,
        "project_id": job.project_id,
        "kind": job.kind,
        "status": job.status,
        "progress": progress,
        "message": message,
        "result": jload(job.result_json, None) if job.result_json else None,
        "error": job.error,
        "created_at": job.created_at,
        "finished_at": job.finished_at,
    }


@router.get("/jobs/{job_id}", response_model=JobOut)
def read_job(job_id: str, db: Session = Depends(get_db)):
    return job_out(get_or_404(db, models.Job, job_id, what="Job"))


@router.get("/projects/{project_id}/jobs", response_model=list[JobOut])
def project_jobs(project_id: str, active: bool = False, db: Session = Depends(get_db)):
    q = db.query(models.Job).filter_by(project_id=project_id)
    if active:
        q = q.filter(models.Job.status.in_(["queued", "running"]))
    return [job_out(j) for j in q.order_by(models.Job.created_at.desc()).limit(30).all()]
