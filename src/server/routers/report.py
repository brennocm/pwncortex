from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse, Response
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain import jobs
from src.domain.reports.engine import ReportRenderError, preflight
from src.domain.reports.service import ensure_report, render_preview_pdf, run_generate_version
from src.domain.schemas import JobOut, RenderIn, ReportIn, ReportOut, ReportVersionOut
from src.server.deps import get_or_404, get_project, require_auth
from src.server.routers.jobs import job_out

router = APIRouter(prefix="/projects/{project_id}/report", tags=["report"], dependencies=[Depends(require_auth)])


def _out(db, project, report) -> dict:
    return {**ReportOut.model_validate(report).model_dump(exclude={"warnings"}), "warnings": preflight(db, project)}


@router.get("", response_model=ReportOut)
def read_report(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    report = ensure_report(db, project.id)
    db.commit()
    return _out(db, project, report)


@router.put("", response_model=ReportOut)
def update_report(payload: ReportIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    report = ensure_report(db, project.id)
    data = payload.model_dump(exclude_unset=True)
    if data.get("template_id") and db.get(models.ReportTemplate, data["template_id"]) is None:
        raise HTTPException(status_code=404, detail="Template não encontrado.")
    for k, v in data.items():
        if v is not None or k in ("executive_summary_md", "methodology_md", "conclusion_md", "template_id"):
            setattr(report, k, v)
    db.commit()
    db.refresh(report)
    return _out(db, project, report)


@router.get("/preview.pdf")
def preview(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    try:
        pdf, blocked, omitted = render_preview_pdf(db, project)
    except ReportRenderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    headers = {"Cache-Control": "no-store", "X-Blocked-Urls": str(len(blocked)), "X-Preview-Omitted": str(omitted)}
    return Response(pdf, media_type="application/pdf", headers=headers)


@router.post("/render", response_model=JobOut, status_code=202)
def render(payload: RenderIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    job = jobs.submit(db, "report_pdf", project.id, run_generate_version, project.id, payload.label)
    return job_out(job)


@router.get("/versions", response_model=list[ReportVersionOut])
def versions(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    return (
        db.query(models.ReportVersion)
        .filter_by(project_id=project.id)
        .order_by(models.ReportVersion.created_at.desc())
        .all()
    )


@router.get("/versions/{version_id}/pdf")
def download_version(version_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    v = get_or_404(db, models.ReportVersion, version_id, project.id, "Versão")
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in f"{project.client_name or project.name}_{v.label}")
    return FileResponse(v.pdf_path, media_type="application/pdf", filename=f"{safe}.pdf")


@router.delete("/versions/{version_id}", status_code=204)
def delete_version(version_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    from src.domain.storage import safe_remove

    v = get_or_404(db, models.ReportVersion, version_id, project.id, "Versão")
    path = v.pdf_path
    db.delete(v)
    db.commit()
    if not db.query(models.ReportVersion).filter_by(pdf_path=path).first():
        safe_remove(path)
