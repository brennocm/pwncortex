from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain import storage
from src.domain.checklist_data import INITIAL_CHECKLIST
from src.domain.common import SEVERITIES
from src.domain.reports.service import ensure_report, forget_preview
from src.domain.schemas import ProjectIn, ProjectOut, ProjectPatch, ProjectStats
from src.server.deps import get_project, require_auth

router = APIRouter(prefix="/projects", tags=["projects"], dependencies=[Depends(require_auth)])


def project_stats(db: Session, project_id: str) -> ProjectStats:
    s = ProjectStats()
    s.assets = db.query(models.Node).filter_by(project_id=project_id).count()
    s.open_ports = (
        db.query(models.Port)
        .join(models.Node)
        .filter(models.Node.project_id == project_id, models.Port.state == "open")
        .count()
    )
    rows = (
        db.query(models.Finding.severity, func.count())
        .filter(models.Finding.project_id == project_id, models.Finding.remediation_status == "open")
        .group_by(models.Finding.severity)
        .all()
    )
    s.findings = {sev: 0 for sev in SEVERITIES} | dict(rows)
    s.findings_total = db.query(models.Finding).filter_by(project_id=project_id).count()
    s.candidates_pending = db.query(models.FindingCandidate).filter_by(project_id=project_id, status="pending").count()
    rows = (
        db.query(models.ChecklistItem.status, func.count())
        .filter_by(project_id=project_id)
        .group_by(models.ChecklistItem.status)
        .all()
    )
    by = dict(rows)
    s.checklist_done = by.get("done", 0)
    s.checklist_total = sum(by.values()) - by.get("n/a", 0)
    s.progress = round(100 * s.checklist_done / s.checklist_total) if s.checklist_total else 0
    return s


def _out(db: Session, p: models.Project) -> dict:
    d = ProjectOut.model_validate(p).model_dump()
    d["stats"] = project_stats(db, p.id)
    return d


@router.get("", response_model=list[ProjectOut])
def list_projects(status: str | None = Query(None, pattern="^(active|archived)$"), db: Session = Depends(get_db)):
    q = db.query(models.Project)
    if status:
        q = q.filter(models.Project.status == status)
    return [_out(db, p) for p in q.order_by(models.Project.updated_at.desc()).all()]


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(payload: ProjectIn, db: Session = Depends(get_db)):
    if payload.start_date and payload.end_date and payload.end_date < payload.start_date:
        raise HTTPException(status_code=422, detail="A data final é anterior à inicial.")
    p = models.Project(**payload.model_dump())
    db.add(p)
    db.flush()
    for item in INITIAL_CHECKLIST:
        db.add(
            models.ChecklistItem(
                project_id=p.id,
                wstg_id=item["wstg_id"],
                title=item["title"],
                category=item["category"],
                status="pending",
                notes="",
            )
        )
    ensure_report(db, p.id)
    db.commit()
    db.refresh(p)
    return _out(db, p)


@router.get("/{project_id}", response_model=ProjectOut)
def read_project(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    return _out(db, project)


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    payload: ProjectPatch, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    data = payload.model_dump(exclude_unset=True)
    if "name" in data and not data["name"]:
        raise HTTPException(status_code=422, detail="O nome é obrigatório.")
    for k, v in data.items():
        setattr(project, k, v)
    if project.start_date and project.end_date and project.end_date < project.start_date:
        raise HTTPException(status_code=422, detail="A data final é anterior à inicial.")
    db.commit()
    db.refresh(project)
    return _out(db, project)


@router.delete("/{project_id}", status_code=204)
def delete_project(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    pid = project.id
    db.delete(project)
    db.commit()
    storage.remove_project_files(pid)
    forget_preview(pid)
