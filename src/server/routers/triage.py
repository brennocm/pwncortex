from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain import findings as svc
from src.domain.ai import tasks
from src.domain.ai.llm import LLMError, load_config
from src.domain.schemas import (
    CandidateAction,
    CandidateBulk,
    CandidateOut,
    MergeCandidatesIn,
    TemplateSuggestion,
)
from src.server import serialize
from src.server.deps import get_or_404, get_project, require_auth

router = APIRouter(prefix="/projects/{project_id}/candidates", tags=["triage"], dependencies=[Depends(require_auth)])


def _get(db, project_id, cid) -> models.FindingCandidate:
    return get_or_404(db, models.FindingCandidate, cid, project_id, "Candidato")


@router.get("", response_model=list[CandidateOut])
def list_candidates(
    project: models.Project = Depends(get_project),
    db: Session = Depends(get_db),
    status: str = "pending",
    source: str | None = None,
    severity: str | None = None,
    q: str | None = Query(None, max_length=200),
):
    query = db.query(models.FindingCandidate).filter_by(project_id=project.id)
    if status != "all":
        query = query.filter(models.FindingCandidate.status.in_(status.split(",")))
    if source:
        query = query.filter(models.FindingCandidate.source.in_(source.split(",")))
    if severity:
        query = query.filter(models.FindingCandidate.severity.in_(severity.split(",")))
    if q:
        like = f"%{q}%"
        query = query.filter(models.FindingCandidate.title.like(like) | models.FindingCandidate.cve_ids.like(like))
    items = query.all()
    rank = {"critical": 0, "high": 1, "medium": 2, "low": 3, "info": 4}
    items.sort(key=lambda c: (rank.get(c.severity, 5), -(c.cvss_score or 0), c.title))
    return serialize.candidates(db, items)


@router.get("/{candidate_id}", response_model=CandidateOut)
def read_candidate(candidate_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    c = _get(db, project.id, candidate_id)
    return serialize.candidates(db, [c], with_assets=True)[0]


@router.get("/{candidate_id}/template-suggestions", response_model=list[TemplateSuggestion])
def template_suggestions(
    candidate_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    c = _get(db, project.id, candidate_id)
    return [{"template_id": t.id, "title": t.title, "score": s} for t, s in svc.suggest_templates(db, c)]


def _act(db: Session, c: models.FindingCandidate, action: str, template_id=None, finding_id=None):
    if action == "accept":
        tpl = db.get(models.FindingTemplate, template_id) if template_id else None
        if template_id and tpl is None:
            raise svc.FindingError("Template não encontrado.")
        return svc.accept_candidate(db, c, tpl)
    if action == "merge":
        f = db.get(models.Finding, finding_id) if finding_id else None
        if f is None:
            raise svc.FindingError("Escolha o achado de destino.")
        svc.merge_candidate_into_finding(db, c, f)
        return f
    if action == "discard":
        c.status = "discarded"
    elif action == "defer":
        c.status = "deferred"
    elif action == "reopen":
        if c.status in ("accepted", "merged") and c.finding_id:
            raise svc.FindingError("Candidato já virou achado; edite o achado.")
        c.status = "pending"
    return None


@router.post("/{candidate_id}/action")
def candidate_action(
    candidate_id: str,
    payload: CandidateAction,
    project: models.Project = Depends(get_project),
    db: Session = Depends(get_db),
):
    c = _get(db, project.id, candidate_id)
    try:
        f = _act(db, c, payload.action, payload.template_id, payload.finding_id)
    except svc.FindingError as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    return {"status": c.status, "finding_id": f.id if f else c.finding_id}


@router.post("/bulk")
def bulk(payload: CandidateBulk, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    items = (
        db.query(models.FindingCandidate)
        .filter(models.FindingCandidate.project_id == project.id, models.FindingCandidate.id.in_(payload.ids))
        .all()
    )
    done, errors = 0, []
    for c in items:
        try:
            _act(db, c, payload.action)
            done += 1
        except svc.FindingError as exc:
            errors.append(f"{c.title}: {exc}")
    db.commit()
    return {"done": done, "errors": errors[:20]}


@router.post("/merge")
def merge(payload: MergeCandidatesIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    keep = _get(db, project.id, payload.keep_id)
    others = (
        db.query(models.FindingCandidate)
        .filter(models.FindingCandidate.project_id == project.id, models.FindingCandidate.id.in_(payload.merge_ids))
        .all()
    )
    moved = svc.merge_candidates(db, keep, others)
    db.commit()
    return {"merged": len(others), "hits_moved": moved}


@router.post("/ai-dedupe")
def ai_dedupe(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    items = db.query(models.FindingCandidate).filter_by(project_id=project.id, status="pending").all()
    if len(items) < 2:
        return {"groups": []}
    try:
        out = tasks.dedupe_candidates(load_config(db), items)
    except LLMError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    titles = {c.id: c.title for c in items}
    return {
        "groups": [
            {**g.model_dump(), "keep_title": titles[g.keep_id], "merge_titles": [titles[m] for m in g.merge_ids]}
            for g in out.groups
        ]
    }
