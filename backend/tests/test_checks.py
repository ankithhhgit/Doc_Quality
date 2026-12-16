"""Each quality check tested independently on synthetic fictional documents.

Every degraded case asserts that the *right* check fails and, where it matters,
that the others do not misfire (e.g. a dark photo must not also be called blurry).
"""
import cv2
import numpy as np
import pytest

from app.checks.blur import check_blur
from app.checks.boundary import check_boundary
from app.checks.brightness import check_brightness
from app.checks.glare import check_glare
from app.checks.resolution import check_resolution
from app.imaging import pil_to_bgr
from app.pipeline import run_quality_checks
from dataset import synth as S


@pytest.fixture
def rng():
    return np.random.default_rng(42)


def photo(rng, kind="invoice", **kw):
    return S.photograph(S.render_page(kind), rng, **kw)


def run(img):
    return run_quality_checks(pil_to_bgr(img))


# ---------- Clear documents: nothing should fail ----------

@pytest.mark.parametrize("kind", ["invoice", "bank_statement", "letter", "form", "minimal"])
def test_clear_documents_pass_every_check(rng, kind):
    r = run(photo(rng, kind, angle=2))
    assert {k: v.status for k, v in r.items()} == {
        "blur": "pass", "brightness": "pass", "glare": "pass", "boundary": "pass", "resolution": "pass"}


def test_minimal_text_document_is_not_penalised(rng):
    r = run(photo(rng, "minimal"))
    assert r["blur"].status == "pass"          # tile-based score, not global variance
    assert r["resolution"].status == "pass"    # too little text to judge => not a failure
    assert r["resolution"].details["char_components"] < 50


# ---------- Blur ----------

@pytest.mark.parametrize("radius", [3, 5])
def test_gaussian_blur_fails(rng, radius):
    r = run(S.gaussian_blur(photo(rng, "letter"), radius))
    assert r["blur"].status == "fail"
    assert r["blur"].score < r["blur"].threshold


def test_motion_blur_detected_by_directional_ratio(rng):
    r = run(S.motion_blur(photo(rng, "bank_statement"), 21, 10))
    assert r["blur"].status == "fail"
    assert "Motion blur" in r["blur"].message
    # The plain Laplacian score alone would have passed this image...
    assert r["blur"].details["focus_score"] > 1000
    # ...so the reported measurement is the directional ratio that actually failed.
    assert r["blur"].score < r["blur"].threshold == 0.15
    assert r["blur"].unit.startswith("directional")


def test_dark_image_is_not_mistaken_for_blur(rng):
    r = run(S.darken(photo(rng), rng, 0.22))
    assert r["blur"].status == "pass"


# ---------- Brightness ----------

def test_dark_image_fails_with_measured_value(rng):
    res = check_brightness(cv2.cvtColor(pil_to_bgr(S.darken(photo(rng), rng, 0.25)), cv2.COLOR_BGR2GRAY))
    assert res.status == "fail"
    assert res.score < 60 and "too dark" in res.message
    assert "brighter location" in res.fix


def test_white_page_on_dark_desk_is_not_dark(rng):
    """A low *mean* caused by a dark background must not fail: p95 sees the lit paper."""
    page = S.render_page("letter")
    img = S.photograph(page, rng, scale=0.55, bg=S.background((1200, 1600), rng, base=(35, 30, 28)))
    res = check_brightness(cv2.cvtColor(pil_to_bgr(img), cv2.COLOR_BGR2GRAY))
    assert res.details["mean"] < 100
    assert res.status == "pass"


def test_dim_image_warns(rng):
    r = run(S.darken(photo(rng, "letter"), rng, 0.55, 2))
    assert r["brightness"].status == "warn"


# ---------- Glare ----------

def test_glare_over_text_fails(rng):
    r = run(S.add_glare(photo(rng, "invoice"), (600, 700), 260))
    assert r["glare"].status == "fail"
    assert r["glare"].details["obscured_text_area_pct"] >= 3


def test_glare_in_empty_margin_only_warns(rng):
    r = run(S.add_glare(photo(rng, "minimal"), (600, 1150), 110))
    assert r["glare"].status == "warn"


def test_white_scan_is_not_glare(rng):
    """A page that is uniformly near-white (like a scan) must not be called glare."""
    page = S.render_page("letter").resize((1275, 1650)).point(lambda v: min(255, v + 20))
    gray = cv2.cvtColor(pil_to_bgr(S.add_noise(page, rng, 1)), cv2.COLOR_BGR2GRAY)
    assert (gray >= 250).mean() > 0.5                   # most pixels are saturated...
    assert check_glare(gray).status == "pass"           # ...but it is paper, not glare


# ---------- Boundary ----------

def test_full_page_detected_with_quad(rng):
    r = run(photo(rng, "form", angle=4))
    b = r["boundary"]
    assert b.status == "pass" and b.details["method"] == "contour"
    assert len(b.details["quad"]) == 4
    assert 0.2 < b.details["coverage"] < 0.9


@pytest.mark.parametrize("offset,side", [((420, 0), "right"), ((0, 500), "bottom")])
def test_cut_off_page_reports_side(rng, offset, side):
    r = run(photo(rng, "letter", scale=0.95, offset=offset))
    assert r["boundary"].status == "fail"
    assert side in r["boundary"].message
    assert "Move back" in r["boundary"].fix


def test_page_filling_frame_is_inconclusive_not_rejected(rng):
    page = S.render_page("letter").resize((1275, 1650))
    gray = cv2.cvtColor(pil_to_bgr(page), cv2.COLOR_BGR2GRAY)
    res = check_boundary(pil_to_bgr(page), gray)
    assert res.status == "inconclusive"


def test_non_document_has_no_boundary(rng):
    for img in (S.landscape(rng), S.still_life(rng)):
        assert run(img)["boundary"].status == "inconclusive"


def test_far_away_document_asks_to_move_closer(rng):
    r = run(photo(rng, "bank_statement", scale=0.28))
    assert r["boundary"].status == "warn"
    assert "closer" in r["boundary"].fix


# ---------- Resolution ----------

def test_low_resolution_fails_on_dimensions(rng):
    r = run(S.low_resolution(photo(rng), 400))
    assert r["resolution"].status == "fail"
    assert "400" in r["resolution"].message or "300" in r["resolution"].message


def test_tiny_text_in_large_image_fails(rng):
    img = photo(rng, "bank_statement", scale=0.28)        # 1.9 MP, but text ~7 px tall
    res = run(img)["resolution"]
    assert res.status == "fail"
    assert res.details["median_char_height_px"] < 8


def test_non_document_shapes_do_not_trigger_text_size_failure(rng):
    assert run(S.still_life(rng))["resolution"].status != "fail"
