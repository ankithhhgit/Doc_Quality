"""Per-document decisions, kept separate from the image-quality decision.

    A. image quality       (existing pipeline: ACCEPTED / REJECTED ...)
    B. completeness        are all required fields present and readable?
    C. field validation    do the values pass their format / plausibility rules?
    -> one document status with an explanation and the next action:

    QUALITY_FAILED        photo rejected by the quality gate -> retake
    DOCUMENT_UNIDENTIFIED not a supported document -> upload the right one / review
    EXTRACTION_INCOMPLETE a required field is missing or unreadable -> re-upload
    VALIDATION_FAILED     a required value fails its format rule -> check document
    NEEDS_REVIEW          present but uncertain (low confidence, ambiguous, OCR fix)
    DOCUMENT_COMPLETE     everything required is present, readable and well-formed

Image quality passing NEVER implies completeness: a sharp photo of a PAN card
with the number cut off is QUALITY ACCEPTED but EXTRACTION_INCOMPLETE.
"""
from .extract import INCOMPLETE_STATUSES, OK, REVIEW_STATUSES, extract_document
from .identify import identify
from .registry import schemas

STATUSES = ("QUALITY_FAILED", "DOCUMENT_UNIDENTIFIED", "EXTRACTION_INCOMPLETE",
            "VALIDATION_FAILED", "NEEDS_REVIEW", "DOCUMENT_COMPLETE")
NOT_A_DOC = {"not_a_document", "document_unverified"}
# One OCR fix forced by the format (an 'O' where only a digit is allowed) is
# accepted and shown; more than one on the same identifier goes to a human.
MAX_FORCED_FIXES = 1


def _req_label(schema, req) -> str:
    names = req if isinstance(req, tuple) else (req,)
    return " or ".join(schema.fields[n].label for n in names)


def evaluate_document(inspection: dict, ocr) -> dict:
    """inspection = existing pipeline result; ocr = its OcrResult (with tokens)."""
    quality = {
        "decision": inspection["decision"],
        "summary": inspection["summary"],
        "reasons": inspection["reasons"],
        "warnings": inspection.get("warnings", []),
    }
    out = {"quality": quality, "document_type": None, "document_name": None, "version": None,
           "identification": None, "fields": {}, "checks": {},
           "completeness": {"status": "NOT_EVALUATED", "missing": [], "unreadable": []},
           "field_validation": {"status": "NOT_EVALUATED", "failed": [], "review": []}}

    if not ocr.available:
        return {**out, "status": "NEEDS_REVIEW", "review_reasons": ["ocr_unavailable"],
                "explanation": f"Text could not be read ({ocr.error}). Image quality was checked, but "
                               "the document's contents were not.",
                "next_action": "Manual review, or re-process once OCR is available."}

    text = ocr.text or ""
    ident = identify(text)
    out["identification"] = ident
    doc_type = ident["document_type"]

    if quality["decision"] == "REJECTED":
        codes = {r["code"] for r in quality["reasons"]}
        if codes and codes <= NOT_A_DOC and not doc_type:
            return {**out, "status": "DOCUMENT_UNIDENTIFIED",
                    "explanation": "This does not look like a document: " + quality["summary"],
                    "next_action": "Upload a photo of one of the required documents."}
        hint = f" It looks like a {schemas()[doc_type].name}." if doc_type else ""
        out["document_type"] = doc_type
        out["document_name"] = schemas()[doc_type].name if doc_type else None
        return {**out, "status": "QUALITY_FAILED",
                "explanation": "The photo failed the image-quality check, so its text is not trusted: "
                               + quality["summary"] + hint,
                "next_action": quality["reasons"][0]["fix"] if quality["reasons"] else "Retake the photo."}

    if not doc_type:
        return {**out, "status": "DOCUMENT_UNIDENTIFIED", "explanation": ident["explanation"],
                "next_action": "Upload one of the supported documents, or send this one for manual review."}

    schema = schemas()[doc_type]
    version, fields, extra = extract_document(schema, ocr.tokens, text, ocr.image)
    out.update(document_type=doc_type, document_name=schema.name,
               version={"id": version.id, "label": version.label},
               fields={k: f.to_dict() for k, f in fields.items()}, checks=extra)

    # ---- B. completeness (required fields; a tuple means any one of them) ----
    missing, unreadable, review, failed = [], [], [], []
    for req in version.required:
        names = req if isinstance(req, tuple) else (req,)
        states = [fields[n].status for n in names]
        label = _req_label(schema, req)
        if any(s not in INCOMPLETE_STATUSES for s in states):
            best = next(fields[n] for n in names if fields[n].status not in INCOMPLETE_STATUSES)
            if best.status in REVIEW_STATUSES:
                review.append({"field": best.name, "label": best.label, "status": best.status, "message": best.explanation})
            elif best.status == "invalid_format":
                failed.append({"field": best.name, "label": best.label, "message": best.explanation})
            continue
        entry = {"field": names[0], "label": label,
                 "message": " / ".join(fields[n].explanation for n in names)}
        (unreadable if "unreadable" in states else missing).append(entry)

    for name in version.optional:
        f = fields.get(name)
        if f and f.status in REVIEW_STATUSES | {"invalid_format"}:
            review.append({"field": name, "label": f.label, "status": f.status, "message": f.explanation})
    for f in fields.values():
        if f.status == OK and f.sensitive and not f.facts.get("fix_confirmed") \
                and len(f.corrections) > MAX_FORCED_FIXES:
            review.append({"field": f.name, "label": f.label, "status": "ocr_correction",
                           "message": "Identifier needed an OCR character fix: " + "; ".join(f.corrections)})
    if extra.get("mrz", {}).get("agrees_with_visual_fields") is False:
        review.append({"field": "mrz", "label": "MRZ", "status": "mismatch", "message": extra["mrz"]["message"]})

    complete = not missing and not unreadable
    out["completeness"] = {
        "status": "COMPLETE" if complete else "INCOMPLETE", "missing": missing, "unreadable": unreadable,
        "required": [_req_label(schema, r) for r in version.required],
    }
    out["field_validation"] = {"status": "FAILED" if failed else ("REVIEW" if review else "PASSED"),
                               "failed": failed, "review": review}
    if ident["confidence"] == "medium":
        review.append({"field": None, "label": "Document type", "status": "low_confidence",
                       "message": ident["explanation"]})

    if not complete:
        names = ", ".join(x["label"] for x in missing + unreadable)
        return {**out, "status": "EXTRACTION_INCOMPLETE",
                "explanation": f"The photo passed the quality check, but required information could not be "
                               f"read from this {schema.name}: {names}.",
                "next_action": f"Upload a new photo of the whole {schema.name} with {names} clearly visible."}
    if failed:
        return {**out, "status": "VALIDATION_FAILED",
                "explanation": "; ".join(f"{x['label']}: {x['message']}" for x in failed),
                "next_action": f"Check that this is a genuine, current {schema.name} and upload a clearer photo; "
                               "otherwise send for manual review."}
    if review:
        return {**out, "status": "NEEDS_REVIEW",
                "explanation": "All required fields were found, but some need a human check: "
                               + "; ".join(f"{x['label']} ({x['status'].replace('_', ' ')})" for x in review) + ".",
                "next_action": "A reviewer should compare the highlighted fields with the image."}
    return {**out, "status": "DOCUMENT_COMPLETE",
            "explanation": f"All required fields of the {version.label} were read and passed their format checks.",
            "next_action": None}
