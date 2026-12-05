import json
import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain import storage
from src.domain.common import jdump, jload
from src.domain.cvss_utils import InvalidVector, score
from src.domain.reports.engine import ReportRenderError
from src.domain.reports.service import render_preview_pdf
from src.domain.schemas import (
    FindingTemplateIn,
    FindingTemplateOut,
    FindingTemplatePatch,
    ReportTemplateIn,
    ReportTemplateOut,
    ReportTemplatePatch,
    TemplatePreviewIn,
)
from src.server.deps import get_or_404, require_auth

router = APIRouter(prefix="/library", tags=["library"], dependencies=[Depends(require_auth)])


def template_out(t: models.FindingTemplate) -> dict:
    s = None
    if t.cvss_vector:
        try:
            s = score(t.cvss_vector).score
        except InvalidVector:
            s = None
    return {
        "id": t.id,
        "title": t.title,
        "severity": t.severity,
        "cvss_vector": t.cvss_vector,
        "cvss_score": s,
        "cwe": t.cwe,
        "summary_md": t.summary_md,
        "description_md": t.description_md,
        "impact_md": t.impact_md,
        "recommendation_md": t.recommendation_md,
        "references": jload(t.references),
        "tags": jload(t.tags),
        "language": t.language,
        "created_at": t.created_at,
        "updated_at": t.updated_at,
    }


def _apply_template_data(t: models.FindingTemplate, data: dict) -> None:
    if "cvss_vector" in data:
        v = data.pop("cvss_vector") or None
        if v:
            try:
                r = score(v)
            except InvalidVector as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            t.cvss_vector = r.vector
            if "severity" not in data:
                t.severity = r.severity
        else:
            t.cvss_vector = None
    for k in ("references", "tags"):
        if k in data:
            data[k] = jdump([x for x in (data[k] or []) if x])
    for k, v in data.items():
        setattr(t, k, v)


@router.get("/finding-templates", response_model=list[FindingTemplateOut])
def list_finding_templates(q: str | None = None, db: Session = Depends(get_db)):
    query = db.query(models.FindingTemplate)
    if q:
        like = f"%{q}%"
        query = query.filter(
            models.FindingTemplate.title.like(like)
            | models.FindingTemplate.tags.like(like)
            | models.FindingTemplate.cwe.like(like)
        )
    return [template_out(t) for t in query.order_by(models.FindingTemplate.title).all()]


@router.post("/finding-templates", response_model=FindingTemplateOut, status_code=201)
def create_finding_template(payload: FindingTemplateIn, db: Session = Depends(get_db)):
    t = models.FindingTemplate(title=payload.title)
    _apply_template_data(t, payload.model_dump())
    db.add(t)
    db.commit()
    return template_out(t)


@router.get("/finding-templates/export")
def export_finding_templates(db: Session = Depends(get_db)):
    data = [
        {k: v for k, v in template_out(t).items() if k not in ("id", "created_at", "updated_at", "cvss_score")}
        for t in db.query(models.FindingTemplate).order_by(models.FindingTemplate.title).all()
    ]
    body = json.dumps(
        {"format": "pwncortex-finding-templates", "version": 1, "templates": data}, ensure_ascii=False, indent=2
    )
    return Response(
        body,
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="pwncortex-templates.json"'},
    )


@router.post("/finding-templates/import")
async def import_finding_templates(file: UploadFile = File(...), db: Session = Depends(get_db)):
    raw = await file.read(5 * 1024 * 1024 + 1)
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="JSON inválido.") from exc
    items = data.get("templates") if isinstance(data, dict) else data
    if not isinstance(items, list):
        raise HTTPException(status_code=422, detail='Formato esperado: {"templates": [...]}')
    created, errors = 0, []
    for i, item in enumerate(items):
        try:
            payload = FindingTemplateIn.model_validate(item)
            t = models.FindingTemplate(title=payload.title)
            _apply_template_data(t, payload.model_dump())
            db.add(t)
            created += 1
        except (ValueError, HTTPException) as exc:
            errors.append(f"item {i + 1}: {getattr(exc, 'detail', exc)}"[:200])
    db.commit()
    return {"created": created, "errors": errors[:20]}


@router.get("/finding-templates/{template_id}", response_model=FindingTemplateOut)
def read_finding_template(template_id: str, db: Session = Depends(get_db)):
    return template_out(get_or_404(db, models.FindingTemplate, template_id, what="Template"))


@router.patch("/finding-templates/{template_id}", response_model=FindingTemplateOut)
def update_finding_template(template_id: str, payload: FindingTemplatePatch, db: Session = Depends(get_db)):
    t = get_or_404(db, models.FindingTemplate, template_id, what="Template")
    _apply_template_data(t, payload.model_dump(exclude_unset=True))
    db.commit()
    return template_out(t)


@router.delete("/finding-templates/{template_id}", status_code=204)
def delete_finding_template(template_id: str, db: Session = Depends(get_db)):
    db.delete(get_or_404(db, models.FindingTemplate, template_id, what="Template"))
    db.commit()


# ── Report templates ──────────────────────────────────────────────────────────


def report_template_out(db: Session, t: models.ReportTemplate) -> dict:
    assets = db.query(models.Attachment).filter_by(template_id=t.id).all()
    return {
        **ReportTemplateOut.model_validate(t).model_dump(exclude={"assets"}),
        "assets": [{"id": a.id, "name": a.name, "mime": a.mime, "size": a.size} for a in assets],
    }


@router.get("/report-templates", response_model=list[ReportTemplateOut])
def list_report_templates(db: Session = Depends(get_db)):
    items = (
        db.query(models.ReportTemplate)
        .order_by(models.ReportTemplate.is_builtin.desc(), models.ReportTemplate.name)
        .all()
    )
    return [report_template_out(db, t) for t in items]


@router.post("/report-templates", response_model=ReportTemplateOut, status_code=201)
def create_report_template(payload: ReportTemplateIn, db: Session = Depends(get_db)):
    t = models.ReportTemplate(**payload.model_dump())
    db.add(t)
    db.commit()
    return report_template_out(db, t)


@router.post("/report-templates/{template_id}/duplicate", response_model=ReportTemplateOut, status_code=201)
def duplicate_report_template(template_id: str, db: Session = Depends(get_db)):
    src = get_or_404(db, models.ReportTemplate, template_id, what="Template")
    t = models.ReportTemplate(name=f"{src.name} (cópia)", html=src.html, css=src.css)
    db.add(t)
    db.flush()
    for a in db.query(models.Attachment).filter_by(template_id=src.id).all():
        db.add(
            models.Attachment(
                template_id=t.id,
                name=a.name,
                sha256=a.sha256,
                mime=a.mime,
                size=a.size,
                original_name=a.original_name,
                storage_path=a.storage_path,
            )
        )
    db.commit()
    return report_template_out(db, t)


@router.patch("/report-templates/{template_id}", response_model=ReportTemplateOut)
def update_report_template(template_id: str, payload: ReportTemplatePatch, db: Session = Depends(get_db)):
    t = get_or_404(db, models.ReportTemplate, template_id, what="Template")
    if t.is_builtin:
        raise HTTPException(status_code=403, detail="O template embutido é somente leitura. Duplique-o para editar.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(t, k, v)
    db.commit()
    return report_template_out(db, t)


@router.delete("/report-templates/{template_id}", status_code=204)
def delete_report_template(template_id: str, db: Session = Depends(get_db)):
    t = get_or_404(db, models.ReportTemplate, template_id, what="Template")
    if t.is_builtin:
        raise HTTPException(status_code=403, detail="O template embutido não pode ser apagado.")
    db.delete(t)
    db.commit()


@router.post("/report-templates/{template_id}/assets", response_model=ReportTemplateOut, status_code=201)
async def upload_template_asset(
    template_id: str, name: str = Form(..., max_length=100), file: UploadFile = File(...), db: Session = Depends(get_db)
):
    t = get_or_404(db, models.ReportTemplate, template_id, what="Template")
    if t.is_builtin:
        raise HTTPException(status_code=403, detail="Duplique o template embutido para adicionar arquivos.")
    if not name.replace("-", "").replace("_", "").replace(".", "").isalnum():
        raise HTTPException(status_code=422, detail="Nome do arquivo: use letras, números, ponto, - e _.")
    data = await file.read(5 * 1024 * 1024 + 1)
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="Arquivo maior que 5 MB.")
    mime = storage.sniff_mime(data)
    if mime not in storage.IMAGE_MIMES:
        raise HTTPException(status_code=415, detail="Envie uma imagem PNG, JPEG, WebP ou GIF.")
    os.makedirs(os.path.join(storage.uploads_dir(), "templates"), exist_ok=True)
    path, digest = storage.store(data, os.path.join(storage.uploads_dir(), "templates"), storage.EXT_BY_MIME[mime])
    db.query(models.Attachment).filter_by(template_id=t.id, name=name).delete()
    db.add(
        models.Attachment(
            template_id=t.id,
            name=name,
            sha256=digest,
            mime=mime,
            size=len(data),
            original_name=os.path.basename(file.filename or name)[:200],
            storage_path=path,
        )
    )
    db.commit()
    return report_template_out(db, t)


@router.post("/report-templates/{template_id}/preview")
def preview_report_template(template_id: str, payload: TemplatePreviewIn, db: Session = Depends(get_db)):
    t = get_or_404(db, models.ReportTemplate, template_id, what="Template")
    project = get_or_404(db, models.Project, payload.project_id, what="Projeto")
    try:
        pdf, blocked, omitted = render_preview_pdf(
            db, project, template=t, html_override=payload.html, css_override=payload.css
        )
    except ReportRenderError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    headers = {"X-Blocked-Urls": str(len(blocked)), "X-Preview-Omitted": str(omitted), "Cache-Control": "no-store"}
    return Response(pdf, media_type="application/pdf", headers=headers)
