"""Readability: do the letter-like marks we *see* turn into words OCR can *read*?

Pixel evidence (resolution check): number of letter-shaped components.
OCR evidence: words read with >= 60% confidence, and the mean confidence.

  many marks + few confident words  -> text present but unreadable (fail)
  few marks                         -> little text; NOT a failure
  OCR unavailable                   -> inconclusive (never reject on missing tooling)
"""
from ..config import Thresholds, settings
from ..ocr import OcrResult
from .base import CheckResult

FIX_UNREADABLE = ("The text could not be read clearly. Retake the photo closer to the document, "
                  "in good light, holding the phone steady.")


def check_readability(resolution: CheckResult, ocr: OcrResult,
                      t: Thresholds = settings.thresholds) -> CheckResult:
    marks = resolution.details.get("char_components", 0)
    words, conf = ocr.confident_words, ocr.mean_confidence
    details = {"letter_like_marks": marks, "ocr_confident_words": words,
               "ocr_mean_confidence": conf, "ocr_word_count": ocr.word_count}

    if not ocr.available:
        return CheckResult("readability", "inconclusive", None, None, "confident words",
                           f"Readability could not be verified: {ocr.error}", None, details)

    if resolution.details.get("text_detected") and marks >= t.readable_text_components:
        if words < t.readable_min_words or (conf is not None and conf < t.readable_min_mean_conf):
            return CheckResult(
                "readability", "fail", words, t.readable_min_words, "confident words",
                f"Text is visible but could not be read: only {words} words recognised confidently "
                f"from ~{marks} letter-like marks (mean OCR confidence {conf or 0:.0f}%).",
                FIX_UNREADABLE, details, code="unreadable")
        if conf is not None and conf < t.readable_warn_mean_conf:
            return CheckResult("readability", "warn", words, t.readable_min_words, "confident words",
                               f"Text is readable but OCR confidence is moderate ({conf:.0f}%).",
                               "A sharper, better-lit photo would improve text extraction.", details)
        return CheckResult("readability", "pass", words, t.readable_min_words, "confident words",
                           f"Text is readable ({words} words recognised confidently, "
                           f"mean confidence {conf:.0f}%).", None, details)

    if words > 0:
        return CheckResult("readability", "pass", words, None, "confident words",
                           f"Document has little text; what is there reads clearly ({words} words).",
                           None, details)
    return CheckResult("readability", "inconclusive", words, None, "confident words",
                       "Little or no text found, so readability was not assessed "
                       "(this alone is not a reason to reject).", None, details)
