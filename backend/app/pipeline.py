"""Runs the inspection for one image.

inspect_image():  EXIF + OSD orientation -> save corrected copy
                  -> pixel checks -> OCR -> readability + document presence
                  -> decision -> classification (accepted images only)

Order matters: boundary runs first because its page outline tells glare
("does it overlap the page's text?") and resolution ("measure text on the page,
not the desk texture") where to look.
"""
import cv2
import numpy as np

from . import storage
from .checks.base import CheckResult
from .checks.blur import check_blur
from .checks.boundary import check_boundary
from .checks.brightness import check_brightness
from .checks.document import check_document_presence
from .checks.glare import check_glare
from .checks.readability import check_readability
from .checks.resolution import check_resolution
from .classifier import classify
from .config import settings
from .decision import Decision, decide
from .imaging import pil_from_bytes, pil_to_bgr, resize_max_side
from .ocr import run_ocr
from .orientation import correct_orientation


def run_quality_checks(bgr_native: np.ndarray) -> dict[str, CheckResult]:
    t = settings.thresholds
    bgr, _ = resize_max_side(bgr_native, t.analysis_max_side)
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    gray_native = cv2.cvtColor(bgr_native, cv2.COLOR_BGR2GRAY)

    boundary = check_boundary(bgr, gray, t)
    quad_norm = boundary.details.get("quad")
    quad_px = None
    page_mask = None
    if quad_norm:
        h, w = gray.shape
        quad_px = np.array([[x * w, y * h] for x, y in quad_norm], np.float32)
        page_mask = np.zeros((h, w), np.uint8)
        cv2.fillPoly(page_mask, [quad_px.astype(np.int32)], 1)

    return {
        "blur": check_blur(gray, t),
        "brightness": check_brightness(gray, t),
        "glare": check_glare(gray, quad_px, t),
        "boundary": boundary,
        "resolution": check_resolution(gray_native, page_mask, t),
    }


def inspect_image(image_id: str, data: bytes) -> dict:
    """Quality inspection of one image (the API's /api/inspect result)."""
    return inspect_image_full(image_id, data)[0]


def inspect_image_full(image_id: str, data: bytes):
    """Like inspect_image, but also returns the OcrResult (with word boxes).

    The KYC layer (app/kyc) builds on this: it needs the words and positions,
    which are deliberately not part of the API result.
    """
    img, orientation = correct_orientation(pil_from_bytes(data))
    storage.save_corrected(image_id, img)

    checks = run_quality_checks(pil_to_bgr(img))
    ocr = run_ocr(img)

    checks["readability"] = check_readability(checks["resolution"], ocr)
    hides = any(checks[k].status == "fail" for k in ("blur", "brightness")) or \
        checks["resolution"].code == "low_resolution"
    checks["document"] = check_document_presence(checks["boundary"], checks["resolution"], ocr, hides)

    verdict = decide(checks, orientation["corrected"])
    accepted = verdict["decision"] != Decision.REJECTED.value

    ocr_out = ocr.to_dict()
    if not accepted:
        # Text from rejected photos is unreliable and not needed: don't return it.
        ocr_out["text"] = None
    return {
        **verdict,
        "orientation": orientation,
        "corrected_width": img.width,
        "corrected_height": img.height,
        "checks": {name: c.to_dict() for name, c in checks.items()},
        "ocr": ocr_out,
        "classification": classify(ocr.text) if (accepted and ocr.available) else None,
    }, ocr
