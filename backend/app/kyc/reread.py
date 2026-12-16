"""Independent re-reads of identifier crops: evidence beyond one OCR pass.

One OCR pass can be wrong with high confidence. For every identifier the
extractor found, we crop its box and read it again at four text heights
(single-line mode, A-Z0-9 only). Each re-read is normalised with the same
format template. Then:

  * re-reads that fit the format exactly as read (no coercion) and DISAGREE
    with the first read -> ambiguous
  * re-reads that read the corrected character directly (e.g. 'Z1234567'
    where the first pass needed a 2->Z fix) -> the fix is confirmed
  * a low-confidence first read that >= 2 re-reads reproduce exactly
    -> accepted, with that evidence stated
  * otherwise the first read stands, unchanged

Re-reads use the same engine, so agreement is weaker evidence than a second
engine; they catch *unstable* readings, not *systematic* ones. Systematic
confusions observed in testing are listed in config/ocr_confusions.json and
always go to a human unless a re-read resolves them.
"""
import json
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np
import pytesseract
from PIL import Image

from ..config import settings
from .masking import fingerprint, mask_value
from .normalise import apply_template, compact

HEIGHTS = (28, 40, 56, 80)
WHITELIST = "-c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


@lru_cache(maxsize=1)
def confusions() -> dict:
    path = Path(__file__).resolve().parent / "config" / "ocr_confusions.json"
    return json.loads(path.read_text())["letter_positions"]


def reread(image: Image.Image, box) -> list[str]:
    """Raw re-reads (compacted) of the box (normalised x, y, w, h) at several scales."""
    W, H = image.size
    x, y, w, h = box
    pad = h * 0.35
    x0, y0 = max(0, int((x - pad) * W)), max(0, int((y - pad) * H))
    x1, y1 = min(W, int((x + w + pad) * W)), min(H, int((y + h + pad) * H))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return []
    g = np.asarray(image.convert("L").crop((x0, y0, x1, y1)))
    out = []
    for target in HEIGHTS:
        s = target / g.shape[0]
        im = cv2.resize(g, None, fx=s, fy=s, interpolation=cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC)
        im = cv2.copyMakeBorder(im, 10, 10, 10, 10, cv2.BORDER_REPLICATE)
        try:
            txt = pytesseract.image_to_string(Image.fromarray(im), config=f"--psm 7 {WHITELIST}",
                                              timeout=settings.thresholds.ocr_timeout_s)
        except (RuntimeError, pytesseract.TesseractError, OSError):
            continue
        out.append(compact(txt))
    return out


def verify_identifier(f, spec, doc_type: str, image) -> None:
    """Mutates FieldResult f (an identifier the extractor found) with re-read evidence."""
    value = f._value
    if image is None or not f.box or value is None or f.status not in ("extracted", "low_confidence"):
        return
    raws = reread(image, f.box)
    valid = []
    for r in raws:
        fixed, _ = apply_template(r, spec.template)
        if fixed and spec.pattern.fullmatch(fixed):
            valid.append((r, fixed))
    exact = sum(1 for r, fixed in valid if r == value)          # read with no fix needed
    # Only a re-read that fits the format AS READ is evidence of a different
    # value. A coerced variant ('Q' in a digit slot forced to '0') is our own
    # guess, not something the engine saw.
    disagree = sorted({r for r, fixed in valid if r == fixed and r != value})
    f.facts["rereads"] = {"total": len(raws), "format_valid": len(valid), "agree": len(valid) - sum(
        1 for _, x in valid if x != value), "exact": exact}

    if disagree:
        shown = ", ".join(mask_value(v, spec.mask) for v in disagree)
        f.status, f.review_required = "ambiguous", True
        f.explanation = (f"Independent re-reads disagree with the first reading "
                         f"({mask_value(value, spec.mask)} vs {shown}). Not choosing one automatically.")
        return

    if f.corrections and exact:
        f.facts["fix_confirmed"] = True
        f.confidence = f._base_conf            # the penalty was for an unconfirmed fix
        if f.status == "low_confidence" and f.confidence >= spec.min_confidence:
            f.status, f.review_required = "extracted", False
            f.explanation = f"Read via {f.method} (confidence {f.confidence:.0f})."
        f.explanation += (f" Format-forced OCR fix ({'; '.join(f.corrections)}) confirmed: "
                          f"{exact} of {len(raws)} re-reads read it directly.")
    if f.status == "low_confidence" and exact >= 2:
        f.status, f.review_required = "extracted", False
        f.explanation = (f"First-pass OCR confidence was low ({f.confidence:.0f}), but {exact} of {len(raws)} "
                         "independent re-reads at different scales read exactly the same value.")

    if f.status == "extracted":
        risky = []
        for i, (ch, cls) in enumerate(zip(value, spec.template or "")):
            alt = confusions().get(ch)
            if cls in ("L", "A") and alt:
                risky.append(f"character {i + 1} '{ch}' could be {' or '.join(repr(a) for a in alt['could_be'])}")
        if risky:
            f.status, f.review_required = "low_confidence", True
            f.facts["confusable"] = risky
            f.explanation = ("Read consistently, but contains characters this OCR engine is known to confuse "
                             "with high confidence (" + "; ".join(risky) + "). Confirm them against the image.")


__all__ = ["verify_identifier", "reread", "fingerprint"]
