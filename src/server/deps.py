from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from src.data import models
from src.data.database import get_db
from src.domain import auth

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_HEADER = "x-pwncortex"


def require_auth(request: Request, db: Session = Depends(get_db)) -> str:
    token = request.cookies.get(auth.SESSION_COOKIE)
    if not auth.validate_session(db, token):
        raise HTTPException(status_code=401, detail="Sessão expirada ou inexistente. Faça login.")
    if request.method not in SAFE_METHODS and request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status_code=403, detail="Cabeçalho X-PwnCortex ausente.")
    return token


def get_project(project_id: str, db: Session = Depends(get_db)) -> models.Project:
    project = db.get(models.Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Projeto não encontrado.")
    return project


def get_or_404(db: Session, model, ident, project_id: str | None = None, what: str = "Registro"):
    obj = db.get(model, ident)
    if obj is None or (project_id is not None and getattr(obj, "project_id", project_id) != project_id):
        raise HTTPException(status_code=404, detail=f"{what} não encontrado.")
    return obj
