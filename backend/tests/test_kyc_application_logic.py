"""Cross-document consistency, workflow requirements and the application report,
on document records built directly (no images), so every rule is tested exactly."""
import pytest

from app.kyc.applications import build_report
from app.kyc.consistency import compare_addresses, compare_dates, compare_names
from app.kyc.masking import fingerprint, mask_text
from app.kyc.registry import workflows
from app.kyc.workflow import evaluate_requirements

ADDR = "FLAT 4B, TEST RESIDENCY, 12 EXAMPLE ROAD, BENGALURU, KARNATAKA 560038"


# ------------------------------------------------------------ comparisons --

@pytest.mark.parametrize("a,b,expected", [
    ("ANANYA RAO SAMPLE", "ANANYA RAO SAMPLE", "match"),
    ("ANANYA RAO SAMPLE", "SAMPLE ANANYA RAO", "match"),
    ("ANANYA R SAMPLE", "ANANYA RAO SAMPLE", "minor_variation"),        # initial
    ("ANANYA SAMPLE", "ANANYA RAO SAMPLE", "minor_variation"),          # missing middle name
    ("MOHAMMAD IQBAL TEST", "MOHAMMED IQBAL TEST", "minor_variation"),   # transliteration
    ("ANANYA RAO SAMPLE", "ROHAN MEHTA TESTCASE", "mismatch"),
])
def test_name_comparison(a, b, expected):
    assert compare_names(a, b)[0] == expected


def test_date_comparison():
    dob = lambda v: {"kind": "dob", "value": v}
    assert compare_dates(dob("2005-05-12"), dob("2005-05-12"))[0] == "match"
    assert compare_dates(dob("2005-05-12"), dob("2004-05-12"))[0] == "mismatch"
    assert compare_dates(dob("2005-05-12"), {"kind": "yob", "value": "2005"})[0] == "match"
    assert compare_dates(dob("2005-05-12"), {"kind": "age", "value": "19"})[0] == "not_comparable"


def test_address_comparison():
    assert compare_addresses(ADDR, ADDR)[0] == "match"
    assert compare_addresses(ADDR, "HOUSE 9, OTHER LANE, BENGALURU 560038")[0] == "minor_variation"
    assert compare_addresses(ADDR, "HOUSE 22, SAMPLE NAGAR, PUNE 411038")[0] == "different"


# --------------------------------------------------------- record builder --

_n = [0]


def doc(doc_type, status="DOCUMENT_COMPLETE", version="v", sha=None, **fields):
    """fields: name=value | name=(value, {facts}). Identifiers get fingerprints."""
    _n[0] += 1
    compare = {"name": "name", "dob": "dob", "father_name": "father_name", "address": "address"}
    ids = {"pan_number", "dl_number", "passport_number", "aadhaar_number", "epic_number"}
    out = {}
    for k, v in fields.items():
        value, facts = (v if isinstance(v, tuple) else (v, {}))
        shown = mask_text(value) if k in ids else value          # real records hold masked identifiers
        out[k] = {"name": k, "label": k, "status": "extracted", "normalised": shown, "facts": facts,
                  "compare_as": compare.get(k), "sensitive": k in ids,
                  "fingerprint": fingerprint(doc_type, value) if k in ids else None}
    return {
        "id": f"DOC-{_n[0]}", "filename": f"{doc_type.lower()}_{_n[0]}.jpg", "sha256": sha or f"sha{_n[0]}",
        "image_id": "0" * 32, "inspection": {"decision": "ACCEPTED"},
        "kyc": {"status": status, "document_type": doc_type, "document_name": doc_type.title(),
                "version": {"id": version}, "fields": out, "explanation": f"{status} explanation",
                "next_action": "Upload a new photo.",
                "completeness": {"status": "INCOMPLETE" if status == "EXTRACTION_INCOMPLETE" else "COMPLETE"},
                "field_validation": {"status": "PASSED"}},
    }


def pan(**kw):
    base = dict(pan_number=("ABCPE1234F", {"holder_type": "P"}), name="ANANYA RAO SAMPLE",
                dob="2005-05-12", father_name="VIKRAM RAO SAMPLE")
    return doc("PAN", **{**base, **kw})


def dl(**kw):
    base = dict(dl_number="KA0120230012345", name="ANANYA RAO SAMPLE", dob="2005-05-12",
                valid_till=("2045-05-11", {"expired": False}), address=ADDR)
    return doc("DRIVING_LICENCE", **{**base, **kw})


def report(*docs):
    return build_report({"id": "APP-TEST", "workflow_id": "individual_bank_account", "reference": None,
                         "created_at": 0, "updated_at": 0, "documents": list(docs)})


WF = workflows()["individual_bank_account"]


def req(r, rid):
    return next(x for x in r["requirements"] if x["id"] == rid)


# ------------------------------------------------------------ workflow --

def test_empty_application_is_incomplete_and_lists_alternatives():
    r = report()
    assert r["status"] == "INCOMPLETE"
    ovd = req(r, "identity_and_address")
    names = {a["type"]: a["supported"] for a in ovd["alternatives"]}
    assert names["PASSPORT"] and names["DRIVING_LICENCE"] and not names["NREGA_JOB_CARD"]
    assert "not yet supported" in ovd["explanation"]


def test_pan_and_dl_ready_but_never_approved():
    r = report(pan(), dl())
    assert r["status"] == "READY_FOR_VERIFICATION"
    assert r["decisions"]["verification"]["status"] == "NOT_STARTED"
    assert "NOT KYC approval" in r["explanation"]
    assert "APPROVED" not in str(r)


def test_form60_is_an_alternative_to_pan():
    f60 = doc("FORM_60", name="ANANYA RAO SAMPLE", dob="2005-05-12", address=ADDR)
    r = report(f60, dl())
    assert req(r, "pan_or_form60")["satisfied_by"] == "FORM_60"
    assert r["status"] == "READY_FOR_VERIFICATION"


def test_passport_without_address_page_needs_the_last_page():
    pp = doc("PASSPORT", version="data_page", passport_number="Z1234567", name="ANANYA RAO SAMPLE",
             dob="2005-05-12", expiry_date=("2033-01-09", {"expired": False}))
    r = report(pan(), pp)
    assert req(r, "identity_and_address")["status"] == "missing_fields"
    assert "last page" in req(r, "identity_and_address")["explanation"]
    addr = doc("PASSPORT", version="address_page", address=ADDR)
    assert report(pan(), pp, addr)["status"] == "READY_FOR_VERIFICATION"


def test_aadhaar_front_and_back_combine():
    front = doc("AADHAAR", version="card_front", aadhaar_number=("XXXXXXXX4821", {"masked": True}),
                name="ANANYA RAO SAMPLE", dob="2005-05-12")
    back = doc("AADHAAR", version="card_back", aadhaar_number=("XXXXXXXX4821", {"masked": True}), address=ADDR)
    assert req(report(pan(), front), "identity_and_address")["status"] == "missing_fields"
    r = report(pan(), front, back)
    assert r["status"] == "READY_FOR_VERIFICATION" and not r["notes"]       # parts, not duplicates


def test_eligibility_rules_live_in_the_workflow():
    expired = dl(valid_till=("2020-01-01", {"expired": True}))
    r = report(pan(), expired)
    assert req(r, "identity_and_address")["status"] == "ineligible" and r["status"] == "VALIDATION_FAILED"

    unmasked = doc("AADHAAR", version="letter", aadhaar_number=("987654321018", {"masked": False}),
                   name="ANANYA RAO SAMPLE", dob="2005-05-12", address=ADDR)
    r = report(pan(), unmasked)
    assert r["status"] == "VALIDATION_FAILED" and "redact" in req(r, "identity_and_address")["explanation"]

    company = pan(pan_number=("ABCCE1234F", {"holder_type": "C", "holder_type_name": "company"}))
    assert req(report(company, dl()), "pan_or_form60")["status"] == "ineligible"


def test_better_alternative_wins():
    expired = doc("PASSPORT", version="data_page", passport_number="Y7654321", name="ANANYA RAO SAMPLE",
                  expiry_date=("2020-01-01", {"expired": True}), address=ADDR)
    r = report(pan(), expired, dl())
    assert req(r, "identity_and_address")["satisfied_by"] == "DRIVING_LICENCE"
    assert r["status"] == "READY_FOR_VERIFICATION"


def test_incomplete_document_requires_action():
    r = report(pan(status="EXTRACTION_INCOMPLETE"), dl())
    assert r["status"] == "ACTION_REQUIRED"
    assert any(a["kind"] == "replace" for a in r["next_actions"])


def test_unidentified_upload_requires_action():
    junk = doc("PAN", status="DOCUMENT_UNIDENTIFIED")
    junk["kyc"]["document_type"] = None
    assert report(pan(), dl(), junk)["status"] == "ACTION_REQUIRED"


# --------------------------------------------- consistency in the report --

def test_dob_conflict_routes_to_review_with_both_values():
    r = report(pan(), dl(dob="2004-05-12"))
    assert r["status"] == "NEEDS_REVIEW"
    c = next(x for x in r["consistency"] if x["field"] == "dob")
    assert c["result"] == "mismatch" and {d["value"] for d in c["documents"]} == {"2005-05-12", "2004-05-12"}
    assert r["decisions"]["human_review"]["required"]


def test_minor_name_variation_does_not_block():
    r = report(pan(name="ANANYA R SAMPLE"), dl())
    assert r["status"] == "READY_FOR_VERIFICATION"
    assert any(c["result"] == "minor_variation" for c in r["consistency"])


def test_father_name_mismatch_routes_to_review():
    d = dl(father_name="SOMEONE ELSE ENTIRELY")
    assert report(pan(), d)["status"] == "NEEDS_REVIEW"


def test_address_difference_is_informational():
    other = doc("VOTER_ID", epic_number="XYZ1234567", name="ANANYA RAO SAMPLE", dob="2005-05-12",
                address="HOUSE 22, SAMPLE NAGAR, PUNE 411038")
    r = report(pan(), dl(), other)
    c = next(x for x in r["consistency"] if x["field"] == "address")
    assert c["severity"] == "info" and r["status"] == "READY_FOR_VERIFICATION"


# ------------------------------------------------ duplicates & conflicts --

def test_exact_duplicate_file_is_a_note():
    a, b = pan(sha="same"), pan(sha="same")
    r = report(a, b, dl())
    assert r["status"] == "READY_FOR_VERIFICATION"
    assert r["notes"][0]["kind"] == "duplicate" and r["notes"][0]["document_id"] == b["id"]


def test_same_identity_different_photo_is_a_duplicate_note():
    r = report(pan(), pan(), dl())
    assert r["status"] == "READY_FOR_VERIFICATION" and len(r["notes"]) == 1


def test_two_different_pans_is_an_identity_conflict():
    r = report(pan(), pan(pan_number=("ABCPE9876K", {"holder_type": "P"})), dl())
    assert r["status"] == "NEEDS_REVIEW" and r["identity_conflicts"]
    assert "ABCPE" not in str(r["identity_conflicts"])            # masked in the conflict report


def test_deleting_the_original_promotes_the_duplicate():
    a, b = pan(sha="same"), pan(sha="same")
    r = report(b, dl())                                   # 'a' removed
    assert not r["notes"] and r["status"] == "READY_FOR_VERIFICATION"


def test_report_strips_fingerprints_and_image_ids():
    r = report(pan(), dl())
    s = str(r["documents"])
    assert "fingerprint': '" not in s.replace("fingerprint': None", "") and "image_id" not in s
