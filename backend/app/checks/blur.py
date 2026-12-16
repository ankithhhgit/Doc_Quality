"""Blur detection with the variance of the Laplacian.

The Laplacian is a second-derivative filter: it responds strongly where
intensity changes abruptly (sharp edges) and weakly on smooth gradients.
Blurring spreads edges out, so the Laplacian's response, and its *variance*
across the image, drops.

Two refinements:
  * Tiles: a sharp page with only a few words is mostly blank paper, so the
    *global* variance is low even though the words are crisp. We score only the
    sharpest tiles that actually contain content.
  * Direction: the Laplacian is d2/dx2 + d2/dy2. Motion blur destroys detail
    only along the direction of movement; the other direction stays sharp and
    hides the problem in the sum. We measure the second derivative in four
    directions and compare the weakest with the strongest.
"""
import cv2
import numpy as np

from ..config import Thresholds, settings
from ..imaging import stretch_contrast
from .base import CheckResult

# 1-D second-derivative kernels at 0, 45, 90 and 135 degrees.
_DIR_KERNELS = {
    0: np.array([[1, -2, 1]], np.float32),
    90: np.array([[1], [-2], [1]], np.float32),
    45: np.array([[1, 0, 0], [0, -2, 0], [0, 0, 1]], np.float32),
    135: np.array([[0, 0, 1], [0, -2, 0], [1, 0, 0]], np.float32),
}
FIX_BLUR = "Image is blurry. Hold your phone steady, tap the document to focus, and retake."


def measure_sharpness(gray: np.ndarray, t: Thresholds) -> dict:
    g = stretch_contrast(gray)          # darkness must not look like blur
    lap = cv2.Laplacian(g, cv2.CV_64F, ksize=3)
    h, w = g.shape
    n = t.blur_grid
    tile_vars = []
    for i in range(n):
        for j in range(n):
            ys, ye = i * h // n, (i + 1) * h // n
            xs, xe = j * w // n, (j + 1) * w // n
            if g[ys:ye, xs:xe].std() >= t.blur_min_tile_std:
                tile_vars.append(lap[ys:ye, xs:xe].var())
    tile_vars.sort(reverse=True)
    k = max(1, int(len(tile_vars) * t.blur_top_fraction)) if tile_vars else 0

    gf = g.astype(np.float32)
    dir_var = {a: float(cv2.filter2D(gf, cv2.CV_32F, kern).var()) for a, kern in _DIR_KERNELS.items()}
    strongest = max(dir_var.values())
    return {
        "global_laplacian_var": round(float(lap.var()), 1),
        "content_tiles": len(tile_vars),
        "focus_score": float(np.mean(tile_vars[:k])) if k else None,
        "directional_ratio": round(min(dir_var.values()) / strongest, 3) if strongest > 0 else None,
        "blur_direction_deg": min(dir_var, key=dir_var.get),
    }


def check_blur(gray: np.ndarray, t: Thresholds = settings.thresholds) -> CheckResult:
    m = measure_sharpness(gray, t)
    score, ratio = m["focus_score"], m["directional_ratio"]
    unit = "Laplacian variance"
    if score is None:
        return CheckResult("blur", "inconclusive", None, t.blur_fail, unit,
                           "No detailed content found to measure sharpness.", None, m)
    if score < t.blur_fail:
        return CheckResult("blur", "fail", score, t.blur_fail, unit,
                           f"Image is blurry (sharpness {score:.0f}, minimum {t.blur_fail:.0f}).",
                           FIX_BLUR, m, code="blurry")
    if ratio is not None and ratio < t.motion_ratio_fail:
        # Report the metric that failed (the ratio), not the Laplacian score that passed.
        return CheckResult("blur", "fail", ratio, t.motion_ratio_fail, "directional sharpness ratio (0-1)",
                           f"Motion blur detected: detail is smeared in one direction "
                           f"(directional sharpness ratio {ratio:.2f}, minimum {t.motion_ratio_fail}).",
                           "Image is blurry from camera movement. Hold your phone steady "
                           "(rest your elbows on the table) and retake.", m, code="motion_blur")
    if score < t.blur_warn:
        return CheckResult("blur", "warn", score, t.blur_warn, unit,
                           f"Image is slightly soft (sharpness {score:.0f}).",
                           "For best results, hold the phone steady and let it focus.", m)
    return CheckResult("blur", "pass", score, t.blur_fail, unit,
                       f"Image is sharp (sharpness {score:.0f}).", None, m)
