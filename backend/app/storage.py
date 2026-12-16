"""Local filesystem storage.

Files are named by a server-generated UUID, so a client can never influence a
path (no "../../etc/passwd" tricks). Lookups only accept a strict UUID pattern.
"""
import re
import uuid
from pathlib import Path

from .config import settings

_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_EXT = {"jpeg": ".jpg", "png": ".png"}
KINDS = ("originals", "corrected", "redacted")


def ensure_dirs() -> None:
    settings.originals_dir.mkdir(parents=True, exist_ok=True)
    settings.corrected_dir.mkdir(parents=True, exist_ok=True)


def new_image_id() -> str:
    return uuid.uuid4().hex


def save_original(image_id: str, data: bytes, fmt: str) -> Path:
    ensure_dirs()
    path = settings.originals_dir / f"{image_id}{_EXT[fmt]}"
    path.write_bytes(data)
    return path


def save_corrected(image_id: str, img) -> Path:
    """Save the orientation-corrected image as high-quality JPEG.

    (PNG would be lossless but ~5x larger for photos; this copy is for display
    and OCR review, while the untouched original is kept in originals/.)
    """
    ensure_dirs()
    path = settings.corrected_dir / f"{image_id}.jpg"
    img.convert("RGB").save(path, "JPEG", quality=92)
    return path


def save_redacted(image_id: str, img) -> Path:
    """Display copy with identifier regions blacked out (KYC layer)."""
    folder = settings.storage_dir / "redacted"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{image_id}.jpg"
    img.convert("RGB").save(path, "JPEG", quality=88)
    return path


def find_image(kind: str, image_id: str) -> Path | None:
    """Resolve a stored file. Returns None for anything that isn't a valid id/kind."""
    if kind not in KINDS or not _ID_RE.fullmatch(image_id):
        return None
    base = settings.storage_dir / kind
    for ext in (".jpg", ".png"):
        candidate = base / f"{image_id}{ext}"
        if candidate.is_file():
            return candidate
    return None


def delete_image(image_id: str) -> int:
    """Delete every stored copy (original + corrected) of one image. Returns files removed."""
    if not _ID_RE.fullmatch(image_id):
        return 0
    removed = 0
    for kind in KINDS:
        for ext in (".jpg", ".png"):
            path = settings.storage_dir / kind / f"{image_id}{ext}"
            if path.is_file():
                path.unlink()
                removed += 1
    return removed


def read_original(image_id: str) -> bytes | None:
    path = find_image("originals", image_id)
    return path.read_bytes() if path else None
