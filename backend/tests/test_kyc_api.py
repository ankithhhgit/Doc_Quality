"""End-to-end KYC scenarios through the HTTP API, with real OCR.

Images are the fictional, labelled set in dataset/kyc/images (regenerate with
`python -m dataset.kyc_generate`). Each upload is its own request, exactly as
the frontend does it.

Scenario numbers follow the brief:
 1 complete PAN          2 sharp but cropped PAN   3 blurry PAN
 4 PAN + DL              5 conflicting DOB         6 PAN + passport
 7 Form 60 alternative   8 duplicate PAN           9 unrelated image
10 low-confidence field 11 separate requests      12 replacement
13 OCR unavailable      14 masking                15 existing suite (other files)
"""
import io
import json
import logging
from pathlib import Path

import pytest
from PIL import Image

from app import storage
from app.config import settings
from app.kyc import applications as A

IMAGES = Path(__file__).resolve().parents[1] / "dataset" / "kyc" / "images"
RAW_IDENTIFIERS = ["ABCPE1234F", "BQRPM5678K", "ABCPE9876K", "KA0120230012345", "MH1220150004567",
                   "Z1234567", "Y7654321", "XYZ1234567", "QWE7654321", "987654321012"]


def img(name):
    return (name, (IMAGES / name).read_bytes(), "image/jpeg")


def new_app(client, workflow="individual_bank_account"):
    r = client.post("/api/applications", json={"workflow_id": workflow})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def upload(client, app_id, name):
    r = client.post(f"/api/applications/{app_id}/documents", files={"file": img(name)})
    assert r.status_code == 201, r.text
    return r.json()


def requirement(report, rid):
    return next(r for r in report["requirements"] if r["id"] == rid)


def assert_no_raw_identifiers(payload):
    s = json.dumps(payload)
    for raw in RAW_IDENTIFIERS:
        assert raw not in s, f"unmasked identifier {raw[:3]}... in response"
    assert "9876 5432 1018" not in s


# ------------------------------------------------------------ scenarios --

def test_01_complete_clear_pan(client):
    app_id = new_app(client)
    body = upload(client, app_id, "pan_clear.jpg")
    d = body["document"]
    assert d["inspection"]["decision"] == "ACCEPTED"
    assert d["kyc"]["status"] == "DOCUMENT_COMPLETE" and d["kyc"]["document_type"] == "PAN"
    f = d["kyc"]["fields"]
    assert f["pan_number"]["normalised"] == "XXXXX1234X"
    assert f["name"]["normalised"] == "ANANYA RAO SAMPLE" and f["dob"]["normalised"] == "2005-05-12"
    for field in f.values():
        if field["status"] == "extracted":
            assert field["confidence"] > 0 and field["box"] and field["method"] and field["validation"]
    assert body["application"]["status"] == "INCOMPLETE"          # still needs an OVD


def test_02_sharp_but_cropped_pan_requests_replacement(client):
    app_id = new_app(client)
    d = upload(client, app_id, "pan_partial_number.jpg")
    doc, rep = d["document"], d["application"]
    assert doc["inspection"]["decision"] == "ACCEPTED"           # quality passed ...
    assert doc["kyc"]["status"] == "EXTRACTION_INCOMPLETE"       # ... completeness did not
    pan = doc["kyc"]["fields"]["pan_number"]
    assert pan["status"] == "unreadable" and pan["facts"].get("partial")
    assert rep["status"] == "ACTION_REQUIRED"
    assert any(a["kind"] == "replace" and a["document_id"] == doc["id"] for a in rep["next_actions"])


def test_03_blurry_pan(client):
    app_id = new_app(client)
    doc = upload(client, app_id, "pan_blurry.jpg")["document"]
    assert doc["inspection"]["decision"] == "REJECTED"
    assert doc["kyc"]["status"] == "QUALITY_FAILED" and doc["kyc"]["fields"] == {}


def test_04_pan_and_driving_licence_ready_for_verification(client):
    app_id = new_app(client)
    upload(client, app_id, "pan_clear.jpg")
    rep = upload(client, app_id, "dl_ananya.jpg")["application"]
    assert rep["status"] == "READY_FOR_VERIFICATION"
    assert requirement(rep, "identity_and_address")["satisfied_by"] == "DRIVING_LICENCE"
    assert rep["decisions"]["verification"]["status"] == "NOT_STARTED"
    assert "KYC_APPROVED" not in json.dumps(rep)
    assert {c["field"]: c["result"] for c in rep["consistency"]}["dob"] == "match"


def test_05_conflicting_dob_is_flagged_not_resolved(client):
    app_id = new_app(client)
    upload(client, app_id, "pan_clear.jpg")
    rep = upload(client, app_id, "dl_ananya_dob_2004.jpg")["application"]
    assert rep["status"] == "NEEDS_REVIEW"
    dob = next(c for c in rep["consistency"] if c["field"] == "dob")
    assert dob["result"] == "mismatch"
    assert sorted(d["value"] for d in dob["documents"]) == ["2004-05-12", "2005-05-12"]


def test_06_pan_and_passport_needs_both_pages(client):
    app_id = new_app(client)
    upload(client, app_id, "pan_clear.jpg")
    rep = upload(client, app_id, "passport_data_ananya.jpg")["application"]
    assert requirement(rep, "identity_and_address")["status"] == "missing_fields"
    assert rep["status"] == "ACTION_REQUIRED"
    rep = upload(client, app_id, "passport_address_ananya.jpg")["application"]
    assert requirement(rep, "identity_and_address")["satisfied_by"] == "PASSPORT"
    assert rep["status"] == "READY_FOR_VERIFICATION"


def test_07_form60_instead_of_pan(client):
    app_id = new_app(client)
    upload(client, app_id, "form60_rohan.jpg")
    rep = upload(client, app_id, "dl_rohan.jpg")["application"]
    assert requirement(rep, "pan_or_form60")["satisfied_by"] == "FORM_60"
    assert rep["status"] == "READY_FOR_VERIFICATION"


def test_08_duplicate_pan_is_a_note_but_different_pan_is_a_conflict(client):
    app_id = new_app(client)
    upload(client, app_id, "pan_clear.jpg")
    upload(client, app_id, "dl_ananya.jpg")
    rep = upload(client, app_id, "pan_clear.jpg")["application"]            # same file again
    assert rep["status"] == "READY_FOR_VERIFICATION" and rep["notes"][0]["kind"] == "duplicate"
    rep = upload(client, app_id, "pan_clear_second_photo.jpg")["application"]  # same card, new photo
    assert rep["status"] == "READY_FOR_VERIFICATION" and len(rep["notes"]) == 2
    rep = upload(client, app_id, "pan_other_number.jpg")["application"]   # a different PAN
    assert rep["status"] == "NEEDS_REVIEW" and rep["identity_conflicts"]
    assert_no_raw_identifiers(rep)


def test_09_unrelated_image(client):
    app_id = new_app(client)
    rep = upload(client, app_id, "unrelated_landscape.jpg")
    assert rep["document"]["kyc"]["status"] == "DOCUMENT_UNIDENTIFIED"
    assert rep["application"]["status"] == "ACTION_REQUIRED"
    other = upload(client, app_id, "unsupported_invoice.jpg")["document"]
    assert other["inspection"]["decision"] == "ACCEPTED" and other["kyc"]["status"] == "DOCUMENT_UNIDENTIFIED"


def test_10_low_confidence_identifier_goes_to_review(client):
    # pan_rohan: OCR reads 'Q' as 'O' with 99% confidence. The value is wrong, and
    # nothing in the OCR output says so; the known-confusion rule must catch it.
    app_id = new_app(client)
    doc = upload(client, app_id, "pan_rohan.jpg")["document"]
    pan = doc["kyc"]["fields"]["pan_number"]
    assert pan["status"] == "low_confidence" and pan["review_required"]
    assert doc["kyc"]["status"] == "NEEDS_REVIEW"


def test_11_state_persists_across_separate_requests_and_restarts(client):
    app_id = new_app(client)
    upload(client, app_id, "pan_clear.jpg")
    assert client.get(f"/api/applications/{app_id}").json()["status"] == "INCOMPLETE"
    upload(client, app_id, "dl_ananya.jpg")
    assert client.get(f"/api/applications/{app_id}").json()["status"] == "READY_FOR_VERIFICATION"
    assert any(a["id"] == app_id for a in client.get("/api/applications").json()["applications"])
    fresh = A.ApplicationStore()                               # a "restarted" server
    assert len(fresh.get(app_id)["documents"]) == 2


def test_12_replace_a_document(client):
    app_id = new_app(client)
    first = upload(client, app_id, "pan_partial_number.jpg")["document"]
    old_files = list(settings.storage_dir.glob(f"*/{_image_id(app_id, first['id'])}.*"))
    assert old_files
    r = client.post(f"/api/applications/{app_id}/documents/{first['id']}/replace", files={"file": img("pan_clear.jpg")})
    assert r.status_code == 200, r.text
    doc = r.json()["document"]
    assert doc["id"] == first["id"] and doc["versions"] == 2 and doc["kyc"]["status"] == "DOCUMENT_COMPLETE"
    assert not any(p.exists() for p in old_files)               # old images deleted
    assert len(r.json()["application"]["documents"]) == 1


def test_13_ocr_unavailable(client, monkeypatch):
    import app.ocr as ocr
    import app.orientation as orientation
    down = lambda: {"available": False, "version": None, "languages": [], "osd_available": False,
                    "error": "Tesseract not found"}
    monkeypatch.setattr(ocr, "tesseract_status", down)
    monkeypatch.setattr(orientation, "tesseract_status", down)
    app_id = new_app(client)
    rep = upload(client, app_id, "pan_clear.jpg")
    k = rep["document"]["kyc"]
    assert k["status"] == "NEEDS_REVIEW" and k["review_reasons"] == ["ocr_unavailable"]
    assert rep["application"]["status"] != "READY_FOR_VERIFICATION"


def test_14_masking_in_responses_logs_and_unmasked_aadhaar_deletion(client, caplog):
    app_id = new_app(client)
    with caplog.at_level(logging.DEBUG):
        for name in ("pan_clear.jpg", "dl_ananya.jpg", "voter_new_rohan.jpg", "passport_data_ananya.jpg"):
            assert_no_raw_identifiers(upload(client, app_id, name))
        body = upload(client, app_id, "aadhaar_unmasked_rohan.jpg")
    assert_no_raw_identifiers(body)
    assert_no_raw_identifiers(client.get(f"/api/applications/{app_id}").json())
    for raw in RAW_IDENTIFIERS:
        assert raw not in caplog.text
    doc = body["document"]
    assert doc["kyc"]["fields"]["aadhaar_number"]["normalised"].startswith("XXXX XXXX")
    assert doc["image_retained"] is False and "original_url" not in doc
    image_id = _image_id(app_id, doc["id"])
    assert storage.find_image("originals", image_id) is None
    assert storage.find_image("corrected", image_id) is None
    r = client.post(f"/api/applications/{app_id}/documents/{doc['id']}/reprocess")
    assert r.status_code == 404 and "no longer stored" in r.json()["detail"]
    # The stored application file holds no raw identifier and no OCR text either.
    stored = (settings.storage_dir / "applications" / f"{app_id}.json").read_text()
    for raw in RAW_IDENTIFIERS:
        assert raw not in stored
    assert '"text":' not in stored


def _image_id(app_id, doc_id):
    return next(d["image_id"] for d in A.store.get(app_id)["documents"] if d["id"] == doc_id)


# ------------------------------------------------- lifecycle & bad input --

def test_reprocess_and_delete_document_and_application(client):
    app_id = new_app(client)
    doc = upload(client, app_id, "pan_clear.jpg")["document"]
    r = client.post(f"/api/applications/{app_id}/documents/{doc['id']}/reprocess")
    assert r.status_code == 200
    rep = r.json()["application"]
    assert rep["documents"][0]["kyc"]["status"] == "DOCUMENT_COMPLETE" and rep["documents"][0]["versions"] == 2
    image_id = _image_id(app_id, doc["id"])
    assert storage.find_image("originals", image_id)

    r = client.delete(f"/api/applications/{app_id}/documents/{doc['id']}")
    assert r.status_code == 200 and r.json()["application"]["documents"] == []
    assert storage.find_image("originals", image_id) is None

    upload(client, app_id, "dl_ananya.jpg")
    assert client.delete(f"/api/applications/{app_id}").status_code == 200
    assert client.get(f"/api/applications/{app_id}").status_code == 404
    assert not (settings.storage_dir / "applications" / f"{app_id}.json").exists()


def test_malformed_and_invalid_requests(client):
    app_id = new_app(client)
    url = f"/api/applications/{app_id}/documents"
    r = client.post(url, files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 415
    r = client.post(url, files={"file": ("broken.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 64, "image/jpeg")})
    assert r.status_code == 422
    r = client.post(url, files={"file": ("empty.png", b"", "image/png")})
    assert r.status_code == 400
    big = settings.max_upload_bytes + 2 * 1024 * 1024        # Content-Length checked before reading
    r = client.post(url, content=b"x", headers={"content-length": str(big), "content-type": "multipart/form-data; boundary=x"})
    assert r.status_code == 413
    assert client.post("/api/applications", json={"workflow_id": "nope"}).status_code == 400
    assert client.post("/api/applications", json={}).status_code == 422
    assert client.get("/api/applications/APP-NOTREAL").status_code == 404
    assert client.get("/api/applications/..%2F..%2Fetc").status_code == 404
    assert client.post("/api/applications/APP-AAAAAAAA/documents", files={"file": img("pan_clear.jpg")}).status_code == 404
    r = client.post(f"/api/applications/{app_id}/documents/DOC-NOPE/replace", files={"file": img("pan_clear.jpg")})
    assert r.status_code == 404
    assert client.delete(f"/api/applications/{app_id}/documents/DOC-NOPE").status_code == 404


def test_catalogue_endpoints_are_honest_about_scope(client):
    types = client.get("/api/kyc/document-types").json()
    assert {t["type"] for t in types["supported"]} == {"PAN", "AADHAAR", "PASSPORT", "DRIVING_LICENCE", "VOTER_ID", "FORM_60"}
    planned = {t["type"] for t in types["planned"]}
    assert {"NREGA_JOB_CARD", "RATION_CARD", "FORM_16", "UTILITY_BILL"} <= planned
    wf = client.get("/api/kyc/workflows").json()["workflows"][0]
    assert wf["id"] == "individual_bank_account" and "rbi.org.in" in wf["sources"][0]["url"]


def test_existing_inspect_endpoint_unchanged(client):
    r = client.post("/api/inspect", files={"file": img("pan_clear.jpg")})
    assert r.status_code == 200
    body = r.json()
    assert {"decision", "checks", "ocr", "classification"} <= set(body)
    assert "kyc" not in body and "tokens" not in body["ocr"] and "image" not in body["ocr"]


def test_ui_images_are_redacted_by_default(client):
    """The photo must not show the identifier the text masks: the display copy blacks it out."""
    import numpy as np
    app_id = new_app(client)
    doc = upload(client, app_id, "pan_clear.jpg")["document"]
    assert doc["redacted_regions"] >= 1
    red = Image.open(io.BytesIO(client.get(doc["redacted_url"]).content)).convert("L")
    full = Image.open(io.BytesIO(client.get(doc["corrected_url"]).content)).convert("L")
    x, y, w, h = doc["kyc"]["fields"]["pan_number"]["box"]
    W, H = red.size
    region = (int(x * W), int(y * H), int((x + w) * W), int((y + h) * H))
    assert np.asarray(red.crop(region)).mean() < 40              # blacked out
    assert np.asarray(full.crop(region)).mean() > 100            # the unredacted copy still has the text
    dob = doc["kyc"]["fields"]["dob"]["box"]                     # dates stay visible for review
    dob_region = (int(dob[0] * W), int(dob[1] * H), int((dob[0] + dob[2]) * W), int((dob[1] + dob[3]) * H))
    assert np.asarray(red.crop(dob_region)).mean() > 100
    from app.ocr import run_ocr
    assert "ABCPE1234F" not in run_ocr(red).text                 # OCR cannot read it back either
    client.delete(f"/api/applications/{app_id}")
    image_id = doc["redacted_url"].rsplit("/", 1)[1]
    assert storage.find_image("redacted", image_id) is None      # deleted with the application
