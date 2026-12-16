"""Masking of sensitive identifiers for API responses, the UI and logs.

Rules:
  PAN       ABCPE1234F   -> XXXXX1234X  (only the four digits shown)
  Aadhaar   any form     -> XXXX XXXX 1234
  others    Z1234567     -> ****4567
Masking happens before a value leaves the KYC layer; the unmasked identifier
is only used transiently (format checks) and kept as a keyed hash (fingerprint)
for duplicate detection.
"""
import hashlib
import hmac
import logging
import os
import re
import secrets

from ..config import settings


def mask_pan(v: str) -> str:
    return "XXXXX" + v[5:9] + "X" if len(v) == 10 else "*" * len(v)


def mask_aadhaar(v: str) -> str:
    digits = re.sub(r"\D", "", v)
    return "XXXX XXXX " + (digits[-4:] if len(digits) >= 4 else "????")


def mask_last4(v: str) -> str:
    return "*" * max(0, len(v) - 4) + v[-4:]


def mask_value(v: str | None, how: str) -> str | None:
    if v is None:
        return None
    return {"pan": mask_pan, "aadhaar": mask_aadhaar, "last4": mask_last4}.get(how, lambda x: x)(v)


# Patterns that must never appear unmasked in logs.
_LOG_PATTERNS = [
    (re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b"), lambda m: mask_pan(m.group(0))),          # PAN
    (re.compile(r"\b[2-9][0-9]{3}\s?[0-9]{4}\s?[0-9]{4}\b"), lambda m: mask_aadhaar(m.group(0))),  # Aadhaar
    (re.compile(r"\b[0-9]{9,18}\b"), lambda m: mask_last4(m.group(0))),                   # account numbers
]


def mask_text(s: str) -> str:
    for rx, fn in _LOG_PATTERNS:
        s = rx.sub(fn, s)
    return s


class MaskingLogFilter(logging.Filter):
    """Attach to log handlers: rewrites any record so identifiers are masked."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        masked = mask_text(msg)
        if masked != msg:
            record.msg, record.args = masked, ()
        return True


def install_log_masking() -> None:
    f = MaskingLogFilter()
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access", "pqg"):
        logger = logging.getLogger(name)
        if not any(isinstance(x, MaskingLogFilter) for x in logger.filters):
            logger.addFilter(f)
        for h in logger.handlers:
            if not any(isinstance(x, MaskingLogFilter) for x in h.filters):
                h.addFilter(f)


def _fingerprint_key() -> bytes:
    env = os.environ.get("PQG_FINGERPRINT_KEY")
    if env:
        return env.encode()
    path = settings.storage_dir / ".fingerprint_key"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(secrets.token_hex(32))
        path.chmod(0o600)
    return path.read_text().strip().encode()


def fingerprint(doc_type: str, value: str) -> str:
    """Keyed hash (HMAC-SHA256): equal identifiers -> equal fingerprints, but the
    identifier cannot be recovered from storage, and nobody without the key can
    test guesses against it."""
    return hmac.new(_fingerprint_key(), f"{doc_type}:{value}".encode(), hashlib.sha256).hexdigest()[:32]
