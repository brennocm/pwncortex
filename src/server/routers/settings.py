from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain import jobs, settings
from src.domain.ai.llm import LLMError, chat, list_ollama_models, load_config
from src.domain.common import env_flag
from src.domain.cvss_utils import InvalidVector, score
from src.domain.enrichment.sources import load_kev, run_epss_update, run_kev_update, run_nvd_enrichment
from src.domain.schemas import CvssIn, CvssOut, JobOut, LLMTestIn, SettingsOut, SettingsPatch
from src.server.deps import get_project, require_auth
from src.server.routers.jobs import job_out

router = APIRouter(tags=["settings"], dependencies=[Depends(require_auth)])


def _out(db: Session) -> dict:
    return {
        "llm_provider": settings.get(db, "llm_provider") or "ollama",
        "ollama_model": settings.get(db, "ollama_model") or "",
        "openrouter_model": settings.get(db, "openrouter_model") or "",
        "openrouter_api_key_set": settings.is_set(db, "openrouter_api_key"),
        "nvd_api_key_set": settings.is_set(db, "nvd_api_key"),
        "llm_timeout": int(settings.get(db, "llm_timeout") or 120),
        "offline": settings.offline(db),
        "offline_forced": env_flag("PWNCORTEX_OFFLINE"),
        "auto_enrich": settings.get(db, "auto_enrich") == "1",
        "epss_enabled": settings.get(db, "epss_enabled") == "1",
        "nvd_min_severity": settings.get(db, "nvd_min_severity") or "medium",
        "import_min_severity": settings.get(db, "import_min_severity") or "low",
        "kev_entries": db.query(models.KevEntry).count(),
        "kev_updated_at": settings.get(db, "kev_updated_at"),
    }


@router.get("/settings", response_model=SettingsOut)
def read_settings(db: Session = Depends(get_db)):
    return _out(db)


@router.patch("/settings", response_model=SettingsOut)
def update_settings(payload: SettingsPatch, db: Session = Depends(get_db)):
    data = payload.model_dump(exclude_unset=True)
    for key, value in data.items():
        if key in ("openrouter_api_key", "nvd_api_key"):
            if value is None:
                continue
            settings.set(db, key, value.strip() or None)  # empty string clears the key
        elif isinstance(value, bool):
            settings.set(db, key, "1" if value else "0")
        elif value is not None:
            settings.set(db, key, str(value))
    if data.get("llm_provider") == "openrouter" and not settings.is_set(db, "openrouter_api_key"):
        db.rollback()
        raise HTTPException(status_code=422, detail="Informe a chave do OpenRouter para usá-lo.")
    db.commit()
    return _out(db)


@router.get("/settings/ollama-models")
def ollama_models():
    return {"models": list_ollama_models()}


@router.post("/settings/llm-test")
def llm_test(payload: LLMTestIn, db: Session = Depends(get_db)):
    cfg = load_config(
        db,
        provider=payload.llm_provider,
        ollama_model=payload.ollama_model,
        openrouter_model=payload.openrouter_model,
        openrouter_api_key=payload.openrouter_api_key,
    )
    cfg.timeout = min(cfg.timeout, 60)
    try:
        answer = chat(cfg, [{"role": "system", "content": "Responda apenas: OK"}, {"role": "user", "content": "ping"}])
    except LLMError as exc:
        return {"ok": False, "message": str(exc)}
    model = cfg.ollama_model if cfg.provider == "ollama" else cfg.openrouter_model
    return {"ok": True, "message": f"{cfg.provider} / {model} respondeu: {answer.strip()[:80]}"}


@router.post("/cvss/score", response_model=CvssOut)
def cvss_score(payload: CvssIn):
    try:
        r = score(payload.vector)
    except InvalidVector as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"version": r.version, "vector": r.vector, "score": r.score, "severity": r.severity, "metrics": r.metrics}


# ── Enrichment ────────────────────────────────────────────────────────────────


@router.post("/projects/{project_id}/enrich/nvd", response_model=JobOut, status_code=202)
def enrich_nvd(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    if settings.offline(db):
        raise HTTPException(status_code=409, detail="Modo offline ativo: o enriquecimento pelo NVD está desabilitado.")
    return job_out(jobs.submit(db, "enrich_nvd", project.id, run_nvd_enrichment, project.id))


@router.post("/projects/{project_id}/enrich/epss", response_model=JobOut, status_code=202)
def enrich_epss(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    if settings.offline(db):
        raise HTTPException(status_code=409, detail="Modo offline ativo: EPSS indisponível.")
    return job_out(jobs.submit(db, "enrich_epss", project.id, run_epss_update, project.id))


@router.post("/enrichment/kev/update", response_model=JobOut, status_code=202)
def kev_update(db: Session = Depends(get_db)):
    if settings.offline(db):
        raise HTTPException(status_code=409, detail="Modo offline ativo: importe o catálogo KEV por arquivo.")
    return job_out(jobs.submit(db, "kev_update", None, run_kev_update))


@router.post("/enrichment/kev/upload")
async def kev_upload(file: UploadFile = File(...), db: Session = Depends(get_db)):
    import json

    raw = await file.read(50 * 1024 * 1024)
    try:
        n = load_kev(db, json.loads(raw))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"entries": n}
