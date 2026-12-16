"""Redacted display copy: identifier regions blacked out.

Masking the extracted text is not enough if the UI then shows the photo with
the full PAN on it. Every image the KYC screens show by default is this copy.

What is blacked out:
  * the box of every sensitive field the extractor located (PAN, Aadhaar,
    passport, licence and EPIC numbers), and
  * any OCR word that looks like an identifier even if no field claimed it:
    a mix of letters and digits of length >= 6 (partial PAN 'ABCPE1', licence
    and passport numbers, file numbers), or a long digit run that the log
    masker treats as an identifier (Aadhaar / account numbers).
Dates and PIN codes (digits only, short) stay visible: they are compared by a
reviewer and are not identifiers.
"""
import re

from PIL import Image, ImageDraw

from .masking import mask_text

_MIXED = re.compile(r"^(?=.*[A-Za-z])(?=.*\d)[A-Za-z0-9]{6,}$")


def _looks_like_identifier(text: str) -> bool:
    compact = re.sub(r"[^A-Za-z0-9]", "", text)
    return bool(_MIXED.match(compact)) or mask_text(compact) != compact


def redact(img: Image.Image, fields: dict, tokens: list) -> tuple[Image.Image, int]:
    """Returns (copy with black boxes, number of regions covered)."""
    out = img.convert("RGB").copy()
    d = ImageDraw.Draw(out)
    W, H = out.size
    boxes = [f["box"] for f in fields.values() if f.get("sensitive") and f.get("box")]
    boxes += [t["box"] for t in tokens if _looks_like_identifier(t["text"])]
    for x, y, w, h in boxes:
        pad = 0.25 * h
        d.rectangle(((x - pad) * W, (y - pad) * H, (x + w + pad) * W, (y + h + pad) * H), fill=(20, 20, 20))
    return out, len(boxes)
