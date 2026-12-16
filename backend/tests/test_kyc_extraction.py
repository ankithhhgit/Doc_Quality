"""Field extraction and per-document decisions on hand-built OCR layouts.

Tokens are constructed directly (text, position, confidence), so each field
state can be produced precisely without depending on Tesseract.
"""
import pytest

from app.kyc import reread as RR
from app.kyc.document import evaluate_document
from app.kyc.extract import choose_version, extract_document
from app.kyc.identify import identify
from app.kyc.registry import schemas
from app.ocr import OcrResult


def page(*rows):
    """rows: (y, [(text, x, conf?), ...]) -> (tokens, text). One OCR line per row."""
    tokens, lines = [], []
    for i, (y, words) in enumerate(rows):
        for j, w in enumerate(words):
            text, x = w[0], w[1]
            conf = w[2] if len(w) > 2 else 95.0
            for k, part in enumerate(text.split()):
                tokens.append({"text": part, "conf": conf, "line": (i, j, 0),
                               "box": (x + 0.07 * k, y, 0.012 * len(part), 0.03)})
        lines.append(" ".join(w[0] for w in words))
    return tokens, "\n".join(lines)


def pan_page(number="ABCPE1234F", name="ANANYA RAO SAMPLE", dob="12/05/2005", name_conf=95.0, extra=()):
    rows = [(0.05, [("INCOME TAX DEPARTMENT", 0.05)]),
            (0.15, [("Permanent Account Number Card", 0.3)])]
    if number is not None:
        rows.append((0.20, [(number, 0.3)]))
    rows += [(0.30, [("Name", 0.3)]), (0.34, [(name, 0.3, name_conf)])]
    rows.append((0.42, [("Date of Birth", 0.3)]))
    if dob is not None:
        rows.append((0.46, [(dob, 0.3)]))
    rows += list(extra)
    return page(*rows)


def extract(doc_type, tokens, text):
    return extract_document(schemas()[doc_type], tokens, text, image=None)


# ------------------------------------------------------------- statuses --

def test_complete_pan_all_fields_extracted_and_masked():
    _, fields, _ = extract("PAN", *pan_page())
    assert {k: f.status for k, f in fields.items()} == {
        "pan_number": "extracted", "name": "extracted", "dob": "extracted", "father_name": "missing"}
    assert fields["pan_number"].normalised == "XXXXX1234X"
    assert fields["pan_number"].value == "XXXXX1234X"            # raw value masked too
    assert fields["pan_number"].fingerprint and fields["pan_number"].box
    assert fields["dob"].normalised == "2005-05-12"
    assert "ABCPE1234F" not in str(fields["pan_number"].to_dict())


def test_missing_field():
    tokens, text = page((0.05, [("INCOME TAX DEPARTMENT", 0.05)]), (0.2, [("ABCPE1234F", 0.3)]))
    _, fields, _ = extract("PAN", tokens, text)
    assert fields["dob"].status == "missing"


def test_label_without_value_is_unreadable():
    _, fields, _ = extract("PAN", *pan_page(dob=None))
    assert fields["dob"].status == "unreadable"
    assert "label is present" in fields["dob"].explanation


def test_partial_identifier_is_reported_not_reconstructed():
    _, fields, _ = extract("PAN", *pan_page(number="ABCPE1"))
    f = fields["pan_number"]
    assert f.status == "unreadable" and f.facts["partial"] is True
    assert f.normalised is None and "not reconstructed" in f.explanation
    assert "ABCPE1" not in str(f.to_dict())                       # even the fragment is masked


def test_low_confidence_field():
    _, fields, _ = extract("PAN", *pan_page(name_conf=40.0))
    f = fields["name"]
    assert f.status == "low_confidence" and f.review_required


def test_two_different_identifiers_are_ambiguous():
    tokens, text = pan_page(extra=[(0.9, [("ABCPE9999F", 0.3)])])
    _, fields, _ = extract("PAN", tokens, text)
    f = fields["pan_number"]
    assert f.status == "ambiguous" and f.review_required and f.normalised is None


def test_invalid_date_and_invalid_pan_holder_type():
    _, fields, _ = extract("PAN", *pan_page(dob="31/02/2005", number="ABCXE1234F"))
    assert fields["dob"].status == "invalid_format"
    assert fields["pan_number"].status == "invalid_format"
    assert "holder-type" in fields["pan_number"].explanation


def test_column_layout_values_below_their_own_label():
    tokens, text = page(
        (0.05, [("INDIAN UNION DRIVING LICENCE", 0.05)]),
        (0.15, [("DL No.", 0.2)]), (0.19, [("KA01 20230012345", 0.2)]),
        (0.25, [("Name", 0.2)]), (0.29, [("ANANYA RAO SAMPLE", 0.2)]),
        (0.35, [("Date of Birth", 0.2), ("Valid Till", 0.5), ("Issue Date", 0.75)]),
        (0.39, [("12/05/2005", 0.2), ("11/05/2045", 0.5), ("15/06/2023", 0.75)]))
    _, f, _ = extract("DRIVING_LICENCE", tokens, text)
    assert f["dob"].normalised == "2005-05-12"
    assert f["valid_till"].normalised == "2045-05-11"
    assert f["issue_date"].normalised == "2023-06-15"
    assert f["dl_number"].status == "extracted"


# ------------------------------------------------- identification & versions --

def test_form60_is_not_mistaken_for_pan():
    text = ("FORM NO. 60\nForm for declaration to be filed by an individual who does\n"
            "not have a permanent account number (PAN)")
    assert identify(text)["document_type"] == "FORM_60"


def test_unrelated_text_is_unidentified():
    r = identify("Dear Ms Example, thank you for your letter.")
    assert r["document_type"] is None and r["confidence"] == "none"


def test_identification_evidence_never_echoes_an_identifier():
    r = identify("Unique Identification Authority of India\n9876 5432 1018")
    assert r["document_type"] == "AADHAAR"
    assert "9876 5432" not in str(r)


def test_voter_version_tolerates_ocr_zero_for_o():
    assert choose_version(schemas()["VOTER_ID"], "Age as 0n 01.01.2024:").id == "age_version"
    assert choose_version(schemas()["VOTER_ID"], "Date of Birth: 12/05/2005").id == "dob_version"


# ------------------------------------------------------------- re-reads --

def _pan_field(monkeypatch, number, rereads):
    monkeypatch.setattr(RR, "reread", lambda image, box: rereads)
    _, fields, _ = extract_document(schemas()["PAN"], *pan_page(number=number), image=object())
    return fields["pan_number"]


def test_reread_disagreement_makes_identifier_ambiguous(monkeypatch):
    f = _pan_field(monkeypatch, "ABCPE1234F", ["ABCPE1234F", "ABCPE1284F", "ABCPE1234F"])
    assert f.status == "ambiguous" and "disagree" in f.explanation


def test_coerced_reread_is_not_evidence_of_disagreement(monkeypatch):
    # 'Q' in a digit slot would coerce to '0': our guess, not something the engine read.
    f = _pan_field(monkeypatch, "ABCPE1234F", ["ABCPE1234F", "ABCPEQ234F"])
    assert f.status == "extracted"


def test_known_confusable_letter_goes_to_review(monkeypatch):
    f = _pan_field(monkeypatch, "BORPM5678K", ["BORPM5678K"] * 4)
    assert f.status == "low_confidence" and f.review_required
    assert "could be 'Q'" in f.explanation


def test_reread_that_reads_q_resolves_to_ambiguous(monkeypatch):
    f = _pan_field(monkeypatch, "BORPM5678K", ["BORPM5678K", "BQRPM5678K"])
    assert f.status == "ambiguous"


# ------------------------------------------------- per-document decisions --

def _inspection(decision="ACCEPTED", codes=()):
    return {"decision": decision, "summary": "s", "warnings": [],
            "reasons": [{"code": c, "fix": "Retake the photo."} for c in codes]}


def _ocr(tokens, text):
    return OcrResult(available=True, text=text, tokens=tokens, image=None)


def test_document_complete():
    r = evaluate_document(_inspection(), _ocr(*pan_page()))
    assert r["status"] == "DOCUMENT_COMPLETE"
    assert r["completeness"]["status"] == "COMPLETE" and r["field_validation"]["status"] == "PASSED"


def test_quality_pass_never_implies_completeness():
    r = evaluate_document(_inspection("ACCEPTED"), _ocr(*pan_page(number="ABCPE1")))
    assert r["quality"]["decision"] == "ACCEPTED"
    assert r["status"] == "EXTRACTION_INCOMPLETE"
    assert r["completeness"]["unreadable"][0]["field"] == "pan_number"
    assert "Upload a new photo" in r["next_action"]


def test_quality_failure_stops_extraction():
    r = evaluate_document(_inspection("REJECTED", ["blurry"]), _ocr(*pan_page()))
    assert r["status"] == "QUALITY_FAILED" and r["fields"] == {}


def test_not_a_document():
    r = evaluate_document(_inspection("REJECTED", ["not_a_document"]), _ocr([], ""))
    assert r["status"] == "DOCUMENT_UNIDENTIFIED"


def test_ocr_unavailable_routes_to_review():
    r = evaluate_document(_inspection(), OcrResult(available=False, error="OCR unavailable: x"))
    assert r["status"] == "NEEDS_REVIEW" and r["review_reasons"] == ["ocr_unavailable"]


def test_invalid_required_field_fails_validation():
    r = evaluate_document(_inspection(), _ocr(*pan_page(number="ABCXE1234F")))
    assert r["status"] == "VALIDATION_FAILED"


@pytest.mark.parametrize("conf", [40.0])
def test_low_confidence_required_field_needs_review(conf):
    r = evaluate_document(_inspection(), _ocr(*pan_page(name_conf=conf)))
    assert r["status"] == "NEEDS_REVIEW"
    assert r["field_validation"]["review"][0]["field"] == "name"
