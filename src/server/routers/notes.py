from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain.common import jdump
from src.domain.findings import auto_link_note, promote_note
from src.domain.schemas import ChecklistItemOut, ChecklistPatch, FindingOut, NoteIn, NoteOut, NotePatch
from src.server import serialize
from src.server.deps import get_or_404, get_project, require_auth

router = APIRouter(prefix="/projects/{project_id}", tags=["notes"], dependencies=[Depends(require_auth)])


def _check_node(db, project_id, node_id):
    if node_id is not None:
        n = db.get(models.Node, node_id)
        if n is None or n.project_id != project_id:
            raise HTTPException(status_code=422, detail="O ativo vinculado não pertence a este projeto.")


@router.get("/notes", response_model=list[NoteOut])
def list_notes(
    project: models.Project = Depends(get_project),
    db: Session = Depends(get_db),
    status: str | None = None,
    node_id: int | None = None,
    q: str | None = Query(None, max_length=200),
):
    query = db.query(models.Note).filter_by(project_id=project.id)
    if status:
        query = query.filter(models.Note.status == status)
    if node_id is not None:
        query = query.filter(models.Note.linked_node_id == node_id)
    if q:
        like = "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.filter(models.Note.title.like(like, escape="\\") | models.Note.body.like(like, escape="\\"))
    return [serialize.note(n) for n in query.order_by(models.Note.updated_at.desc()).all()]


@router.post("/notes", response_model=NoteOut, status_code=201)
def create_note(payload: NoteIn, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    _check_node(db, project.id, payload.linked_node_id)
    n = models.Note(project_id=project.id, **{**payload.model_dump(), "tags": jdump(payload.tags)})
    db.add(n)
    db.flush()
    if n.linked_node_id is None:
        auto_link_note(db, n)
    db.commit()
    return serialize.note(n)


@router.patch("/notes/{note_id}", response_model=NoteOut)
def update_note(
    note_id: str, payload: NotePatch, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    n = get_or_404(db, models.Note, note_id, project.id, "Nota")
    data = payload.model_dump(exclude_unset=True)
    if "linked_node_id" in data:
        _check_node(db, project.id, data["linked_node_id"])
    if "tags" in data:
        data["tags"] = jdump(data["tags"] or [])
    for k, v in data.items():
        setattr(n, k, v)
    if "body" in data and "linked_node_id" not in data:
        auto_link_note(db, n)
    db.commit()
    return serialize.note(n)


@router.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    db.delete(get_or_404(db, models.Note, note_id, project.id, "Nota"))
    db.commit()


@router.post("/notes/{note_id}/promote", response_model=FindingOut, status_code=201)
def promote(note_id: str, project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    n = get_or_404(db, models.Note, note_id, project.id, "Nota")
    if n.finding_id and db.get(models.Finding, n.finding_id):
        raise HTTPException(status_code=409, detail="Esta nota já foi promovida a achado.")
    f = promote_note(db, n)
    db.commit()
    db.refresh(f)
    return serialize.findings(db, [f])[0]


# ── Checklist ─────────────────────────────────────────────────────────────────


@router.get("/checklist", response_model=list[ChecklistItemOut])
def checklist(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    return db.query(models.ChecklistItem).filter_by(project_id=project.id).order_by(models.ChecklistItem.wstg_id).all()


@router.patch("/checklist/{item_id}", response_model=ChecklistItemOut)
def update_item(
    item_id: str, payload: ChecklistPatch, project: models.Project = Depends(get_project), db: Session = Depends(get_db)
):
    item = get_or_404(db, models.ChecklistItem, item_id, project.id, "Item")
    data = payload.model_dump(exclude_unset=True)
    if data.get("finding_id"):
        get_or_404(db, models.Finding, data["finding_id"], project.id, "Achado")
    for k, v in data.items():
        setattr(item, k, v)
    db.commit()
    db.refresh(item)
    return item


@router.post("/checklist/reset")
def reset_checklist(project: models.Project = Depends(get_project), db: Session = Depends(get_db)):
    db.query(models.ChecklistItem).filter_by(project_id=project.id).update(
        {"status": "pending", "notes": "", "finding_id": None}
    )
    db.commit()
    return {"ok": True}
