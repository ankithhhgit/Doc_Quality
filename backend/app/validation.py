"""Upload validation.

Never trust anything the client controls (filename, extension, Content-Type).
Checks run cheapest-first:
  1. extension allow-list
  2. size limit (enforced while streaming, so huge uploads never fill memory)
  3. magic bytes (the real file signature)
  4. full decode with Pillow, with a pixel-count cap (decompression bombs)
"""
import io
from dataclasses import dataclass
from pathlib import PurePath
from typing import BinaryIO

from PIL import Image, UnidentifiedImageError

from .config import settings

# Pillow raises DecompressionBombError above 2x this value and warns above 1x.
Image.MAX_IMAGE_PIXELS = settings.max_image_pixels

_CHUNK = 1024 * 1024

# File signatures. JPEG: FF D8 FF.  PNG: 89 'P' 'N' 'G' 0D 0A 1A 0A.
_MAGIC = {
    "jpeg": b"\xff\xd8\xff",
    "png": b"\x89PNG\r\n\x1a\n",
}


class ImageValidationError(Exception):
    """A client error carrying an HTTP status and a stable machine-readable code."""

    def __init__(self, status_code: int, code: str, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message


@dataclass
class ValidatedImage:
    data: bytes
    fmt: str            # "jpeg" or "png" (detected, not claimed)
    width: int
    height: int
    display_name: str   # sanitised, for display only; never used in a path


def safe_display_name(filename: str | None) -> str:
    """Strip any directory components and control characters from a client filename."""
    if not filename:
        return "upload"
    # Handle both / and \ so "..\\..\\evil.png" also collapses to "evil.png".
    name = PurePath(filename.replace("\\", "/")).name
    name = "".join(ch for ch in name if ch.isprintable())[:120]
    return name or "upload"


def read_limited(stream: BinaryIO, limit: int) -> bytes:
    """Read at most `limit` bytes; raise 413 as soon as the limit is crossed."""
    buf = bytearray()
    while True:
        chunk = stream.read(_CHUNK)
        if not chunk:
            break
        buf.extend(chunk)
        if len(buf) > limit:
            raise ImageValidationError(
                413, "file_too_large",
                f"File exceeds the {limit // (1024 * 1024)} MB limit.",
            )
    return bytes(buf)


def detect_format(data: bytes) -> str | None:
    for fmt, magic in _MAGIC.items():
        if data.startswith(magic):
            return fmt
    return None


def validate_upload(filename: str | None, stream: BinaryIO) -> ValidatedImage:
    display = safe_display_name(filename)

    ext = PurePath(display).suffix.lower()
    if ext not in settings.allowed_extensions:
        raise ImageValidationError(
            415, "unsupported_type",
            f"Unsupported file type '{ext or 'none'}'. Upload a JPG, JPEG or PNG image.",
        )

    data = read_limited(stream, settings.max_upload_bytes)
    if not data:
        raise ImageValidationError(400, "empty_file", "The uploaded file is empty.")

    fmt = detect_format(data)
    if fmt is None:
        raise ImageValidationError(
            415, "unsupported_type",
            "File content is not a JPG or PNG image (the extension does not match the content).",
        )

    try:
        # verify() checks structure cheaply but leaves the object unusable,
        # so we reopen and force a full decode with load() to catch truncation.
        with Image.open(io.BytesIO(data)) as probe:
            probe.verify()
        with Image.open(io.BytesIO(data)) as img:
            img.load()
            width, height = img.size
    except Image.DecompressionBombError:
        raise ImageValidationError(
            413, "image_too_large",
            f"Image has too many pixels (limit {settings.max_image_pixels:,}).",
        )
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise ImageValidationError(
            422, "corrupted_image",
            "The image file is corrupted or incomplete and could not be decoded.",
        )

    return ValidatedImage(data=data, fmt=fmt, width=width, height=height, display_name=display)
