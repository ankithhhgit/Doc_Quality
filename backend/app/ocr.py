"""Tesseract integration.

The app must keep working when Tesseract is missing: quality checks still run,
and responses clearly say OCR was unavailable.

We call image_to_data (not image_to_string) once: it returns every word with
its confidence (0-100) and position, which gives us both the text and the
*evidence quality* used by the readability and document-presence checks.
"""
from dataclasses import dataclass, field
from functools import lru_cache

import numpy as np
import pytesseract
from PIL import Image

from .config import settings

if settings.tesseract_cmd:
    pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd


@lru_cache(maxsize=1)
def tesseract_status() -> dict:
    """Probe Tesseract once per process (the probe spawns a subprocess)."""
    try:
        version = str(pytesseract.get_tesseract_version())
        langs = pytesseract.get_languages(config="")
    except (pytesseract.TesseractNotFoundError, OSError) as exc:
        return {"available": False, "version": None, "languages": [],
                "osd_available": False, "error": f"Tesseract not found: {exc}"}
    except Exception as exc:  # unexpected tesseract failure: report, don't crash
        return {"available": False, "version": None, "languages": [],
                "osd_available": False, "error": str(exc)}
    return {"available": True, "version": version, "languages": sorted(langs),
            "osd_available": "osd" in langs, "error": None}


@dataclass
class OcrResult:
    available: bool
    text: str = ""
    word_count: int = 0                 # all non-empty tokens
    confident_words: int = 0            # alphabetic, >= 3 letters, conf >= threshold
    mean_confidence: float | None = None  # mean over tokens of >= 2 characters
    error: str | None = None
    words: list = field(default_factory=list, repr=False)  # (text, conf) pairs, internal
    # Internal, for field extraction (KYC layer): one dict per word with its
    # box normalised to 0-1 of the image, plus the OCR line it belongs to.
    # Never returned by the API: it would duplicate (sensitive) OCR text.
    tokens: list = field(default_factory=list, repr=False)
    # Internal: the grayscale image OCR ran on (token boxes refer to it), so the
    # KYC layer can re-read an identifier's crop. Never serialised.
    image: object = field(default=None, repr=False)

    def to_dict(self) -> dict:
        return {k: getattr(self, k) for k in
                ("available", "text", "word_count", "confident_words", "mean_confidence", "error")}


def _prepare(img: Image.Image) -> Image.Image:
    img = img.convert("L")
    m = settings.thresholds.ocr_max_side
    if max(img.size) > m:
        s = m / max(img.size)
        img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    return img


def run_ocr(img: Image.Image, psm: int = 3) -> OcrResult:
    """psm 3 = automatic page layout (default). psm 6 = one uniform text block,
    which does NOT detect rotated text blocks; used for orientation checks."""
    if not tesseract_status()["available"]:
        return OcrResult(False, error="OCR unavailable: Tesseract is not installed on the server.")
    t = settings.thresholds
    prepared = _prepare(img)
    try:
        data = pytesseract.image_to_data(prepared, output_type=pytesseract.Output.DICT,
                                         config=f"--psm {psm}", timeout=t.ocr_timeout_s)
    except RuntimeError:  # pytesseract raises RuntimeError on timeout
        return OcrResult(False, error=f"OCR timed out after {t.ocr_timeout_s}s.")
    except (pytesseract.TesseractError, OSError) as exc:
        return OcrResult(False, error=f"OCR failed: {str(exc)[:200]}")

    lines: dict[tuple, list[str]] = {}
    words, confs, tokens = [], [], []
    pw, ph = prepared.size
    for i, raw in enumerate(data["text"]):
        word = raw.strip()
        conf = float(data["conf"][i])
        if not word or conf < 0:
            continue
        words.append((word, conf))
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        tokens.append({
            "text": word, "conf": conf, "line": key,
            "box": (data["left"][i] / pw, data["top"][i] / ph,
                    data["width"][i] / pw, data["height"][i] / ph),
        })
        lines.setdefault(key, []).append(word)
        if len(word) >= 2:
            confs.append(conf)

    # Rebuild readable text: one line per OCR line, blank line between blocks.
    out, prev_block = [], None
    for (block, _, _), ws in lines.items():
        if prev_block is not None and block != prev_block:
            out.append("")
        out.append(" ".join(ws))
        prev_block = block

    confident = sum(1 for w, c in words
                    if c >= t.ocr_word_min_conf and sum(ch.isalpha() for ch in w) >= 3)
    return OcrResult(
        available=True, text="\n".join(out).strip(), word_count=len(words),
        confident_words=confident,
        mean_confidence=round(float(np.mean(confs)), 1) if confs else None,
        words=words, tokens=tokens, image=prepared,
    )
