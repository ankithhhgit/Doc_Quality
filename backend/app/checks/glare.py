"""Glare detection.

Glare is a specular reflection: a *connected* region that is fully saturated
(at or near 255) and *brighter than the paper around it*. Text under it is
washed out.

Why not just "count bright pixels"? White paper is bright. We avoid
false alarms with three rules:
  1. Saturation, not brightness: only pixels >= 250 count. Paper in a phone
     photo usually sits at about 200-245.
  2. Connected blobs only: connectedComponents groups pixels, and small
     specks are ignored.
  3. Relative to the paper: if the page itself is near-white (a scan or a
     very bright exposure), saturated pixels are just paper, not glare.
Finally, we only count glare that overlaps the area where text is,
so a hotspot on an empty margin or on the desk is not a rejection.
"""
import cv2
import numpy as np

from ..config import Thresholds, settings
from .base import CheckResult

FIX_GLARE = "Glare is obscuring the document. Tilt the phone or document slightly, move away from direct light, or turn off the flash."


def _content_mask(gray: np.ndarray, page: np.ndarray, glare: np.ndarray) -> np.ndarray:
    """Rectangle around the text-like edges inside the page (approximate text area)."""
    inner = cv2.erode(page, np.ones((25, 25), np.uint8))       # drop the page outline itself
    edges = cv2.Canny(cv2.GaussianBlur(gray, (3, 3), 0), 50, 150)
    edges[(inner == 0) | (cv2.dilate(glare, np.ones((9, 9), np.uint8)) > 0)] = 0
    ys, xs = np.nonzero(edges)
    if len(xs) < 50:                                            # blank page: whole page counts
        return page
    x0, x1 = np.percentile(xs, (1, 99)).astype(int)
    y0, y1 = np.percentile(ys, (1, 99)).astype(int)
    mask = np.zeros_like(page)
    mask[y0:y1 + 1, x0:x1 + 1] = 1
    return mask & page


def check_glare(gray: np.ndarray, quad_px: np.ndarray | None = None,
                t: Thresholds = settings.thresholds) -> CheckResult:
    h, w = gray.shape
    page = np.zeros((h, w), np.uint8)
    if quad_px is not None:
        cv2.fillPoly(page, [quad_px.astype(np.int32)], 1)
    else:
        page[:] = 1
    page_px = int(page.sum())

    paper_level = float(np.median(gray[page > 0]))
    sat = (gray >= t.glare_intensity).astype(np.uint8)
    sat = cv2.morphologyEx(sat, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    sat &= page

    n, labels, stats, _ = cv2.connectedComponentsWithStats(sat)
    min_px = t.glare_min_blob * page_px
    big = [i for i in range(1, n) if stats[i, cv2.CC_STAT_AREA] >= min_px]
    glare = np.isin(labels, big).astype(np.uint8) if big else np.zeros_like(sat)

    details = {
        "paper_level": round(paper_level, 1),
        "glare_blobs": len(big),
        "glare_area_pct": round(100 * glare.sum() / page_px, 2),
        "largest_blob_pct": round(100 * max((stats[i, cv2.CC_STAT_AREA] for i in big), default=0) / page_px, 2),
        "page_region": "document" if quad_px is not None else "whole image",
    }

    if paper_level >= t.glare_paper_white:
        details["note"] = "Page is uniformly near-white; saturated areas are treated as paper, not glare."
        return CheckResult("glare", "pass", 0.0, t.glare_fail * 100, "% of text area",
                           "No glare hotspot distinguishable from the white page.", None, details)

    content = _content_mask(gray, page, glare)
    obscured = float((glare & content).sum() / max(1, content.sum()))
    details["obscured_text_area_pct"] = round(100 * obscured, 2)

    if obscured >= t.glare_fail:
        return CheckResult(
            "glare", "fail", obscured * 100, t.glare_fail * 100, "% of text area",
            f"Glare is obscuring the document ({obscured:.0%} of the text area is washed out).",
            FIX_GLARE, details, code="glare")
    if obscured >= t.glare_warn or details["glare_area_pct"] >= t.glare_fail * 100:
        return CheckResult(
            "glare", "warn", obscured * 100, t.glare_warn * 100, "% of text area",
            "Some glare is present but it does not appear to cover much text.",
            "Tilt the phone slightly to avoid reflections.", details)
    return CheckResult("glare", "pass", obscured * 100, t.glare_fail * 100, "% of text area",
                       "No significant glare detected.", None, details)
