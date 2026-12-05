"""CVSS 3.x / 4.0 scoring via the ``cvss`` library."""

from dataclasses import dataclass

from cvss import CVSS3, CVSS4
from cvss.exceptions import CVSSError

from src.domain.common import severity_from_score


class InvalidVector(ValueError):
    pass


@dataclass
class CvssResult:
    version: str
    vector: str
    score: float
    severity: str
    metrics: dict


def score(vector: str) -> CvssResult:
    v = (vector or "").strip()
    try:
        if v.startswith("CVSS:4.0/"):
            c = CVSS4(v)
            s = float(c.base_score)
            return CvssResult("4.0", c.clean_vector(), s, severity_from_score(s), dict(c.metrics))
        if v.startswith(("CVSS:3.1/", "CVSS:3.0/")):
            c = CVSS3(v)
            s = float(c.scores()[0])
            version = "3.1" if v.startswith("CVSS:3.1/") else "3.0"
            return CvssResult(version, c.clean_vector(), s, severity_from_score(s), dict(c.metrics))
    except CVSSError as exc:
        raise InvalidVector(str(exc)) from exc
    raise InvalidVector("O vetor deve começar com CVSS:3.1/, CVSS:3.0/ ou CVSS:4.0/.")


def try_score(vector: str | None) -> CvssResult | None:
    if not vector:
        return None
    try:
        return score(vector)
    except InvalidVector:
        return None
