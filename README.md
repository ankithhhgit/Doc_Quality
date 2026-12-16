# Photo Quality Gate

A mobile-first web app that inspects photos of documents **before** they enter a business process. Every photo gets one verdict:

| Decision | Meaning |
|---|---|
| `ACCEPTED` | Every quality check passed. |
| `ACCEPTED_AFTER_CORRECTION` | Passed after the image was rotated upright (EXIF or text-orientation detection). The original is kept unchanged. |
| `REJECTED` | At least one problem. Each problem has a specific reason, the measured value, the threshold, and what to do about it. |

Accepted photos also get OCR text and an explainable document-type classification (Invoice, Bank statement, Identity document, Letter, Form or Unknown).

**Privacy:** all processing is local (OpenCV and Tesseract on the server). Images are never sent to an external service.

---

## Quick start

Requirements: Python 3.11+, Node 20+, and Tesseract with English and OSD data.

```bash
# 1. Tesseract (macOS; on Ubuntu: sudo apt install tesseract-ocr)
brew install tesseract

# 2. Backend
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000

# 3. Frontend (second terminal)
cd frontend
npm install
npm run dev            # open http://127.0.0.1:5173
```

**One-process demo:** run `npm run build` in `frontend/`, then start only the backend. FastAPI serves the built UI at **http://127.0.0.1:8000**.

**On a phone:** run `npm run dev` and open `http://<your-computer's-LAN-IP>:5173` on the same Wi-Fi. "Take photo" opens the rear camera through `<input capture="environment">`, which works over plain HTTP.

## Tests

```bash
cd backend
.venv/bin/python -m pytest -q            # 88 tests: validation, every check, orientation, OCR,
                                         # classifier, decision engine, API, evaluation
.venv/bin/python -m dataset.generate     # regenerate the labelled dataset (deterministic)
.venv/bin/python -m app.evaluation       # evaluation report in the terminal
.venv/bin/python -m dataset.stress       # 48 randomised images (not labelled; finds breaking points)

cd ../frontend
npm run lint && npm run build
npm run e2e                              # headless-Chrome smoke test (both servers running)
```

---

## Architecture

```
React (Vite, Tailwind, Lucide)                      FastAPI (sync endpoints, thread pool)
 ├─ Inspect: stat tiles, upload, result cards  ──►  POST /api/inspect        one image
 ├─ Detail drawer: images, OCR, checks              POST /api/inspect/batch  many images, per-item errors
 └─ Test evaluation: confusion matrix, table   ──►  GET  /api/evaluate       labelled dataset (cached)
     (at most 3 uploads in flight,                  GET  /api/results        in-memory results + stats
      one request per file)                         GET  /api/health         OpenCV/Tesseract status
                                                    GET  /api/images/{originals|corrected}/{id}
```

### Inspection pipeline (`backend/app/pipeline.py`)

```
upload → validate (extension, size, magic bytes, full decode, pixel cap) → save original as <uuid>.jpg|png
       → orientation: EXIF tag → Tesseract OSD (grayscale, then binarised retry) → OCR verification if unsure
       → save corrected copy
       → pixel checks on a ≤1000 px copy: boundary → blur, brightness, glare (uses page outline), resolution
       → OCR once (image_to_data: words + confidence)
       → readability + document presence (combine pixel and OCR evidence)
       → decision engine (root-cause suppression, priority order)
       → classification (accepted images only)
```

Every check returns the same `CheckResult` (`status` pass/warn/fail/inconclusive, `score`, `threshold`, `unit`, `message`, `fix`, `code`, `details`). The decision engine therefore never needs to know how a check works.

### Source files

| File | Purpose |
|---|---|
| `backend/app/main.py` | Routes, error handlers, early request-size limit, static frontend mount |
| `backend/app/config.py` | Every threshold and limit, each with its reasoning |
| `backend/app/validation.py` | Upload validation: extension, streamed size limit, magic bytes, decode, decompression-bomb guard |
| `backend/app/storage.py` | UUID file names; strict id/kind lookup (no path traversal) |
| `backend/app/imaging.py` | Decode, EXIF-safe conversion to OpenCV, resize, contrast stretch |
| `backend/app/orientation.py` | EXIF transpose, Tesseract OSD, binarised fallback, OCR verification |
| `backend/app/ocr.py` | Tesseract wrapper; degrades gracefully when Tesseract is missing |
| `backend/app/checks/blur.py` | Tile-based Laplacian variance + directional ratio (motion blur) |
| `backend/app/checks/brightness.py` | Mean + percentiles (p95 approximates the paper) |
| `backend/app/checks/glare.py` | Saturated connected blobs, judged by their overlap with the text area |
| `backend/app/checks/boundary.py` | Canny + contours + 4-corner polygon; paper-region fallback for cut-off pages |
| `backend/app/checks/resolution.py` | Dimensions + median character height in native pixels |
| `backend/app/checks/readability.py` | Letter-like marks vs words OCR reads confidently |
| `backend/app/checks/document.py` | Evidence score: page geometry + OCR words + text marks |
| `backend/app/decision.py` | Verdict, root-cause suppression, priority, recommended action |
| `backend/app/classifier.py` | Weighted keyword rules with minimum-score and margin gates |
| `backend/app/results_store.py` | Thread-safe, capped in-memory result store |
| `backend/app/evaluation.py` | Runs the dataset; confusion matrix, per-category and reason accuracy |
| `backend/dataset/synth.py` | Pillow renderer: fictional documents, backgrounds, degradations |
| `backend/dataset/generate.py` | The labelled dataset (`images/` + `labels.json`) |
| `backend/dataset/stress.py` | Randomised stress test |
| `frontend/src/App.jsx` | State, upload queue (3 in parallel), client-side validation |
| `frontend/src/api.js` | All HTTP calls and error-message extraction |
| `frontend/src/components/*` | Header, StatCards, UploadZone, ResultCard, ResultDetail, Evaluation |
| `frontend/src/lib/status.js` | Status vocabulary (colour + icon + label), number formatting |
| `frontend/e2e/smoke.mjs` | Browser smoke test |

---

## How each check works

| Check | Algorithm | Key thresholds (`config.py`) |
|---|---|---|
| **Blur** | Laplacian variance averaged over the sharpest 25% of *content* tiles (so a sparse page isn't penalised). Motion blur: 2nd-derivative variance in 4 directions; weakest ÷ strongest. | fail < 1000, warn < 2500; motion ratio < 0.15 |
| **Brightness** | Mean and percentiles of grayscale. p95 approximates the lit paper, so a white page on a dark desk isn't "too dark". | fail if p95 < 110 or mean < 55; warn if p95 < 150 or mean < 85 |
| **Glare** | Pixels ≥ 250 → morphological opening → connected components ≥ 0.2% of the page → share of the **text area** covered. Not glare if the page median is ≥ 248 (white scan). | fail ≥ 3% of text area; warn ≥ 1% |
| **Boundary** | Gray → contrast stretch → Gaussian blur → Canny(50, 150) → dilate → external contours → `approxPolyDP` → convex quad ≥ 15% of frame. Fallback: Otsu on bright, low-saturation pixels; a convex region touching 1–3 frame edges = cut off; 4 edges = **inconclusive**. | quad ≥ 15%; 3–15% = "move closer" |
| **Resolution** | Dimensions + median height of letter-shaped components (adaptive threshold) in native pixels. Not judged when there's too little text. | short side ≥ 480 px; characters ≥ 8 px (warn < 12) |
| **Readability** | ≥ 80 letter-like marks but < 5 confidently read words (or mean confidence < 50%) = unreadable. Little text is never a failure. | |
| **Document presence** | Evidence points: outline/cut-off page +2, ≥ 10 OCR words +2 (≥ 3: +1), text marks +1. ≥ 2 = document; 1 = "could not be verified"; 0 = not a document. Never claims "not a document" if darkness or blur could hide the evidence. | |

**About thresholds:** they're heuristics that depend on the image, not universal constants. The blur threshold was calibrated against OCR outcomes: Tesseract stopped reading 22 px body text at a focus score of about 1500, but 24–44 px text stayed readable at about 900. 1000 protects large-type documents, and OCR readability catches the borderline cases. With real customer photos, every threshold should be re-tuned on a labelled sample.

**Root-cause suppression:** a failure that another failure explains is not listed as a reason. For example, a blurry photo is also unreadable, but it reports only "blurry". Suppressed failures stay visible in the per-check metrics.

---

## Evaluation

The synthetic dataset has 21 fictional images (18 required + 3 edge cases): 4 clear (incl. a minimal-text page and an ID card), 3 blurry (incl. motion), 2 dark, 2 glare, 2 cropped, 2 low-resolution, 2 non-documents, 1 rotated (no EXIF), plus an EXIF upside-down photo, glare on an empty margin, and a white page on a very dark desk.

| | Predicted accept | Predicted reject |
|---|---|---|
| **Expected accept** | 8 | 0 |
| **Expected reject** | 0 | 13 |

**21/21 correct decisions, 21/21 correct reasons, 0 false accepts, 0 false rejects.** Thresholds were fixed before this dataset was generated, and it uses different random seeds from development.

**Stress test** (`dataset/stress.py`, 48 randomised images): 48/48 after fixing two bugs it found. Both now have regression tests:
1. OSD failed on a small page on a wood-grain desk → retry OSD on a binarised image.
2. Binarised OSD then said an upright ID card was upside down (confidence ≈ 7) → the fallback is always verified by OCR in a layout mode that can't read sideways text.

**Interpret with care:** both sets are synthetic. The generator and the checks share the author's assumptions about blur, glare and so on. Real phone photos (perspective, shadows, creases, real camera noise) are harder, so real-world accuracy has to be measured on labelled customer photos.

---

## Reliability and security

- **Validation:** extension allow-list; size limit enforced while streaming *and* early via `Content-Length` (413); magic bytes; full decode (422 for corrupted files); 50 MP cap against decompression bombs.
- **Paths:** files are stored as server-generated `<uuid4>.<ext>`. Lookups accept only `^[0-9a-f]{32}$` and two fixed folders.
- **Batches:** each file is isolated; one bad image returns an error item and the rest are still processed.
- **Missing Tesseract:** `/api/health` reports it, OCR and readability become `inconclusive` (never a rejection), and orientation falls back to EXIF.
- **Errors:** JSON `{"error": {"code", "message"}}`; unexpected errors are logged server-side and return a generic 500 (no stack traces).

## Known limitations

- **In-memory results:** lost on restart and not shared between worker processes. Next step: SQLite, then Postgres.
- **No storage retention:** uploaded originals and corrected copies stay in `backend/storage/` until deleted. Production needs a retention policy and encryption at rest.
- **No authentication or rate limiting:** required before any real deployment.
- **Orientation:** if OSD can't run at all (very little text), no rotation is attempted.
- **Perspective:** the page outline is detected but not warped flat. Strongly angled photos are judged as they are.
- **Classification:** English keyword rules; depends on OCR quality. With labelled data, a trained classifier would generalise better.
- **Synthetic evaluation only** (see above).

## Requirements coverage

| Requirement | Where |
|---|---|
| Single/multiple upload, drag and drop, camera capture, JPG/PNG, previews, per-image status, errors | `UploadZone.jsx`, `ResultCard.jsx`, `App.jsx` |
| Blur (Laplacian variance, score, configurable threshold) | `checks/blur.py`, `config.py` |
| Brightness (mean + distribution, dark detection, feedback) | `checks/brightness.py` |
| Glare (connected regions, not white paper, text area, configurable) | `checks/glare.py` |
| Boundary (gray, Gaussian, Canny, contours, cut-off, honest uncertainty) | `checks/boundary.py` |
| Resolution and readability (dimensions, OCR evidence, little text OK) | `checks/resolution.py`, `checks/readability.py` |
| Document presence (geometry + OCR, "could not be verified") | `checks/document.py` |
| EXIF + OSD orientation, corrected image shown, original preserved | `orientation.py`, `storage.py`, `ResultDetail.jsx` |
| ACCEPTED / REJECTED / ACCEPTED_AFTER_CORRECTION, specific reasons, multiple issues | `decision.py` |
| OCR + explainable classification, no forced labels | `ocr.py`, `classifier.py` |
| Dashboard, results, details, evaluation screens; responsive; derived stats | `frontend/src/components/*` |
| ≥ 18 synthetic images, labels JSON, confusion matrix, per-category, honest reporting | `dataset/`, `evaluation.py`, `Evaluation.jsx` |
| `POST /api/inspect`, `POST /api/inspect/batch`, `GET /api/health`, `GET /api/evaluate` | `main.py` |
| Validation, size limits, corrupted images, missing Tesseract, batch isolation, safe paths, local only | `validation.py`, `storage.py`, `ocr.py`, `main.py` |
