import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain.ai import tasks
from src.domain.ai.llm import LLMError, load_config
from src.domain.schemas import ChatIn, ChatMessageOut, DraftFindingIn, TranslateIn
from src.server.deps import get_or_404, get_project, require_auth

router = APIRouter(prefix="/projects/{project_id}", tags=["ai"], dependencies=[Depends(require_auth)])
HISTORY = 12


def _llm_error(exc: LLMError) -> HTTPException:
    return HTTPException(status_code=502, detail=str(exc))


@router.get("/chat", response_model=list[ChatMessageOut])
def chat_history(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    return db.query(models.ChatMessage).filter_by(project_id=project.id).order_by(models.ChatMessage.created_at).all()


@router.post("/chat", response_model=list[ChatMessageOut])
def chat(payload: ChatIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    """Synchronous on purpose (runs in the threadpool): never blocks the event loop.
    Both messages are stored only after the model answers."""
    prior = (
        db.query(models.ChatMessage)
        .filter_by(project_id=project.id)
        .order_by(models.ChatMessage.created_at.desc())
        .limit(HISTORY)
        .all()
    )
    history = [{"role": m.role, "content": m.content} for m in reversed(prior)]
    history.append({"role": "user", "content": payload.content})
    try:
        answer = tasks.chat_reply(load_config(db), db, project, history, payload.focus)
    except LLMError as exc:
        raise _llm_error(exc) from exc
    now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
    user = models.ChatMessage(project_id=project.id, role="user", content=payload.content, created_at=now)
    bot = models.ChatMessage(
        project_id=project.id,
        role="assistant",
        content=answer or "(sem resposta)",
        created_at=now + datetime.timedelta(microseconds=1),
    )
    db.add_all([user, bot])
    db.commit()
    return [user, bot]


@router.delete("/chat", status_code=204)
def clear_chat(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    db.query(models.ChatMessage).filter_by(project_id=project.id).delete()
    db.commit()


@router.post("/assets/{asset_id}/explain")
def explain(
    asset_id: int, refresh: bool = False, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    node = get_or_404(db, models.Node, asset_id, project.id, "Ativo")
    exp = db.query(models.NodeExplanation).filter_by(node_id=node.id).first()
    if exp and not exp.invalidated and not refresh:
        return {"explanation": exp.explanation, "generated_at": exp.generated_at, "cached": True}
    findings = (
        db.query(models.Finding)
        .join(models.FindingAsset)
        .filter(models.FindingAsset.node_id == node.id)
        .distinct()
        .all()
    )
    try:
        text = tasks.explain_node(load_config(db), node, findings)
    except LLMError as exc:
        raise _llm_error(exc) from exc
    now = datetime.datetime.now(datetime.UTC).replace(tzinfo=None)
    if exp:
        exp.explanation, exp.invalidated, exp.generated_at = text, False, now
    else:
        db.add(models.NodeExplanation(node_id=node.id, explanation=text, generated_at=now))
    db.commit()
    return {"explanation": text, "generated_at": now, "cached": False}


@router.get("/assets/{asset_id}/explanation")
def cached_explanation(asset_id: int, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    node = get_or_404(db, models.Node, asset_id, project.id, "Ativo")
    exp = db.query(models.NodeExplanation).filter_by(node_id=node.id).first()
    if not exp:
        return None
    return {"explanation": exp.explanation, "generated_at": exp.generated_at, "stale": exp.invalidated}


@router.post("/ai/draft-finding")
def draft_finding(
    payload: DraftFindingIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    try:
        out = tasks.draft_finding(load_config(db), payload.text, payload.language or project.report_language)
    except LLMError as exc:
        raise _llm_error(exc) from exc
    return out.model_dump()


@router.post("/findings/{finding_id}/ai/recommendation")
def suggest_recommendation(
    finding_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    f = get_or_404(db, models.Finding, finding_id, project.id, "Achado")
    try:
        return tasks.suggest_recommendation(load_config(db), f, project.report_language).model_dump()
    except LLMError as exc:
        raise _llm_error(exc) from exc


@router.post("/findings/{finding_id}/ai/translate")
def translate(
    finding_id: str, payload: TranslateIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    f = get_or_404(db, models.Finding, finding_id, project.id, "Achado")
    try:
        return tasks.translate_finding(load_config(db), f, payload.target).model_dump()
    except LLMError as exc:
        raise _llm_error(exc) from exc


@router.post("/report/ai/executive-summary")
def executive_summary(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    findings = (
        db.query(models.Finding)
        .filter(models.Finding.project_id == project.id, models.Finding.workflow_status.in_(["ready", "in_review"]))
        .all()
    )
    if not findings:
        raise HTTPException(status_code=422, detail="Marque ao menos um achado como 'pronto' ou 'em revisão'.")
    try:
        return tasks.executive_summary(load_config(db), project, findings).model_dump()
    except LLMError as exc:
        raise _llm_error(exc) from exc
