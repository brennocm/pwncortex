"""File storage for uploads and attachments, addressed by SHA-256."""

import hashlib
import os
import shutil

from src.domain.common import uploads_dir

IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp", "image/gif"}
ATTACHMENT_MIMES = IMAGE_MIMES | {"text/plain"}
EXT_BY_MIME = {
    "image/png": "png",
    "image/jpeg": "jpg",
    "image/webp": "webp",
    "image/gif": "gif",
    "text/plain": "txt",
}


def sniff_mime(data: bytes) -> str | None:
    """Content-based type detection for the formats attachments accept."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    try:
        sample = data[:8192].decode("utf-8")
    except UnicodeDecodeError:
        return None
    if "\x00" in sample:
        return None
    return "text/plain"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def project_dir(project_id: str, sub: str = "") -> str:
    # project ids are server-generated UUIDs; refuse anything else defensively
    if not project_id or any(c not in "0123456789abcdef-" for c in project_id.lower()):
        raise ValueError("invalid project id")
    path = os.path.join(uploads_dir(), project_id, sub) if sub else os.path.join(uploads_dir(), project_id)
    os.makedirs(path, exist_ok=True)
    return path


def store(data: bytes, directory: str, ext: str) -> tuple[str, str]:
    """Write ``data`` as ``<sha256>.<ext>`` inside ``directory``; returns (path, sha)."""
    digest = sha256(data)
    ext = "".join(c for c in ext.lower() if c.isalnum())[:10] or "bin"
    path = os.path.join(directory, f"{digest}.{ext}")
    if not os.path.exists(path):
        tmp = path + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    return path, digest


def remove_project_files(project_id: str) -> None:
    path = os.path.join(uploads_dir(), project_id)
    if os.path.isdir(path) and os.path.realpath(path).startswith(os.path.realpath(uploads_dir()) + os.sep):
        shutil.rmtree(path, ignore_errors=True)


def safe_remove(path: str | None) -> None:
    if not path:
        return
    real = os.path.realpath(path)
    if real.startswith(os.path.realpath(uploads_dir()) + os.sep) and os.path.isfile(real):
        os.remove(real)
