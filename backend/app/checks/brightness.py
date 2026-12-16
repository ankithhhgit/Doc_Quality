"""Brightness: mean intensity plus the shape of the distribution.

The mean alone is misleading: a well-lit white page on a dark desk has a low
mean because of the desk. The 95th percentile approximates the brightest large
surface (usually the paper), so we judge "is the *paper* lit?" with p95 and
"is the *whole frame* dark?" with the mean.
"""
import numpy as np

from ..config import Thresholds, settings
from .base import CheckResult

FIX_DARK = "The image is too dark. Move to a brighter location or turn on more light, and avoid casting a shadow over the page."


def check_brightness(gray: np.ndarray, t: Thresholds = settings.thresholds) -> CheckResult:
    p1, p5, p50, p95, p99 = np.percentile(gray, (1, 5, 50, 95, 99))
    mean = float(gray.mean())
    details = {
        "mean": round(mean, 1),
        "p5": float(p5), "median": float(p50), "p95": float(p95),
        "dark_pixel_fraction": round(float((gray < 50).mean()), 3),
        "bright_pixel_fraction": round(float((gray > 240).mean()), 3),
        "dynamic_range": float(p99 - p1),
    }

    if p95 < t.bright_p95_fail or mean < t.bright_mean_fail:
        return CheckResult(
            "brightness", "fail", mean, t.bright_mean_fail, "mean intensity (0-255)",
            f"Image is too dark (mean brightness {mean:.0f}/255; brightest areas only {p95:.0f}/255).",
            FIX_DARK, details, code="too_dark")
    if p95 < t.bright_p95_warn or mean < t.bright_mean_warn:
        return CheckResult(
            "brightness", "warn", mean, t.bright_mean_warn, "mean intensity (0-255)",
            f"Image is dim (mean brightness {mean:.0f}/255).",
            "More light would improve text recognition.", details)
    if mean > t.bright_washed_mean and p1 > t.bright_washed_p1:
        return CheckResult(
            "brightness", "warn", mean, t.bright_washed_mean, "mean intensity (0-255)",
            f"Image looks washed out (mean brightness {mean:.0f}/255, very little dark content).",
            "Reduce direct light or move away from the light source.", details)
    return CheckResult("brightness", "pass", mean, t.bright_mean_fail, "mean intensity (0-255)",
                       f"Lighting is good (mean brightness {mean:.0f}/255).", None, details)
