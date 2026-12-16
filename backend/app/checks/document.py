"""Document presence: is there a document in this photo at all?

No single signal is reliable (a blank page has no text; a poster has text but
no page outline), so we add up independent evidence:

  Geometry  +2  page outline found (4-corner contour), or a page-shaped
                region running off the frame (cut-off page)
            +1  a bright paper-like region fills the whole frame
  Text      +2  >= 10 words read confidently (+1 for >= 3)
            +1  enough letter-like marks (text visible even if OCR fails);
                50 on a detected page, 100 without one

  score >= 2  -> document present
  score == 1  -> "could not be verified as a document"
  score == 0  -> "does not appear to contain a document"
If a quality problem (dark/blurry) could be hiding the evidence, we never claim
"not a document"; we say it could not be verified.
"""
from ..config import Thresholds, settings
from ..ocr import OcrResult
from .base import CheckResult


def check_document_presence(boundary: CheckResult, resolution: CheckResult, ocr: OcrResult,
                            quality_hides_evidence: bool,
                            t: Thresholds = settings.thresholds) -> CheckResult:
    evidence: list[str] = []
    score = 0

    region = boundary.details.get("paper_region") or {}
    if boundary.details.get("method") == "contour":
        score += 2
        evidence.append("page outline detected (+2)")
    elif boundary.code == "cut_off":
        score += 2
        evidence.append("page-shaped region running off the frame (+2)")
    elif len(region.get("touched_sides", [])) == 4 and region.get("area", 0) > 0.6:
        score += 1
        evidence.append("bright paper-like region fills the frame (+1)")

    words = ocr.confident_words if ocr.available else 0
    if words >= t.doc_strong_words:
        score += 2
        evidence.append(f"{words} words read by OCR (+2)")
    elif words >= t.doc_some_words:
        score += 1
        evidence.append(f"{words} words read by OCR (+1)")

    marks = resolution.details.get("char_components", 0)
    if resolution.details.get("text_detected"):
        score += 1
        evidence.append(f"{marks} letter-like marks (+1)")

    details = {"evidence_score": score, "evidence": evidence, "ocr_available": ocr.available}
    unit = "evidence points"
    if score >= t.doc_present_score:
        return CheckResult("document", "pass", score, t.doc_present_score, unit,
                           f"Document detected ({'; '.join(evidence)}).", None, details)
    if score == 1 or quality_hides_evidence or not ocr.available:
        why = "; ".join(evidence) if evidence else "no page outline or readable text found"
        return CheckResult(
            "document", "fail", score, t.doc_present_score, unit,
            f"The image could not be verified as a document ({why}).",
            "Make sure the whole document is in the photo, on a plain contrasting surface, "
            "in good light.", details, code="document_unverified")
    return CheckResult(
        "document", "fail", score, t.doc_present_score, unit,
        "The image does not appear to contain a document (no page outline and no readable text).",
        "Please photograph the requested document.", details, code="not_a_document")
