"""Central configuration.

Every tunable value lives here so it can be reviewed in one place and
overridden with environment variables without touching code.
Quality-check thresholds are added in Stage 2.
"""
import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Thresholds:
    """Quality-check thresholds.

    These are calibrated on the synthetic dataset (see Stage 5 evaluation).
    They are image-dependent heuristics, not universal constants: different
    phones, lighting and document types shift the distributions, so in
    production they would be re-tuned on real, labelled customer photos.
    """
    # Analysis size: metrics are computed on a copy whose long side is at most
    # this, so scores are comparable across 1 MP and 48 MP photos.
    analysis_max_side: int = 1000

    # --- Blur (Laplacian variance on the sharpest content tiles) ---
    blur_grid: int = 8                 # image split into grid x grid tiles
    blur_min_tile_std: float = 12.0    # tiles flatter than this hold no content
    blur_top_fraction: float = 0.25    # average of the sharpest 25% of content tiles
    # Calibrated against OCR: Tesseract stops reading 22px body text at ~1500,
    # but large-type pages stay readable down to ~900. 1000 avoids rejecting
    # those; borderline cases are caught by the OCR readability evidence.
    blur_fail: float = 1000.0          # below => blurry
    blur_warn: float = 2500.0          # below => slightly soft
    # Motion blur: weakest / strongest directional 2nd-derivative variance.
    # Sharp pages and Gaussian blur measured 0.25-0.53; motion blur <= 0.10.
    motion_ratio_fail: float = 0.15

    # --- Brightness (grayscale 0-255) ---
    # p95 approximates the paper's brightness; mean covers the whole frame.
    bright_p95_fail: float = 110.0
    bright_p95_warn: float = 150.0
    bright_mean_fail: float = 55.0
    bright_mean_warn: float = 85.0
    bright_washed_mean: float = 245.0  # warn if mean above this AND p1 above next
    bright_washed_p1: float = 200.0

    # --- Glare ---
    glare_intensity: int = 250         # pixel counts as saturated at/above this
    glare_paper_white: float = 248.0   # if the page median is this bright, the paper itself is white
    glare_min_blob: float = 0.002      # ignore blobs smaller than 0.2% of the page
    glare_fail: float = 0.03           # >= 3% of the text area washed out => fail
    glare_warn: float = 0.01

    # --- Document boundary ---
    canny_low: int = 50
    canny_high: int = 150
    boundary_min_area: float = 0.15    # quad must cover >= 15% of the frame
    boundary_small_area: float = 0.03  # 3-15% => document found but too far away
    boundary_edge_margin: float = 0.01 # corner within 1% of the frame edge => touches edge
    page_max_saturation: int = 60      # paper is low-saturation (white/grey)
    page_min_solidity: float = 0.85    # a (cut-off) page is still a convex shape

    # --- Resolution / readability ---
    res_min_short_side: int = 480
    res_warn_short_side: int = 900
    res_min_megapixels: float = 0.3
    text_min_height_fail: float = 8.0  # median character height in native pixels
    text_min_height_warn: float = 12.0
    text_min_components: int = 50      # fewer than this => too little text to judge
    # With no page outline, background texture and objects can produce 20-52
    # letter-like blobs (measured on still-life photos); require far more.
    text_min_components_no_page: int = 100

    # --- Readability (OCR evidence) ---
    readable_text_components: int = 80 # this many letter-like marks => text is clearly present
    readable_min_words: int = 5        # ...and OCR must read at least this many confidently
    readable_min_mean_conf: float = 50.0
    readable_warn_mean_conf: float = 70.0

    # --- Document presence (evidence points; see checks/document.py) ---
    doc_present_score: int = 2         # >= this => document
    doc_strong_words: int = 10
    doc_some_words: int = 3

    # --- Orientation (Tesseract OSD) ---
    # Measured: upright/rotated text-heavy pages 12-15; a rotated minimal page 1.5.
    osd_min_confidence: float = 5.0    # trust OSD outright at/above this
    osd_verify_confidence: float = 1.0 # between this and the above: verify with OCR
    osd_max_side: int = 1600           # downscale for speed (OSD cost ~ pixels)

    # --- OCR ---
    ocr_max_side: int = 2500
    ocr_timeout_s: int = 30
    ocr_word_min_conf: float = 60.0    # a word counts as "confidently read" above this

    # --- Classification ---
    classify_min_score: float = 3.0    # below => Unknown (not enough evidence)
    classify_min_margin: float = 1.5   # top must beat runner-up by this, else ambiguous


@dataclass(frozen=True)
class Settings:
    # --- Upload limits ---
    max_upload_bytes: int = _env_int("PQG_MAX_UPLOAD_MB", 10) * 1024 * 1024
    max_batch_files: int = _env_int("PQG_MAX_BATCH_FILES", 20)
    # Refuse images with more pixels than this (decompression-bomb guard).
    # 50 MP comfortably covers modern phone cameras (12-48 MP).
    max_image_pixels: int = 50_000_000
    allowed_extensions: frozenset = field(
        default_factory=lambda: frozenset({".jpg", ".jpeg", ".png"})
    )

    # --- Storage ---
    storage_dir: Path = Path(os.environ.get("PQG_STORAGE_DIR", BACKEND_DIR / "storage"))

    # --- OCR ---
    # Optional explicit path to the tesseract binary; otherwise PATH is used.
    tesseract_cmd: str | None = os.environ.get("PQG_TESSERACT_CMD")

    # --- CORS (Vite dev server) ---
    cors_origins: tuple = ("http://localhost:5173", "http://127.0.0.1:5173")

    thresholds: Thresholds = field(default_factory=Thresholds)

    @property
    def originals_dir(self) -> Path:
        return self.storage_dir / "originals"

    @property
    def corrected_dir(self) -> Path:
        return self.storage_dir / "corrected"


settings = Settings()
