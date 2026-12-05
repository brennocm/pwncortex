"""Common shapes produced by every importer."""

from dataclasses import dataclass, field
from typing import BinaryIO, Protocol


class ImportFormatError(ValueError):
    """The file is not valid for the chosen importer (message is user-facing)."""


@dataclass
class AssetIn:
    key: str  # importer-local reference, usually the IP or URL
    ip: str | None = None
    hostname: str | None = None
    url: str | None = None
    os: str | None = None
    kind: str = "host"
    extraports: list | None = None
    host_scripts: dict | None = None


@dataclass
class ServiceIn:
    asset_key: str
    port: int
    protocol: str = "tcp"
    state: str = "open"
    reason: str | None = None
    service: str | None = None
    product: str | None = None
    version: str | None = None
    extrainfo: str | None = None
    cpe: str | None = None
    scripts: dict | None = None


@dataclass
class CandidateHit:
    asset_key: str
    port: int | None = None
    protocol: str = "tcp"
    detail: str = ""
    evidence: str | None = None


@dataclass
class CandidateIn:
    rule_id: str  # pluginID, template-id, issue type, NVT OID, CVE …
    title: str
    severity: str
    hits: list[CandidateHit] = field(default_factory=list)
    cvss_vector: str | None = None
    cvss_score: float | None = None
    cve_ids: list[str] = field(default_factory=list)
    cwe: str | None = None
    description: str | None = None
    solution: str | None = None
    references: list[str] = field(default_factory=list)


@dataclass
class ImportResult:
    assets: list[AssetIn] = field(default_factory=list)
    services: list[ServiceIn] = field(default_factory=list)
    candidates: list[CandidateIn] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class Importer(Protocol):
    name: str
    label: str
    extensions: tuple[str, ...]

    def detect(self, filename: str, head: bytes) -> bool: ...

    def parse(self, stream: BinaryIO) -> ImportResult: ...


def text(el, path: str, default: str | None = None) -> str | None:
    """findtext that strips and returns None for blank values."""
    if el is None:
        return default
    v = el.findtext(path)
    if v is None:
        return default
    v = v.strip()
    return v or default


def head_text(head: bytes) -> str:
    return head[:4096].decode("utf-8", errors="ignore").lower()
