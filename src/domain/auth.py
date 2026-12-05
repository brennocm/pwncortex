"""Single-operator authentication: password (argon2id) + server-side sessions."""

import datetime
import hashlib
import logging
import os
import secrets
import threading
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy.orm import Session

from src.data.models import AdminSession, AppSettings

_log = logging.getLogger("pwncortex.auth")
_hasher = PasswordHasher()

SESSION_COOKIE = "pwncortex_session"
IDLE_TIMEOUT = datetime.timedelta(hours=12)
ABSOLUTE_TIMEOUT = datetime.timedelta(days=7)
MIN_PASSWORD_LEN = 10

_setup_token: str | None = None
_setup_lock = threading.Lock()


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC).replace(tzinfo=None)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def is_configured(db: Session) -> bool:
    row = db.get(AppSettings, "admin_password_hash")
    return bool(row and row.value)


def set_password(db: Session, password: str) -> None:
    if len(password) < MIN_PASSWORD_LEN:
        raise ValueError(f"A senha precisa ter pelo menos {MIN_PASSWORD_LEN} caracteres.")
    hashed = _hasher.hash(password)
    row = db.get(AppSettings, "admin_password_hash")
    if row:
        row.value = hashed
    else:
        db.add(AppSettings(key="admin_password_hash", value=hashed))


def verify_password(db: Session, password: str) -> bool:
    row = db.get(AppSettings, "admin_password_hash")
    if not row or not row.value:
        return False
    try:
        return _hasher.verify(row.value, password)
    except (VerificationError, InvalidHashError):
        return False


# ── First-run setup token ─────────────────────────────────────────────────────


def ensure_setup(db: Session) -> None:
    """Called at startup. Applies PWNCORTEX_ADMIN_PASSWORD or prints a setup token."""
    global _setup_token
    if is_configured(db):
        return
    env_password = os.environ.get("PWNCORTEX_ADMIN_PASSWORD")
    if env_password:
        set_password(db, env_password)
        db.commit()
        _log.warning("Admin password set from PWNCORTEX_ADMIN_PASSWORD.")
        return
    with _setup_lock:
        _setup_token = secrets.token_urlsafe(24)
    banner = "=" * 64
    # Printed (not only logged) so it shows in `docker compose logs api`.
    print(
        f"\n{banner}\nPwnCortex first-run setup token: {_setup_token}\n"
        f"Open the web UI and paste it on the setup screen.\n{banner}\n",
        flush=True,
    )


def consume_setup_token(token: str) -> bool:
    global _setup_token
    with _setup_lock:
        if _setup_token and secrets.compare_digest(_setup_token, token or ""):
            _setup_token = None
            return True
        return False


def current_setup_token() -> str | None:  # for tests
    return _setup_token


# ── Sessions ──────────────────────────────────────────────────────────────────


def create_session(db: Session) -> str:
    now = _now()
    db.query(AdminSession).filter(
        (AdminSession.last_seen_at < now - IDLE_TIMEOUT) | (AdminSession.created_at < now - ABSOLUTE_TIMEOUT)
    ).delete(synchronize_session=False)
    token = secrets.token_urlsafe(32)
    db.add(AdminSession(token_hash=_hash_token(token)))
    db.commit()
    return token


def validate_session(db: Session, token: str | None) -> bool:
    if not token:
        return False
    row = db.get(AdminSession, _hash_token(token))
    if not row:
        return False
    now = _now()
    if now - row.last_seen_at > IDLE_TIMEOUT or now - row.created_at > ABSOLUTE_TIMEOUT:
        db.delete(row)
        db.commit()
        return False
    if now - row.last_seen_at > datetime.timedelta(minutes=1):
        row.last_seen_at = now
        db.commit()
    return True


def revoke_session(db: Session, token: str | None) -> None:
    if token:
        db.query(AdminSession).filter(AdminSession.token_hash == _hash_token(token)).delete()
        db.commit()


def revoke_other_sessions(db: Session, keep_token: str | None) -> None:
    q = db.query(AdminSession)
    if keep_token:
        q = q.filter(AdminSession.token_hash != _hash_token(keep_token))
    q.delete()
    db.commit()


# ── Login throttling (in memory; enough for a single operator) ────────────────


class LoginThrottle:
    WINDOW = 300.0
    FREE_ATTEMPTS = 5

    def __init__(self) -> None:
        self._fails: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def retry_after(self, key: str) -> float:
        now = time.monotonic()
        with self._lock:
            q = self._fails[key]
            while q and now - q[0] > self.WINDOW:
                q.popleft()
            extra = len(q) - self.FREE_ATTEMPTS
            if extra < 0:
                return 0.0
            wait = min(2**extra, 300)
            return max(0.0, q[-1] + wait - now)

    def failed(self, key: str) -> None:
        with self._lock:
            self._fails[key].append(time.monotonic())

    def reset(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)


throttle = LoginThrottle()
