"""Generate the labelled synthetic evaluation dataset.

    python -m dataset.generate

Writes dataset/images/*.jpg and dataset/labels.json. Everything is fictional
(see synth.py). Seeds are fixed so the dataset is reproducible, and they differ
from the seeds used while developing the checks: thresholds were not tuned on
these exact images.

Images are saved as JPEG (quality 90) because that is what phones upload; it
also means the checks must cope with compression artefacts.
"""
import io
import json
from pathlib import Path

import numpy as np
from PIL import Image

from . import synth as S

ROOT = Path(__file__).resolve().parent
IMAGES = ROOT / "images"
LABELS = ROOT / "labels.json"

ACCEPT, REJECT, CORRECTED = "ACCEPTED", "REJECTED", "ACCEPTED_AFTER_CORRECTION"


def _photo(seed, kind, **kw):
    rng = np.random.default_rng(seed)
    return S.photograph(S.render_page(kind), rng, **kw), rng


def build_cases():
    """Yield (filename, category, layout, expected_decision, expected_reasons, description, image, exif_tag)."""
    # ---- 4 clear documents (different layouts, incl. very little writing) ----
    img, _ = _photo(1001, "invoice", angle=2.5)
    yield "clear_invoice.jpg", "clear", "invoice", ACCEPT, [], "Sharp, well-lit invoice with a full page outline.", img, None
    img, _ = _photo(1002, "bank_statement", angle=-1.5)
    yield "clear_bank_statement.jpg", "clear", "bank_statement", ACCEPT, [], "Sharp, well-lit bank statement.", img, None
    img, _ = _photo(1003, "id_card", canvas=(1600, 1200), scale=0.7, angle=-3)
    yield "clear_id_card.jpg", "clear", "id_card", ACCEPT, [], "Fictional SPECIMEN identity card, landscape format.", img, None
    img, _ = _photo(1004, "minimal")
    yield "clear_minimal_text.jpg", "clear", "minimal", ACCEPT, [], "Clear page with only a heading and one sentence: must not be rejected for having little text.", img, None

    # ---- 3 blurry ----
    img, _ = _photo(1101, "letter")
    yield "blurry_gaussian_letter.jpg", "blurry", "letter", REJECT, ["blurry"], "Out-of-focus letter (Gaussian blur r=3).", S.gaussian_blur(img, 3), None
    img, _ = _photo(1102, "form", angle=1)
    yield "blurry_gaussian_form.jpg", "blurry", "form", REJECT, ["blurry"], "Heavily out-of-focus form (Gaussian blur r=4).", S.gaussian_blur(img, 4), None
    img, _ = _photo(1103, "invoice")
    yield "blurry_motion_invoice.jpg", "blurry", "invoice", REJECT, ["motion_blur"], "Camera shake: 21 px motion blur at 10 degrees.", S.motion_blur(img, 21, 10), None

    # ---- 2 dark ----
    img, rng = _photo(1201, "bank_statement")
    yield "dark_bank_statement.jpg", "dark", "bank_statement", REJECT, ["too_dark"], "Severely underexposed (x0.22) with low-light noise.", S.darken(img, rng, 0.22), None
    img, rng = _photo(1202, "letter", angle=-2)
    yield "dark_letter.jpg", "dark", "letter", REJECT, ["too_dark"], "Underexposed (x0.30) with low-light noise.", S.darken(img, rng, 0.30), None

    # ---- 2 glare ----
    img, _ = _photo(1301, "invoice")
    yield "glare_invoice.jpg", "glare", "invoice", REJECT, ["glare"], "Specular reflection over the invoice line items.", S.add_glare(img, (600, 720), 250), None
    img, _ = _photo(1302, "bank_statement", angle=1.5)
    yield "glare_bank_statement.jpg", "glare", "bank_statement", REJECT, ["glare"], "Flash glare over the transaction table.", S.add_glare(img, (520, 860), 210), None

    # ---- 2 cropped ----
    img, _ = _photo(1401, "letter", scale=0.95, offset=(420, 0))
    yield "cropped_right_letter.jpg", "cropped", "letter", REJECT, ["cut_off"], "Right third of the page is outside the frame.", img, None
    img, _ = _photo(1402, "form", scale=0.92, offset=(0, 520))
    yield "cropped_bottom_form.jpg", "cropped", "form", REJECT, ["cut_off"], "Bottom of the page is outside the frame.", img, None

    # ---- 2 low resolution / unreadable ----
    img, _ = _photo(1501, "invoice")
    yield "lowres_small_image.jpg", "low_resolution", "invoice", REJECT, ["low_resolution"], "Whole image only 300x400 px.", S.low_resolution(img, 400), None
    img, _ = _photo(1502, "bank_statement", scale=0.28)
    yield "lowres_tiny_text.jpg", "low_resolution", "bank_statement", REJECT, ["text_too_small"], "2 MP photo but the page is far away: characters ~7 px tall.", img, None

    # ---- 2 non-documents ----
    yield "nondoc_landscape.jpg", "non_document", "none", REJECT, ["not_a_document"], "Landscape scene, no page, no text.", S.landscape(np.random.default_rng(1601)), None
    yield "nondoc_still_life.jpg", "non_document", "none", REJECT, ["not_a_document"], "Coloured objects on a wooden table.", S.still_life(np.random.default_rng(1602)), None

    # ---- 1 rotated ----
    img, _ = _photo(1701, "letter", angle=1)
    yield "rotated_sideways_letter.jpg", "rotated", "letter", CORRECTED, [], "Letter photographed sideways (90 deg), no EXIF tag: OSD must detect it.", img.rotate(90, expand=True), None

    # ---- Edge cases (beyond the 18 required) ----
    img, _ = _photo(1801, "form")
    # Pixels stored upside down + EXIF tag 3 ("rotate 180 to display"), like a phone held upside down.
    yield "edge_exif_upside_down_form.jpg", "edge_case", "form", CORRECTED, [], "Upside-down sensor data with EXIF orientation 3.", img.rotate(180, expand=True), 3
    img, _ = _photo(1802, "minimal")
    yield "edge_glare_in_margin.jpg", "edge_case", "minimal", ACCEPT, [], "Glare hotspot on the empty lower margin only: should not be rejected.", S.add_glare(img, (600, 1150), 110), None
    rng = np.random.default_rng(1803)
    dark_desk = S.background((1200, 1600), rng, base=(35, 30, 28))
    img = S.photograph(S.render_page("letter"), rng, scale=0.55, bg=dark_desk)
    yield "edge_white_page_dark_desk.jpg", "edge_case", "letter", ACCEPT, [], "Well-lit page on a very dark desk: low mean brightness must not be called 'too dark'.", img, None


def save_jpeg(img: Image.Image, path: Path, exif_tag: int | None):
    kw = {"quality": 90}
    if exif_tag:
        exif = Image.Exif()
        exif[0x0112] = exif_tag
        kw["exif"] = exif.tobytes()
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", **kw)
    path.write_bytes(buf.getvalue())


def main():
    IMAGES.mkdir(parents=True, exist_ok=True)
    labels = []
    for fname, cat, layout, decision, reasons, desc, img, exif in build_cases():
        save_jpeg(img, IMAGES / fname, exif)
        labels.append({"file": fname, "category": cat, "layout": layout,
                       "expected_decision": decision, "expected_reasons": reasons,
                       "description": desc, "exif_orientation": exif})
    LABELS.write_text(json.dumps({"version": 1, "fictional": True, "images": labels}, indent=2))
    print(f"Wrote {len(labels)} images to {IMAGES} and labels to {LABELS}")


if __name__ == "__main__":
    main()
