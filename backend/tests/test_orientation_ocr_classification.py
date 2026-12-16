"""Orientation, OCR and classification."""
import io

import numpy as np
import pytest
from PIL import Image

from app import ocr as ocr_module
from app import orientation as orientation_module
from app.classifier import classify
from app.ocr import run_ocr
from app.orientation import correct_orientation
from dataset import synth as S


@pytest.fixture
def rng():
    return np.random.default_rng(11)


def photo(rng, kind="invoice", **kw):
    return S.photograph(S.render_page(kind), rng, **kw)


def with_exif(img, tag) -> Image.Image:
    exif = Image.Exif()
    exif[0x0112] = tag
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=92, exif=exif.tobytes())
    return Image.open(io.BytesIO(buf.getvalue()))


# ---------- Orientation ----------

def test_upright_document_is_not_rotated(rng):
    img = photo(rng, "letter")
    fixed, info = correct_orientation(img)
    assert info["corrected"] is False and info["osd_method"] == "upright"
    assert fixed.size == img.size


@pytest.mark.parametrize("tag,expect_swap", [(6, True), (8, True), (3, False)])
def test_exif_orientation_is_applied(rng, tag, expect_swap):
    upright = photo(rng, "form")
    # Store pixels the way the phone sensor would, plus the tag that undoes it.
    undo = {6: 90, 8: -90, 3: 180}[tag]     # PIL rotate() is counter-clockwise
    stored = with_exif(upright.rotate(undo, expand=True), tag)
    fixed, info = correct_orientation(stored)
    assert info["exif_orientation"] == tag and info["exif_applied"] is True
    assert fixed.size == upright.size
    assert info["osd_rotate"] == 0             # OSD agrees it is now upright


@pytest.mark.parametrize("ccw", [90, 180, 270])
def test_osd_fixes_rotation_without_exif(rng, ccw):
    upright = photo(rng, "invoice")
    fixed, info = correct_orientation(upright.rotate(ccw, expand=True))
    assert info["osd_applied"] is True and info["corrected"] is True
    assert fixed.size == upright.size
    assert classify(run_ocr(fixed).text)["document_type"] == "Invoice"


def test_low_confidence_osd_is_verified_with_ocr(rng):
    """Minimal-text page: OSD is right but unsure (~1.7); OCR (psm 6) confirms."""
    fixed, info = correct_orientation(photo(rng, "minimal").rotate(270, expand=True))
    assert info["osd_confidence"] < 5
    assert info["osd_method"] == "osd_verified_by_ocr"
    assert "office will be closed" in run_ocr(fixed).text.lower()


def test_non_document_does_not_crash_osd(rng):
    _, info = correct_orientation(S.landscape(rng))
    assert info["corrected"] is False
    assert info["osd_method"] == "unavailable_or_too_little_text"


# ---------- OCR ----------

def test_ocr_extracts_text_and_confidence(rng):
    r = run_ocr(photo(rng, "bank_statement"))
    assert r.available and r.mean_confidence > 80
    assert "Opening balance" in r.text and "Closing balance" in r.text


def test_missing_tesseract_degrades_gracefully(rng, monkeypatch):
    down = lambda: {"available": False, "osd_available": False, "version": None,
                    "languages": [], "error": "Tesseract not found"}
    monkeypatch.setattr(ocr_module, "tesseract_status", down)
    monkeypatch.setattr(orientation_module, "tesseract_status", down)
    r = run_ocr(photo(rng))
    assert r.available is False and "unavailable" in r.error.lower()
    _, info = correct_orientation(photo(rng))
    assert info["osd_method"] == "unavailable_or_too_little_text"


# ---------- Classification ----------

@pytest.mark.parametrize("kind,expected", [
    ("invoice", "Invoice"), ("bank_statement", "Bank statement"), ("letter", "Letter"),
    ("form", "Form"), ("minimal", "Unknown"),
])
def test_classification_of_rendered_documents(rng, kind, expected):
    c = classify(run_ocr(photo(rng, kind)).text)
    assert c["document_type"] == expected
    if expected != "Unknown":
        assert c["matched_keywords"]            # every label is explained


def test_identity_card_classified(rng):
    img = photo(rng, "id_card", canvas=(1600, 1200), scale=0.7)
    assert classify(run_ocr(img).text)["document_type"] == "Identity document"


def test_classifier_does_not_force_a_label():
    assert classify("")["document_type"] == "Unknown"
    assert classify("Meeting notes: bring snacks.")["document_type"] == "Unknown"


def test_classifier_reports_ambiguity():
    # Equal, strong evidence for two types => refuse to pick.
    c = classify("INVOICE\nBank statement")
    assert c["document_type"] == "Unknown" and "Ambiguous" in c["explanation"]


def test_single_weak_keyword_is_not_enough():
    assert classify("Total: 12.00 debit")["document_type"] == "Unknown"


# ---------- API ----------

def test_api_preserves_original_and_serves_corrected(client, rng):
    buf = io.BytesIO()
    photo(rng, "letter").rotate(180, expand=True).save(buf, "PNG")
    data = buf.getvalue()
    r = client.post("/api/inspect", files={"file": ("upside_down.png", data, "image/png")})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["orientation"]["corrected"] is True
    assert body["classification"]["document_type"] == "Letter"
    assert client.get(body["original_url"]).content == data        # untouched original
    corrected = client.get(body["corrected_url"])
    assert corrected.status_code == 200 and corrected.headers["content-type"] == "image/jpeg"


# ---------- Regressions found by the stress test (Stage 5) ----------

def test_small_text_on_textured_desk_is_rotated_via_binarised_osd():
    """Grayscale OSD fails ('too few characters') on this one; the binarised retry works."""
    from dataset.stress import make
    rng = np.random.default_rng(50_701)          # exactly the stress case "rotated #1"
    img, _, note = make("rotated", rng)
    assert note == "bank_statement 90"
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=88)
    fixed, info = correct_orientation(Image.open(io.BytesIO(buf.getvalue())))
    assert info["osd_input"] == "binarised" and info["osd_applied"] is True
    assert fixed.width < fixed.height                # portrait page restored
    assert "Fictional Harbour Bank" in run_ocr(fixed).text


def test_binarised_osd_cannot_flip_an_upright_id_card():
    """Binarised OSD says '180°, confidence ~7' for an upright ID card; OCR must veto it."""
    for seed in (3, 50_002):
        rng = np.random.default_rng(seed)
        img = S.photograph(S.render_page("id_card"), rng, canvas=(1600, 1200), scale=0.7)
        _, info = correct_orientation(img)
        assert info["osd_applied"] is False, info
