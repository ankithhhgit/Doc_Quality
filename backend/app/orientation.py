"""Orientation correction: EXIF first, Tesseract OSD second.

1. EXIF: phones often store pixels in sensor orientation plus a tag saying
   how to display them. OpenCV ignores the tag, so we apply it explicitly
   (Pillow's ImageOps.exif_transpose handles all 8 values, including mirrors).
2. OSD: for images with no or wrong EXIF, Tesseract estimates text rotation
   (0/90/180/270) from character shapes. High confidence: apply it.
   Low confidence: verify by running OCR (psm 6) on both orientations and keep
   the one that reads more words confidently. Very low or failure: leave as is.
   If OSD fails on the grayscale image, it is retried on a binarised copy; that
   fallback is never trusted on confidence alone and is always OCR-verified.
   Limitation: if OSD still cannot run (too little text), no rotation is
   attempted; trying all four rotations with OCR would quadruple the cost.
"""
import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageOps

from .config import settings
from .ocr import run_ocr, tesseract_status

EXIF_ORIENTATION_TAG = 0x0112
EXIF_MEANING = {1: "normal", 2: "mirrored", 3: "rotated 180°", 4: "mirrored vertically",
                5: "mirrored + rotated 90° CW", 6: "rotated 90° CW", 7: "mirrored + rotated 90° CCW",
                8: "rotated 90° CCW"}


def apply_exif(img: Image.Image) -> tuple[Image.Image, dict]:
    try:
        tag = img.getexif().get(EXIF_ORIENTATION_TAG)
    except Exception:          # malformed EXIF must not break the upload
        tag = None
    info = {"exif_orientation": tag, "exif_meaning": EXIF_MEANING.get(tag), "exif_applied": False}
    if tag and tag != 1:
        img = ImageOps.exif_transpose(img)
        info["exif_applied"] = True
    return img, info


def _binarise(gray: Image.Image) -> Image.Image:
    """Adaptive threshold: text -> black, paper AND textured background -> white."""
    g = cv2.GaussianBlur(np.asarray(gray), (3, 3), 0)
    return Image.fromarray(cv2.adaptiveThreshold(g, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                                 cv2.THRESH_BINARY, 31, 15))


def _osd(probe: Image.Image) -> dict | None:
    try:
        osd = pytesseract.image_to_osd(probe, output_type=pytesseract.Output.DICT, timeout=15)
    except (pytesseract.TesseractError, RuntimeError, OSError):
        return None            # e.g. "Too few characters": normal for non-documents
    return {"rotate": int(osd["rotate"]) % 360, "confidence": float(osd["orientation_conf"])}


def detect_osd(img: Image.Image) -> dict | None:
    """Returns {'rotate': deg clockwise to fix, 'confidence': float, 'input': str} or None.

    Grayscale first. If OSD fails, retry on a binarised copy: found by the
    stress test, where a small page on a wood-grain desk made OSD fail
    ("too few characters") at every scale, while binarising removed the
    texture and OSD then succeeded with confidence 6-9.
    """
    status = tesseract_status()
    if not (status["available"] and status["osd_available"]):
        return None
    probe = img.convert("L")
    m = settings.thresholds.osd_max_side
    if max(probe.size) > m:
        s = m / max(probe.size)
        probe = probe.resize((round(probe.width * s), round(probe.height * s)), Image.LANCZOS)
    result = _osd(probe)
    if result is not None:
        return {**result, "input": "grayscale"}
    result = _osd(_binarise(probe))
    return {**result, "input": "binarised"} if result is not None else None


def rotate_clockwise(img: Image.Image, degrees: int) -> Image.Image:
    # Pillow rotates counter-clockwise for positive angles.
    return img.rotate(-degrees, expand=True) if degrees % 360 else img


def correct_orientation(img: Image.Image) -> tuple[Image.Image, dict]:
    t = settings.thresholds
    img, info = apply_exif(img)
    info.update(osd_rotate=None, osd_confidence=None, osd_applied=False, osd_method=None)

    osd = detect_osd(img)
    if osd is None:
        info["osd_method"] = "unavailable_or_too_little_text"
    else:
        info["osd_rotate"], info["osd_confidence"] = osd["rotate"], round(osd["confidence"], 2)
        info["osd_input"] = osd["input"]
        if osd["rotate"] == 0:
            info["osd_method"] = "upright"
        elif osd["confidence"] >= t.osd_min_confidence and osd["input"] == "grayscale":
            img = rotate_clockwise(img, osd["rotate"])
            info.update(osd_applied=True, osd_method="osd_confident")
        elif osd["confidence"] >= t.osd_verify_confidence:
            # Low confidence, OR a result from the binarised fallback (which can be
            # confidently wrong: an ID card's dark header band made it report 180°
            # at ~7 confidence): let OCR decide between "as is" and the proposal.
            # psm 6 matters: the default layout mode (psm 3) can read a sideways
            # text block as vertical text, so both orientations would score the same.
            candidate = rotate_clockwise(img, osd["rotate"])
            before, after = run_ocr(img, psm=6), run_ocr(candidate, psm=6)
            info["ocr_verification"] = {"as_is_confident_words": before.confident_words,
                                        "rotated_confident_words": after.confident_words}
            if after.confident_words > max(2, before.confident_words * 1.5):
                img = candidate
                info.update(osd_applied=True, osd_method="osd_verified_by_ocr")
            else:
                info["osd_method"] = "osd_rejected_by_ocr"
        else:
            info["osd_method"] = "osd_low_confidence_ignored"

    info["corrected"] = info["exif_applied"] or info["osd_applied"]
    return img, info
