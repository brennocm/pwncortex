import os

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain import findings as svc
from src.domain import storage
from src.domain.common import jdump
from src.domain.cvss_utils import InvalidVector
from src.domain.schemas import (
    AssetRef,
    AttachmentOut,
    BulkFindingsIn,
    EvidenceIn,
    EvidenceOut,
    EvidencePatch,
    FindingIn,
    FindingOut,
    FindingPatch,
    FindingTemplateOut,
    FromTemplateIn,
    ReorderIn,
)
from src.server import serialize
from src.server.deps import get_or_404, get_project, require_auth
from src.server.routers.library import template_out

router = APIRouter(prefix="/projects/{project_id}", tags=["findings"], dependencies=[Depends(require_auth)])

MAX_ATTACHMENT = 15 * 1024 * 1024


def _get(db, project_id, finding_id) -> models.Finding:
    return get_or_404(db, models.Finding, finding_id, project_id, "Achado")


def _one(db, f: models.Finding) -> dict:
    db.refresh(f)
    return serialize.findings(db, [f], with_evidences=True)[0]


def _clean_list(values: list[str], upper=False) -> str:
    out = []
    for v in values:
        v = (v or "").strip()
        if v:
            out.append(v.upper() if upper else v)
    return jdump(list(dict.fromkeys(out)))


@router.get("/findings", response_model=list[FindingOut])
def list_findings(
    project: models.Project = Depends(get_project),
    db: Session = Depends(get_db),
    severity: str | None = None,
    workflow_status: str | None = None,
    remediation_status: str | None = None,
    node_id: int | None = None,
    q: str | None = Query(None, max_length=200),
):
    query = db.query(models.Finding).filter_by(project_id=project.id)
    if severity:
        query = query.filter(models.Finding.severity.in_(severity.split(",")))
    if workflow_status:
        query = query.filter(models.Finding.workflow_status.in_(workflow_status.split(",")))
    if remediation_status:
        query = query.filter(models.Finding.remediation_status.in_(remediation_status.split(",")))
    if node_id is not None:
        query = query.join(models.FindingAsset).filter(models.FindingAsset.node_id == node_id).distinct()
    if q:
        like = f"%{q}%"
        query = query.filter(
            models.Finding.title.like(like)
            | models.Finding.description_md.like(like)
            | models.Finding.cve_ids.like(like)
        )
    items = query.order_by(models.Finding.sort_order, models.Finding.created_at).all()
    return serialize.findings(db, items, brief=True)


@router.post("/findings", response_model=FindingOut, status_code=201)
def create_finding(payload: FindingIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    data = payload.model_dump(exclude={"assets", "cvss_vector", "severity", "severity_override_reason"})
    data["references"] = _clean_list(payload.references)
    data["cve_ids"] = _clean_list(payload.cve_ids, upper=True)
    f = models.Finding(
        project_id=project.id,
        severity=payload.severity or "medium",
        sort_order=svc.next_sort_order(db, project.id),
        **data,
    )
    try:
        svc.apply_cvss(f, payload.cvss_vector)
        if payload.severity:
            svc.set_severity(f, payload.severity, payload.severity_override_reason)
        db.add(f)
        db.flush()
        svc.add_assets(db, f, [a.model_dump() for a in payload.assets])
    except (InvalidVector, svc.FindingError) as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return _one(db, f)


@router.post("/findings/from-template", response_model=FindingOut, status_code=201)
def create_from_template(
    payload: FromTemplateIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    tpl = db.get(models.FindingTemplate, payload.template_id)
    if tpl is None:
        raise HTTPException(status_code=404, detail="Template não encontrado.")
    f = svc.from_template(db, project.id, tpl)
    try:
        svc.add_assets(db, f, [a.model_dump() for a in payload.assets])
    except svc.FindingError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return _one(db, f)


@router.post("/findings/bulk")
def bulk_findings(
    payload: BulkFindingsIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    items = (
        db.query(models.Finding)
        .filter(models.Finding.project_id == project.id, models.Finding.id.in_(payload.ids))
        .all()
    )
    for f in items:
        if payload.delete:
            db.delete(f)
            continue
        if payload.workflow_status:
            f.workflow_status = payload.workflow_status
        if payload.remediation_status:
            f.remediation_status = payload.remediation_status
    db.commit()
    return {"updated": len(items)}


@router.post("/findings/reorder")
def reorder(payload: ReorderIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    items = {f.id: f for f in db.query(models.Finding).filter_by(project_id=project.id).all()}
    for i, fid in enumerate(payload.ids):
        if fid in items:
            items[fid].sort_order = i
    db.commit()
    return {"ok": True}


@router.get("/findings/{finding_id}", response_model=FindingOut)
def read_finding(finding_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    return serialize.findings(db, [_get(db, project.id, finding_id)], with_evidences=True)[0]


@router.patch("/findings/{finding_id}", response_model=FindingOut)
def update_finding(
    finding_id: str,
    payload: FindingPatch,
    project: models.Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    f = _get(db, project.id, finding_id)
    data = payload.model_dump(exclude_unset=True)
    try:
        if "cvss_vector" in data:
            svc.apply_cvss(f, data.pop("cvss_vector") or None)
        if "severity" in data or "severity_override_reason" in data:
            reason = data.pop("severity_override_reason", f.severity_override_reason)
            sev = data.pop("severity", None)
            if sev is None and not reason:
                # override removed: severity follows the CVSS score again
                f.severity_override_reason = None
                if f.cvss_vector:
                    svc.apply_cvss(f, f.cvss_vector)
            else:
                svc.set_severity(f, sev or f.severity, reason)
    except (InvalidVector, svc.FindingError) as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if "references" in data:
        data["references"] = _clean_list(data["references"] or [])
    if "cve_ids" in data:
        data["cve_ids"] = _clean_list(data["cve_ids"] or [], upper=True)
    for k, v in data.items():
        setattr(f, k, v)
    db.commit()
    return _one(db, f)


@router.delete("/findings/{finding_id}", status_code=204)
def delete_finding(finding_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    db.delete(_get(db, project.id, finding_id))
    db.commit()


@router.post("/findings/{finding_id}/assets", response_model=FindingOut)
def add_finding_assets(
    finding_id: str, refs: list[AssetRef], project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    f = _get(db, project.id, finding_id)
    try:
        svc.add_assets(db, f, [r.model_dump() for r in refs])
    except svc.FindingError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return _one(db, f)


@router.delete("/findings/{finding_id}/assets/{link_id}", response_model=FindingOut)
def remove_finding_asset(
    finding_id: str, link_id: int, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    f = _get(db, project.id, finding_id)
    link = db.get(models.FindingAsset, link_id)
    if link is None or link.finding_id != f.id:
        raise HTTPException(status_code=404, detail="Vínculo não encontrado.")
    db.delete(link)
    db.commit()
    return _one(db, f)


@router.post("/findings/{finding_id}/save-as-template", response_model=FindingTemplateOut, status_code=201)
def save_as_template(finding_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    tpl = svc.save_as_template(db, _get(db, project.id, finding_id), project.report_language)
    db.commit()
    return template_out(tpl)


# ── Evidences ─────────────────────────────────────────────────────────────────


@router.post("/findings/{finding_id}/evidences", response_model=EvidenceOut, status_code=201)
def add_evidence(
    finding_id: str, payload: EvidenceIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    f = _get(db, project.id, finding_id)
    e = models.Evidence(project_id=project.id, finding_id=f.id, sort_order=len(f.evidences), **payload.model_dump())
    db.add(e)
    db.commit()
    db.refresh(e)
    return e


@router.patch("/evidences/{evidence_id}", response_model=EvidenceOut)
def update_evidence(
    evidence_id: str,
    payload: EvidencePatch,
    project: models.Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    e = get_or_404(db, models.Evidence, evidence_id, project.id, "Evidência")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(e, k, v)
    db.commit()
    db.refresh(e)
    return e


@router.delete("/evidences/{evidence_id}", status_code=204)
def delete_evidence(evidence_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    db.delete(get_or_404(db, models.Evidence, evidence_id, project.id, "Evidência"))
    db.commit()


# ── Attachments ───────────────────────────────────────────────────────────────


@router.post("/attachments", response_model=AttachmentOut, status_code=201)
async def upload_attachment(
    file: UploadFile = File(...), project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    data = await file.read(MAX_ATTACHMENT + 1)
    if len(data) > MAX_ATTACHMENT:
        raise HTTPException(status_code=413, detail="Arquivo maior que 15 MB.")
    mime = storage.sniff_mime(data)
    if mime not in storage.ATTACHMENT_MIMES:
        raise HTTPException(status_code=415, detail="Tipo não suportado. Envie PNG, JPEG, WebP, GIF ou texto.")
    path, digest = storage.store(data, storage.project_dir(project.id, "attachments"), storage.EXT_BY_MIME[mime])
    name = os.path.basename(file.filename or "arquivo")[:200]
    att = models.Attachment(
        project_id=project.id, sha256=digest, mime=mime, size=len(data), original_name=name, storage_path=path
    )
    db.add(att)
    db.commit()
    db.refresh(att)
    alt = os.path.splitext(name)[0].replace("]", "")
    md = f"![{alt}](attachment:{att.id})" if mime.startswith("image/") else f"[{name}](attachment:{att.id})"
    return {**AttachmentOut.model_validate({**att.__dict__, "markdown": md}).model_dump()}


@router.get("/attachments/{attachment_id}")
def get_attachment(attachment_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    att = get_or_404(db, models.Attachment, attachment_id, project.id, "Anexo")
    return FileResponse(
        att.storage_path,
        media_type=att.mime,
        headers={
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, max-age=86400",
        },
        content_disposition_type="inline" if att.mime.startswith("image/") else "attachment",
        filename=att.original_name,
    )
