"""Decision engine, readability and document presence."""
import io

import numpy as np
import pytest

from app.checks.base import CheckResult
from app.checks.document import check_document_presence
from app.checks.readability import check_readability
from app.decision import decide
from app.ocr import OcrResult
from dataset import synth as S


def ok(name):
    return CheckResult(name, "pass", 1.0, 0.0, "", f"{name} ok")


def bad(name, code, fix="do X"):
    return CheckResult(name, "fail", 1.0, 2.0, "u", f"{name} failed", fix, code=code)


def all_pass():
    return {n: ok(n) for n in ("blur", "brightness", "glare", "boundary", "resolution",
                               "readability", "document")}


# ---------- Decision engine (pure logic) ----------

def test_all_pass_is_accepted():
    d = decide(all_pass(), orientation_corrected=False)
    assert d["decision"] == "ACCEPTED" and d["reasons"] == []


def test_corrected_orientation_gives_accepted_after_correction():
    assert decide(all_pass(), orientation_corrected=True)["decision"] == "ACCEPTED_AFTER_CORRECTION"


def test_correction_does_not_override_a_failure():
    checks = all_pass() | {"blur": bad("blur", "blurry")}
    assert decide(checks, orientation_corrected=True)["decision"] == "REJECTED"


def test_every_rejection_reason_has_message_fix_and_measurement():
    checks = all_pass() | {"brightness": bad("brightness", "too_dark", "Move to a brighter location.")}
    r = decide(checks, False)["reasons"][0]
    assert r["code"] == "too_dark" and r["fix"] == "Move to a brighter location."
    assert r["measured"] == 1.0 and r["threshold"] == 2.0 and r["message"]


def test_multiple_independent_issues_are_all_reported_in_priority_order():
    checks = all_pass() | {"glare": bad("glare", "glare"), "brightness": bad("brightness", "too_dark"),
                           "boundary": bad("boundary", "cut_off")}
    d = decide(checks, False)
    assert [r["code"] for r in d["reasons"]] == ["too_dark", "cut_off", "glare"]
    assert d["summary"].startswith("3 problems found")


def test_derived_failures_are_suppressed_by_root_cause():
    checks = all_pass() | {"blur": bad("blur", "blurry"),
                           "readability": bad("readability", "unreadable"),
                           "resolution": bad("resolution", "text_too_small")}
    d = decide(checks, False)
    assert [r["code"] for r in d["reasons"]] == ["blurry"]
    assert {s["code"] for s in d["suppressed"]} == {"unreadable", "text_too_small"}


def test_unreadable_alone_is_still_a_reason():
    """With no root cause to blame, unreadable text must be reported itself."""
    d = decide(all_pass() | {"readability": bad("readability", "unreadable")}, False)
    assert [r["code"] for r in d["reasons"]] == ["unreadable"]


def test_low_resolution_is_not_suppressed_by_blur():
    """Dimension failures are independent of blur; only text-size ones are derived."""
    checks = all_pass() | {"blur": bad("blur", "blurry"), "resolution": bad("resolution", "low_resolution")}
    assert {r["code"] for r in decide(checks, False)["reasons"]} == {"blurry", "low_resolution"}


def test_warnings_and_inconclusive_do_not_reject():
    checks = all_pass() | {
        "boundary": CheckResult("boundary", "inconclusive", None, None, "", "can't verify edges"),
        "brightness": CheckResult("brightness", "warn", 90, 85, "", "dim", "more light")}
    d = decide(checks, False)
    assert d["decision"] == "ACCEPTED" and len(d["warnings"]) == 2


# ---------- Readability ----------

def res(marks, detected=True):
    return CheckResult("resolution", "pass", 1000, 480, "px", "",
                       details={"char_components": marks, "text_detected": detected})


def test_lots_of_marks_but_nothing_read_is_unreadable():
    r = check_readability(res(400), OcrResult(True, confident_words=1, mean_confidence=30))
    assert r.status == "fail" and r.code == "unreadable"


def test_little_text_is_never_unreadable():
    r = check_readability(res(20, detected=False), OcrResult(True, confident_words=2, mean_confidence=95))
    assert r.status == "pass"
    r = check_readability(res(5, detected=False), OcrResult(True, confident_words=0))
    assert r.status == "inconclusive"


def test_missing_ocr_is_inconclusive_not_failure():
    r = check_readability(res(400), OcrResult(False, error="OCR unavailable"))
    assert r.status == "inconclusive"


# ---------- Document presence ----------

def boundary(method="contour", code=None, region=None):
    return CheckResult("boundary", "pass", 50, 15, "%", "", code=code,
                       details={"method": method, "paper_region": region})


def test_page_outline_plus_text_is_a_document():
    d = check_document_presence(boundary(), res(300), OcrResult(True, confident_words=40), False)
    assert d.status == "pass" and d.score == 5


def test_blank_page_outline_with_minimal_text_is_a_document():
    d = check_document_presence(boundary(), res(30, False), OcrResult(True, confident_words=4), False)
    assert d.status == "pass"


def test_no_evidence_is_not_a_document():
    d = check_document_presence(boundary("paper_region"), res(0, False), OcrResult(True), False)
    assert d.code == "not_a_document"


def test_weak_evidence_is_unverified_not_absent():
    d = check_document_presence(boundary("paper_region"), res(30, False),
                                OcrResult(True, confident_words=4), False)
    assert d.code == "document_unverified"


def test_never_claim_not_a_document_when_quality_hides_evidence():
    d = check_document_presence(boundary("paper_region"), res(0, False), OcrResult(True), True)
    assert d.code == "document_unverified"


# ---------- End-to-end through the API ----------

@pytest.fixture
def rng():
    return np.random.default_rng(21)


def post(client, img, name="x.png"):
    buf = io.BytesIO()
    img.save(buf, "PNG")
    r = client.post("/api/inspect", files={"file": (name, buf.getvalue(), "image/png")})
    assert r.status_code == 200, r.text
    return r.json()


def photo(rng, kind, **kw):
    return S.photograph(S.render_page(kind), rng, **kw)


def test_e2e_minimal_text_document_is_accepted(client, rng):
    body = post(client, photo(rng, "minimal"))
    assert body["decision"] == "ACCEPTED"
    assert "office will be closed" in body["ocr"]["text"].lower()
    assert body["classification"]["document_type"] == "Unknown"     # honest, not forced


def test_e2e_rotated_document(client, rng):
    body = post(client, photo(rng, "letter").rotate(90, expand=True))
    assert body["decision"] == "ACCEPTED_AFTER_CORRECTION"
    assert (body["corrected_width"], body["corrected_height"]) == (body["height"], body["width"])


def test_e2e_rejected_image_withholds_text_and_classification(client, rng):
    body = post(client, S.darken(photo(rng, "invoice"), rng, 0.22))
    assert body["decision"] == "REJECTED"
    assert body["reasons"][0]["code"] == "too_dark"
    assert "brighter location" in body["recommended_action"]
    assert body["ocr"]["text"] is None and body["classification"] is None


def test_e2e_non_document(client, rng):
    body = post(client, S.still_life(rng))
    assert [r["code"] for r in body["reasons"]] == ["not_a_document"]


def test_results_endpoint_derives_stats(client):
    stats = client.get("/api/results").json()["stats"]
    assert stats["total"] == stats["accepted"] + stats["rejected"]
    assert stats["total"] >= 4
