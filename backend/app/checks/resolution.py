"""Resolution and readability.

Pixel count alone does not tell you whether text is readable: a 12 MP photo of
a page across the room has tiny text. So we also estimate the *character
height in native pixels*:

  adaptive threshold -> dark-on-light blobs -> keep letter-shaped components
  -> median height.

OCR engines need roughly 10-20 px tall characters; below ~8 px letters
lose the strokes that tell them apart. If there are too few letter-like
components (a page with little text), we do *not* fail: that only means
there is little text, not that it is unreadable.
"""
import cv2
import numpy as np

from ..config import Thresholds, settings
from ..imaging import resize_max_side
from .base import CheckResult

FIX_RES = "The image resolution is too low to read the text. Move closer to the document or use a higher camera resolution."


def estimate_text_height(gray_native: np.ndarray, page_mask: np.ndarray | None = None) -> dict:
    """Median height (native px) of character-like dark components."""
    g, scale = resize_max_side(gray_native, 2000)       # bound the cost on 48 MP photos
    H, W = g.shape
    binary = cv2.adaptiveThreshold(cv2.GaussianBlur(g, (3, 3), 0), 255,
                                   cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 25, 15)
    if page_mask is not None:
        m = cv2.resize(page_mask, (W, H), interpolation=cv2.INTER_NEAREST)
        binary[m == 0] = 0
    n, _, stats, _ = cv2.connectedComponentsWithStats(binary)
    heights = []
    for i in range(1, n):
        x, y, cw, ch, area = stats[i]
        if ch < 3 or area < 6 or ch > 0.08 * H:
            continue
        if cw > 6 * ch:                               # long lines/rules, not letters
            continue
        fill = area / float(cw * ch)
        if 0.1 <= fill <= 0.95:
            heights.append(ch / scale)
    return {"char_components": len(heights),
            "median_char_height_px": float(np.median(heights)) if heights else None}


def check_resolution(gray_native: np.ndarray, page_mask: np.ndarray | None = None,
                     t: Thresholds = settings.thresholds) -> CheckResult:
    h, w = gray_native.shape
    mp = w * h / 1e6
    short = min(w, h)
    details = {"width": w, "height": h, "megapixels": round(mp, 2)}
    details.update(estimate_text_height(gray_native, page_mask))
    text_h = details["median_char_height_px"]
    needed = t.text_min_components if page_mask is not None else t.text_min_components_no_page
    enough_text = details["char_components"] >= needed
    details["text_detected"] = enough_text   # shared evidence for readability/document checks

    if short < t.res_min_short_side or mp < t.res_min_megapixels:
        return CheckResult("resolution", "fail", short, t.res_min_short_side, "px (short side)",
                           f"Image resolution is too low ({w}x{h} px).", FIX_RES, details,
                           code="low_resolution")
    if enough_text and text_h is not None and text_h < t.text_min_height_fail:
        return CheckResult("resolution", "fail", text_h, t.text_min_height_fail, "px character height",
                           f"Text is too small to read reliably (characters ~{text_h:.0f} px tall).",
                           FIX_RES, details, code="text_too_small")
    if enough_text and text_h is not None and text_h < t.text_min_height_warn:
        return CheckResult("resolution", "warn", text_h, t.text_min_height_warn, "px character height",
                           f"Text is small (characters ~{text_h:.0f} px tall); OCR may miss some words.",
                           "Move a little closer to the document.", details)
    if short < t.res_warn_short_side:
        return CheckResult("resolution", "warn", short, t.res_warn_short_side, "px (short side)",
                           f"Resolution is modest ({w}x{h} px).",
                           "A higher-resolution photo would improve text recognition.", details)
    msg = (f"Resolution is sufficient ({w}x{h} px, characters ~{text_h:.0f} px tall)."
           if enough_text and text_h else
           f"Resolution is sufficient ({w}x{h} px); little text to measure, readability will be confirmed by OCR.")
    return CheckResult("resolution", "pass", short, t.res_min_short_side, "px (short side)", msg, None, details)
