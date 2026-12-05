import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain import jobs, settings, storage
from src.domain.common import jload
from src.domain.enrichment.sources import run_nvd_enrichment
from src.domain.findings import auto_link_note
from src.domain.importers.apply import BY_NAME, IMPORTERS, NOTE_EXTENSIONS, detect, run_import, undo_import
from src.domain.schemas import ImportOut, ImportStarted
from src.server.deps import get_or_404, get_project, require_auth

router = APIRouter(tags=["imports"], dependencies=[Depends(require_auth)])


def max_upload_bytes() -> int:
    return int(os.environ.get("PWNCORTEX_MAX_UPLOAD_MB", "200")) * 1024 * 1024


def import_out(i: models.Import) -> dict:
    imp = BY_NAME.get(i.importer)
    return {
        "id": i.id,
        "importer": i.importer,
        "importer_label": imp.label if imp else i.importer,
        "filename": i.filename,
        "sha256": i.sha256,
        "status": i.status,
        "counts": jload(i.counts, {}),
        "warnings": jload(i.warnings),
        "job_id": i.job_id,
        "created_at": i.created_at,
    }


def _import_job(ctx: jobs.JobContext, import_id: str, project_id: str) -> dict:
    result = run_import(ctx, import_id)
    if settings.get(ctx.db, "auto_enrich") == "1" and not settings.offline(ctx.db):
        ctx.progress(80, "Enriquecendo com o NVD")
        try:
            result["enrichment"] = run_nvd_enrichment(ctx, project_id)
        except jobs.JobError as exc:
            result["enrichment_error"] = str(exc)
    return result


@router.get("/importers")
def list_importers():
    return [{"name": i.name, "label": i.label, "extensions": list(i.extensions)} for i in IMPORTERS] + [
        {"name": "note", "label": "Anotação em texto (.txt, .md)", "extensions": list(NOTE_EXTENSIONS)}
    ]


@router.get("/projects/{project_id}/imports", response_model=list[ImportOut])
def list_imports(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    rows = db.query(models.Import).filter_by(project_id=project.id).order_by(models.Import.created_at.desc()).all()
    return [import_out(i) for i in rows]


@router.post("/projects/{project_id}/imports", response_model=ImportStarted, status_code=202)
async def upload(
    file: UploadFile = File(...),
    importer: str | None = Form(None),
    force: bool = Form(False),
    project: models.Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    limit = max_upload_bytes()
    data = await file.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(status_code=413, detail=f"Arquivo maior que {limit // (1024 * 1024)} MB.")
    if not data:
        raise HTTPException(status_code=422, detail="Arquivo vazio.")
    filename = os.path.basename(file.filename or "upload")[:255]
    lower = filename.lower()

    if importer == "note" or (importer is None and lower.endswith(NOTE_EXTENSIONS)):
        text = data.decode("utf-8", errors="replace")
        note = models.Note(project_id=project.id, title=f"Importado de {filename}", body=text, status="draft")
        db.add(note)
        db.flush()
        auto_link_note(db, note)
        db.commit()
        return ImportStarted(note_id=note.id, importer="note", message="Anotação criada.")

    imp_cls = BY_NAME.get(importer) if importer else detect(filename, data[:65536])
    if imp_cls is None:
        raise HTTPException(
            status_code=415,
            detail="Formato não reconhecido. Formatos aceitos: "
            + ", ".join(i.label for i in IMPORTERS)
            + ". Escolha o formato manualmente se o arquivo for de um deles.",
        )
    digest = storage.sha256(data)
    dup = (
        db.query(models.Import)
        .filter(
            models.Import.project_id == project.id,
            models.Import.sha256 == digest,
            models.Import.status.in_(["done", "running", "queued"]),
        )
        .first()
    )
    if dup and not force:
        raise HTTPException(
            status_code=409, detail=f"Este arquivo já foi importado em {dup.created_at:%d/%m/%Y %H:%M}."
        )
    ext = lower.rsplit(".", 1)[-1] if "." in lower else "bin"
    path, _ = storage.store(data, storage.project_dir(project.id, "imports"), ext)
    imp = models.Import(
        project_id=project.id,
        importer=imp_cls.name,
        filename=filename,
        sha256=digest,
        storage_path=path,
        status="queued",
    )
    db.add(imp)
    db.commit()
    job = jobs.submit(db, "import", project.id, _import_job, imp.id, project.id)
    imp = db.get(models.Import, imp.id)
    imp.job_id = job.id
    db.commit()
    return ImportStarted(
        import_id=imp.id, job_id=job.id, importer=imp_cls.name, message=f"{imp_cls.label} recebido. Processando."
    )


@router.post("/projects/{project_id}/imports/{import_id}/undo", response_model=ImportOut)
def undo(import_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    imp = get_or_404(db, models.Import, import_id, project.id, "Import")
    if imp.status not in ("done", "failed"):
        raise HTTPException(status_code=409, detail="Só é possível desfazer imports concluídos.")
    undo_import(db, imp)
    return import_out(imp)
