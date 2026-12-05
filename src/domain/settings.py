"""Application settings stored in ``app_settings`` with env fallbacks.

Secrets (OpenRouter and NVD API keys) are encrypted at rest with Fernet; the
key lives in ``<data_dir>/secret.key`` (mode 0600), generated on first use.
"""

import os
import threading

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy.orm import Session

from src.data.models import AppSettings
from src.domain.common import data_dir, env_flag

SECRET_KEYS = {"openrouter_api_key", "nvd_api_key"}
_ENC_PREFIX = "enc:v1:"
_lock = threading.Lock()
_fernet: Fernet | None = None

DEFAULTS = {
    "llm_provider": lambda: os.environ.get("LLM_PROVIDER", "ollama"),
    "ollama_model": lambda: os.environ.get("OLLAMA_MODEL", "qwen2.5:3b"),
    "openrouter_model": lambda: os.environ.get("OPENROUTER_MODEL", "anthropic/claude-3.5-haiku"),
    "openrouter_api_key": lambda: os.environ.get("OPENROUTER_API_KEY") or None,
    "nvd_api_key": lambda: os.environ.get("NVD_API_KEY") or None,
    "llm_timeout": lambda: os.environ.get("PWNCORTEX_LLM_TIMEOUT", "120"),
    "offline": lambda: "1" if env_flag("PWNCORTEX_OFFLINE") else "0",
    "auto_enrich": lambda: "0",
    "epss_enabled": lambda: "0",
    "nvd_min_severity": lambda: "medium",
    "import_min_severity": lambda: "low",
}


def _get_fernet() -> Fernet:
    global _fernet
    with _lock:
        if _fernet is None:
            path = os.path.join(data_dir(), "secret.key")
            if not os.path.exists(path):
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as fh:
                    fh.write(Fernet.generate_key())
            with open(path, "rb") as fh:
                _fernet = Fernet(fh.read().strip())
        return _fernet


def get(db: Session, key: str) -> str | None:
    row = db.get(AppSettings, key)
    value = row.value if row else None
    if value and key in SECRET_KEYS:
        if value.startswith(_ENC_PREFIX):
            try:
                value = _get_fernet().decrypt(value[len(_ENC_PREFIX) :].encode()).decode()
            except InvalidToken:
                value = None
        # legacy plaintext values are returned as-is and re-encrypted on next save
    if value in (None, ""):
        default = DEFAULTS.get(key)
        return default() if default else None
    return value


def set(db: Session, key: str, value: str | None) -> None:  # noqa: A001 - module-level API
    if value is not None and key in SECRET_KEYS and value != "":
        value = _ENC_PREFIX + _get_fernet().encrypt(value.encode()).decode()
    row = db.get(AppSettings, key)
    if row:
        row.value = value
    else:
        db.add(AppSettings(key=key, value=value))
        db.flush()  # sessions run with autoflush off; make the row visible to db.get()


def is_set(db: Session, key: str) -> bool:
    return bool(get(db, key))


def offline(db: Session) -> bool:
    return env_flag("PWNCORTEX_OFFLINE") or get(db, "offline") == "1"
