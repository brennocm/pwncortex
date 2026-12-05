import os

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from src.data.database import get_db
from src.domain import auth
from src.domain.schemas import AuthStatus, LoginIn, PasswordChangeIn, SetupIn
from src.server.deps import CSRF_HEADER, require_auth

router = APIRouter(prefix="/auth", tags=["auth"])


def _secure(request: Request) -> bool:
    if os.environ.get("PWNCORTEX_SECURE_COOKIES") == "1":
        return True
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


def _set_cookie(response: Response, request: Request, token: str) -> None:
    response.set_cookie(
        auth.SESSION_COOKIE,
        token,
        httponly=True,
        samesite="strict",
        secure=_secure(request),
        max_age=int(auth.ABSOLUTE_TIMEOUT.total_seconds()),
        path="/",
    )


def _csrf(request: Request) -> None:
    if request.headers.get(CSRF_HEADER) != "1":
        raise HTTPException(status_code=403, detail="Cabeçalho X-PwnCortex ausente.")


@router.get("/status", response_model=AuthStatus)
def status(request: Request, db: Session = Depends(get_db)):
    return AuthStatus(
        configured=auth.is_configured(db),
        authenticated=auth.validate_session(db, request.cookies.get(auth.SESSION_COOKIE)),
    )


@router.post("/setup", response_model=AuthStatus)
def setup(payload: SetupIn, request: Request, response: Response, db: Session = Depends(get_db)):
    _csrf(request)
    if auth.is_configured(db):
        raise HTTPException(status_code=409, detail="A senha já foi definida.")
    if not auth.consume_setup_token(payload.token.strip()):
        raise HTTPException(status_code=403, detail="Token de configuração inválido. Veja `docker compose logs api`.")
    try:
        auth.set_password(db, payload.password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    _set_cookie(response, request, auth.create_session(db))
    return AuthStatus(configured=True, authenticated=True)


@router.post("/login", response_model=AuthStatus)
def login(payload: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    _csrf(request)
    key = request.headers.get("x-real-ip") or (request.client.host if request.client else "?")
    wait = auth.throttle.retry_after(key)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Muitas tentativas. Aguarde {int(wait) + 1} s.",
            headers={"Retry-After": str(int(wait) + 1)},
        )
    if not auth.verify_password(db, payload.password):
        auth.throttle.failed(key)
        raise HTTPException(status_code=401, detail="Senha incorreta.")
    auth.throttle.reset(key)
    _set_cookie(response, request, auth.create_session(db))
    return AuthStatus(configured=True, authenticated=True)


@router.post("/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    _csrf(request)
    auth.revoke_session(db, request.cookies.get(auth.SESSION_COOKIE))
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return {"ok": True}


@router.post("/password")
def change_password(payload: PasswordChangeIn, token: str = Depends(require_auth), db: Session = Depends(get_db)):
    if not auth.verify_password(db, payload.current_password):
        raise HTTPException(status_code=401, detail="Senha atual incorreta.")
    try:
        auth.set_password(db, payload.new_password)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.commit()
    auth.revoke_other_sessions(db, token)
    return {"ok": True}
