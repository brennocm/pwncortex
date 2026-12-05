"""Small shared helpers: severities, JSON columns, environment flags."""

import json
import os
from typing import Any

SEVERITIES = ["critical", "high", "medium", "low", "info"]
SEVERITY_RANK = {s: i for i, s in enumerate(reversed(SEVERITIES))}  # info=0 … critical=4

_SEVERITY_ALIASES = {
    "critical": "critical",
    "crit": "critical",
    "high": "high",
    "medium": "medium",
    "moderate": "medium",
    "med": "medium",
    "low": "low",
    "info": "info",
    "informational": "info",
    "information": "info",
    "none": "info",
    "log": "info",
    "unknown": "info",
}


def normalize_severity(value: Any, default: str = "info") -> str:
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return severity_from_score(float(value))
    v = str(value).strip().lower()
    if v.isdigit():  # Nessus 0-4
        return ["info", "low", "medium", "high", "critical"][min(int(v), 4)]
    return _SEVERITY_ALIASES.get(v, default)


def severity_from_score(score: float | None) -> str:
    if score is None or score <= 0:
        return "info"
    if score < 4.0:
        return "low"
    if score < 7.0:
        return "medium"
    if score < 9.0:
        return "high"
    return "critical"


def max_severity(values) -> str | None:
    best = None
    for v in values:
        if v is None:
            continue
        if best is None or SEVERITY_RANK.get(v, 0) > SEVERITY_RANK.get(best, 0):
            best = v
    return best


def jload(value: str | None, default: Any = None) -> Any:
    if not value:
        return default if default is not None else []
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return default if default is not None else []


def jdump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def env_flag(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    if v is None:
        return default
    return v.strip().lower() in {"1", "true", "yes", "on"}


def data_dir() -> str:
    path = os.environ.get("PWNCORTEX_DATA_DIR") or os.path.join(os.getcwd(), "data")
    os.makedirs(path, exist_ok=True)
    return path


def uploads_dir() -> str:
    path = os.environ.get("PWNCORTEX_UPLOADS_DIR") or os.path.join(os.getcwd(), "uploads")
    os.makedirs(path, exist_ok=True)
    return path
