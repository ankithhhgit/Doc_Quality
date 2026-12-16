"""Image decoding and size normalisation helpers."""
import io

import cv2
import numpy as np
from PIL import Image


def pil_from_bytes(data: bytes) -> Image.Image:
    img = Image.open(io.BytesIO(data))
    img.load()
    return img


def pil_to_bgr(img: Image.Image) -> np.ndarray:
    """Any Pillow mode (RGBA, palette, 16-bit grey...) -> 8-bit BGR for OpenCV."""
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    arr = np.asarray(img)
    if arr.ndim == 2:
        return cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
    return cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)


def resize_max_side(img: np.ndarray, max_side: int) -> tuple[np.ndarray, float]:
    """Downscale so the longest side is <= max_side. Never upscales.

    Returns the image and the scale factor applied (<= 1.0).
    INTER_AREA averages source pixels, the correct filter for shrinking.
    """
    h, w = img.shape[:2]
    scale = min(1.0, max_side / max(h, w))
    if scale == 1.0:
        return img, 1.0
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    return cv2.resize(img, size, interpolation=cv2.INTER_AREA), scale


def stretch_contrast(gray: np.ndarray, lo_pct=1, hi_pct=99) -> np.ndarray:
    """Map the 1st..99th percentile to 0..255.

    Used so that a *dark* image is not also mis-measured as *blurry* or
    edge-less: darkness compresses intensity differences, which would otherwise
    shrink Laplacian and Canny responses.
    """
    lo, hi = np.percentile(gray, (lo_pct, hi_pct))
    if hi - lo < 1:
        return gray.copy()
    out = (gray.astype(np.float32) - lo) * (255.0 / (hi - lo))
    return np.clip(out, 0, 255).astype(np.uint8)
