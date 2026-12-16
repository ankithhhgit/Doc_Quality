"""Document boundary detection.

Primary method (edges -> contours -> quadrilateral):
  1. Grayscale, then contrast-stretch so dim photos still have edges.
  2. Gaussian blur removes sensor noise and fine texture that would make
     Canny fire everywhere.
  3. Canny finds thin edges: gradient magnitude above `high` starts an edge,
     and above `low` continues one (hysteresis).
  4. Dilation closes small gaps so the page outline becomes one closed curve.
  5. findContours(RETR_EXTERNAL) keeps only outermost outlines; text inside
     the page is ignored.
  6. approxPolyDP simplifies each large contour; 4 convex corners = a page.

Fallback (no closed quad, e.g. the page runs off the frame):
  Segment bright, low-saturation pixels (paper) with Otsu's threshold, take the
  largest region and see which frame edges it touches. A convex paper region
  touching 1-3 edges is cut off. Touching all 4, or no paper region, means we
  cannot tell, and the result says so ("inconclusive") instead of guessing.
"""
import cv2
import numpy as np

from ..config import Thresholds, settings
from ..imaging import stretch_contrast
from .base import CheckResult

FIX_CUT = "Part of the document appears cut off. Move back and capture the entire page with a small margin around it."
SIDES = ("top", "bottom", "left", "right")


def _order_corners(pts: np.ndarray) -> np.ndarray:
    """Order 4 points as top-left, top-right, bottom-right, bottom-left."""
    pts = pts.reshape(4, 2).astype(np.float32)
    s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]])


def find_quad(gray: np.ndarray, t: Thresholds):
    h, w = gray.shape
    blurred = cv2.GaussianBlur(stretch_contrast(gray), (5, 5), 0)
    edges = cv2.Canny(blurred, t.canny_low, t.canny_high)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        area = cv2.contourArea(c) / (w * h)
        if area < t.boundary_small_area:
            break
        approx = cv2.approxPolyDP(c, 0.02 * cv2.arcLength(c, True), True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            return _order_corners(approx), area
    return None, 0.0


def paper_region(bgr: np.ndarray, t: Thresholds) -> dict | None:
    """Largest bright, low-saturation region and the frame edges it touches."""
    h, w = bgr.shape[:2]
    hsv = cv2.cvtColor(cv2.GaussianBlur(bgr, (5, 5), 0), cv2.COLOR_BGR2HSV)
    v = hsv[..., 2]
    otsu, _ = cv2.threshold(v, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    mask = ((v > otsu) & (hsv[..., 1] < t.page_max_saturation)).astype(np.uint8) * 255
    k = np.ones((7, 7), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, k)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask)
    if n <= 1:
        return None
    idx = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    region = (labels == idx).astype(np.uint8)
    area = stats[idx, cv2.CC_STAT_AREA] / (w * h)
    contours, _ = cv2.findContours(region, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    hull_area = cv2.contourArea(cv2.convexHull(max(contours, key=cv2.contourArea)))
    solidity = stats[idx, cv2.CC_STAT_AREA] / hull_area if hull_area else 0.0
    # A side counts as "touched" if >5% of that frame edge is paper.
    contact = {"top": region[0, :].mean(), "bottom": region[-1, :].mean(),
               "left": region[:, 0].mean(), "right": region[:, -1].mean()}
    touched = [s for s in SIDES if contact[s] > 0.05]
    return {"area": float(area), "solidity": float(solidity), "touched_sides": touched}


def check_boundary(bgr: np.ndarray, gray: np.ndarray, t: Thresholds = settings.thresholds) -> CheckResult:
    h, w = gray.shape
    quad, quad_area = find_quad(gray, t)
    details: dict = {"method": None, "quad": None, "coverage": None}

    if quad is not None:
        details.update(method="contour", coverage=round(quad_area, 3),
                       # normalised 0-1 coordinates so the frontend can overlay them
                       quad=[[round(x / w, 4), round(y / h, 4)] for x, y in quad])
        mx, my = w * t.boundary_edge_margin, h * t.boundary_edge_margin
        on_edge = sorted({s for x, y in quad for s, hit in (
            ("left", x <= mx), ("right", x >= w - 1 - mx),
            ("top", y <= my), ("bottom", y >= h - 1 - my)) if hit})
        details["touched_sides"] = on_edge
        if quad_area < t.boundary_min_area:
            return CheckResult(
                "boundary", "warn", quad_area * 100, t.boundary_min_area * 100, "% of frame",
                f"The document only fills {quad_area:.0%} of the photo.",
                "Move closer so the document fills most of the frame (keep all four edges visible).", details)
        if on_edge:
            return CheckResult(
                "boundary", "warn", quad_area * 100, t.boundary_min_area * 100, "% of frame",
                f"Document corners touch the {', '.join(on_edge)} edge of the frame; the page may be clipped.",
                "Leave a small margin around the page when you take the photo.", details)
        return CheckResult(
            "boundary", "pass", quad_area * 100, t.boundary_min_area * 100, "% of frame",
            f"Full document boundary detected (page fills {quad_area:.0%} of the frame).", None, details)

    region = paper_region(bgr, t)
    details["method"] = "paper_region"
    details["paper_region"] = region
    if region is None or region["area"] < t.boundary_min_area or region["solidity"] < t.page_min_solidity:
        return CheckResult(
            "boundary", "inconclusive", None, None, "% of frame",
            "No document edges could be detected. The background may be too similar to the page, or there may be no document.",
            "Place the document on a plain, contrasting surface with all four edges visible.", details)

    touched = region["touched_sides"]
    if 0 < len(touched) < 4:
        return CheckResult(
            "boundary", "fail", region["area"] * 100, None, "% of frame",
            f"Part of the document appears cut off at the {', '.join(touched)} edge of the photo.",
            FIX_CUT, details, code="cut_off")
    if len(touched) == 4:
        return CheckResult(
            "boundary", "inconclusive", region["area"] * 100, None, "% of frame",
            "The page appears to fill the entire frame, so its edges cannot be verified.",
            "If any part of the page is missing, move back so all four edges are visible.", details)
    return CheckResult(
        "boundary", "inconclusive", region["area"] * 100, None, "% of frame",
        "A page-like region was found but its outline could not be traced reliably.",
        "Place the document on a plain, contrasting surface with all four edges visible.", details)
