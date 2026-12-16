# Photo Quality Gate

A mobile-first web app that inspects photos of documents **before** they enter a business process. Every photo gets one verdict:

| Decision | Meaning |
|---|---|
| `ACCEPTED` | Every quality check passed. |
| `ACCEPTED_AFTER_CORRECTION` | Passed after the image was rotated upright (EXIF or text-orientation detection). The original is kept unchanged. |
| `REJECTED` | At least one problem. Each problem has a specific reason, the measured value, the threshold, and what to do about it. |

Accepted photos also get OCR text and an explainable document-type classification (Invoice, Bank statement, Identity document, Letter, Form or Unknown).

**KYC layer (Indian documents):** a second layer checks whether a document actually *contains* the required information, and whether an application has *all* the documents a workflow needs. It covers PAN, Aadhaar, passport, driving licence, voter ID and Form 60, with multi-document applications, a configurable bank-account workflow and cross-document checks. Image quality passing never means the document is complete. See [KYC layer](#kyc-layer-document-completeness-and-applications).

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
.venv/bin/python -m pytest -q            # 188 tests: the original 88 (quality gate) + 100 for the KYC layer
.venv/bin/python -m dataset.generate     # regenerate the labelled dataset (deterministic)
.venv/bin/python -m app.evaluation       # evaluation report in the terminal
.venv/bin/python -m dataset.stress       # 48 randomised images (not labelled; finds breaking points)
.venv/bin/python -m dataset.kyc_generate # regenerate the labelled KYC set (25 documents, 18 applications)
.venv/bin/python -m app.kyc.evaluation   # KYC evaluation report in the terminal

cd ../frontend
npm run lint && npm run build
npm run e2e                              # headless-Chrome smoke test (both servers running)
npm run e2e:kyc                          # browser test of the KYC application flow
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
                                                    GET  /api/images/{originals|corrected|redacted}/{id}
 └─ Applications (KYC): create/select,         ──►  POST /api/applications              {workflow_id}
    requirements, documents, consistency,           GET  /api/applications[/{id}]        consolidated report
    document drawer with field boxes                POST /api/applications/{id}/documents            upload
                                                    POST .../documents/{doc}/replace | /reprocess
                                                    DELETE /api/applications/{id}[/documents/{doc}]
                                                    GET  /api/kyc/document-types | /workflows | /evaluate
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

## KYC layer: document completeness and applications

The quality gate answers "is this photo usable?". The KYC layer answers "does this document contain what we need, and does the application have everything the workflow requires?". It sits **on top of** the existing pipeline and never inside it. `pipeline.inspect_image_full()` returns the same quality result as before, plus the OCR words with their positions.

```
photo ─► quality gate (unchanged) ─► A. image quality      ACCEPTED / REJECTED
           │ OCR words + boxes
           ▼
        identify (schema keywords) ─► extract fields (label / layout / format)
           ─► re-read identifiers ─► validate ─► B. completeness  C. field validation
                                                      ▼
                                          document status (one per upload)
application = many uploads ─► workflow requirements (any-of) ─► D. application status
                          └─► cross-document consistency       E. external verification: NOT_STARTED
```

### Five decisions, kept separate

| | Decision | Values |
|---|---|---|
| A | Image quality (existing) | `ACCEPTED`, `ACCEPTED_AFTER_CORRECTION`, `REJECTED` |
| B | Document completeness | required fields present and readable: `COMPLETE` / `INCOMPLETE` |
| C | Field validation | formats and plausibility: `PASSED` / `REVIEW` / `FAILED` |
| — | **Document status** | `QUALITY_FAILED`, `DOCUMENT_UNIDENTIFIED`, `EXTRACTION_INCOMPLETE`, `VALIDATION_FAILED`, `NEEDS_REVIEW`, `DOCUMENT_COMPLETE` |
| D | **Application status** | `INCOMPLETE`, `ACTION_REQUIRED`, `VALIDATION_FAILED`, `NEEDS_REVIEW`, `READY_FOR_VERIFICATION` |
| E | External verification | always `NOT_STARTED`: no integration exists (see below) |

There is deliberately **no `KYC_APPROVED`**. `READY_FOR_VERIFICATION` means "the documents are complete and consistent, so verify them with the issuers". Every decision carries an explanation and a next action.

### Supported and unsupported document types

Supported means identification, field extraction, validation and tests all exist. Each type is one JSON schema in `backend/app/kyc/config/documents/`.

| Type | Versions handled | Required fields | Validation |
|---|---|---|---|
| PAN card | labelled layout | PAN, name, date of birth | format, 4th-character holder type (fact used by the workflow) |
| Aadhaar (proof of possession) | card front, card back, letter / e-Aadhaar | front: name, DOB or year of birth, number · back: address, number | masked `XXXX XXXX 1234` expected; unmasked numbers: Verhoeff checksum, then flagged for redaction |
| Passport | data page, last page (address) | data page: number, surname, given names, DOB, expiry · last page: address | format, MRZ check digits (ICAO 9303) cross-check, expiry as a fact |
| Driving licence | smart card | number, name, DOB, valid till | `SS RR YYYY NNNNNNN` with state code and plausible year |
| Voter ID (EPIC) | DOB version, older "age as on" version | EPIC, name, DOB **or** age | `AAA9999999`, voter age 18+ |
| Form 60 | printed form | name, DOB, address | — |

**Not supported yet** (listed in `config/planned_documents.json`, shown in the UI as "manual"): NREGA job card, NPR letter, ration card, Class 10/12 and university marksheets, degree certificates, bank statements, passbooks, cancelled cheques, Form 16, salary slips and utility bills. Uploads of these are reported as `DOCUMENT_UNIDENTIFIED` and routed to manual review. No claim is made about them.

### Field extraction (`kyc/extract.py`, `kyc/layout.py`, `kyc/reread.py`)

Every field returns its value, a normalised value, OCR confidence, a bounding box, the extraction method, the validation result, an explanation, a review flag and one of six statuses: `extracted`, `missing`, `unreadable`, `low_confidence`, `invalid_format` or `ambiguous`.

- **Label and layout:** a value is looked for to the right of its label, or **below it in the same column**. The column is found from the word x-positions, because passports and licences print "Date of birth  Valid till" on one row with the values underneath. Labels on the same visual row count as neighbours even when Tesseract splits them into separate lines.
- **Format:** identifiers are matched by pattern, with **position-forced fixes only** (an `O` in a digit-only slot becomes `0`). Every fix is recorded, and confidence drops until the fix is confirmed.
- **Nothing is reconstructed.** A PAN showing 6 of its 10 characters is `unreadable (partial)`, never completed.
- **Re-reads:** each identifier crop is OCR'd again at four scales.
  - A re-read that fits the format *as read*, without coercion, and disagrees with the first reading makes the field `ambiguous`.
  - A re-read that reads a fixed character directly confirms the fix.
  - Coerced re-reads are never treated as evidence.
- **Known confusions:** in testing, Tesseract read a clearly printed `Q` as `O` with 99% character confidence, and every re-read agreed. No confidence score can catch that, so `config/ocr_confusions.json` lists the confusion with its evidence, and an `O` in a letter position of an identifier goes to a human.
- **MRZ:** compared with the printed passport fields only when all three check digits verify. In the test set, this caught a real misread of the printed number (5 read as 6).

### Workflow: individual bank account (`config/workflows/individual_bank_account.json`)

Workflows are configuration, separate from schemas. A requirement is satisfied by **any one** of its alternatives, and several images of one type are combined (Aadhaar front + back; passport data page + last page).

| Requirement | Accepted | Rule source |
|---|---|---|
| PAN or Form 60 | PAN card (individual holder type `P`) or Form 60 | RBI KYC Direction para 16(b) |
| Proof of identity and address (OVD) | Aadhaar (masked), passport (not expired, with address page), driving licence (not expired), voter ID; NREGA job card and NPR letter accepted by policy but manual | para 3(a)(xiv), para 16(ab) |

Eligibility rules (expiry, Aadhaar masking, PAN holder type) live in the workflow, not the schema: "is this a valid passport?" and "does this bank accept an expired one?" are different questions.

**RBI references:** RBI Master Direction – Know Your Customer (KYC) Direction, 2016, as updated on 14 August 2025, <https://www.rbi.org.in/Scripts/BS_ViewMasDirections.aspx?id=11566>.
- Para 3(a)(xiv) defines OVDs: passport, driving licence, proof of possession of Aadhaar number, voter's identity card, NREGA job card, NPR letter.
- Para 16(b) requires "the Permanent Account Number or the equivalent e-document thereof or Form No. 60".
- Para 16(ab) accepts proof of possession of Aadhaar where offline verification cannot be carried out, or any OVD containing identity and address.
- Para 16, Explanation 1 requires the customer to redact the Aadhaar number where authentication is not required.

Banks apply their own board-approved KYC policies. This configuration is a demonstration, not legal advice, and expiry checks are a policy choice, not a quotation of the Direction.

### Applications (`kyc/applications.py`)

- One application holds many documents uploaded over separate requests. It is stored in memory and written through to `storage/applications/APP-XXXXXXXX.json`, so it survives restarts. IDs are random, not sequential, so they can't be guessed.
- **Replace** keeps the document slot and increments its version. **Reprocess** re-runs the checks on the stored image. **Delete** removes the document's images too, and deleting an application removes everything.
- **Duplicates:** the same file, or the same identifier on the same document version, is a *note*. It is ignored, and nothing blocks. Two *different* identifiers of one type in one application (for example two PAN numbers) are an **identity conflict**, which sends the application to human review.
- **Consistency:** names, DOB, father's/relative's name and address are compared across documents.
  - After normalising case, spacing, punctuation and honorifics, initials, a missing middle name and close spellings (transliteration) are *minor variations*. They are shown but don't block.
  - Clear name, DOB or father's-name differences go to review with both values shown. The system never picks one.
  - An address difference is informational.

### Privacy and retention

- **Masking:** PAN, Aadhaar, passport, licence and EPIC numbers are masked before they leave the KYC layer. Unmasked values exist only in memory during the request, and are stored only as a keyed HMAC fingerprint, used for duplicate detection.
- **Logs:** a log filter masks PAN, Aadhaar and account-number patterns.
- **Redacted images:** the UI shows a redacted display copy with identifier regions blacked out, so the photo doesn't undo the text masking. A "reveal" toggle shows the unredacted image so a reviewer can confirm a flagged character. **This prototype has no authentication**, so production needs a reviewer role and audit logging for that view.
- **Full Aadhaar numbers:** never displayed or stored. An image showing one is deleted immediately after processing, and the workflow asks for a masked copy (para 16, Explanation 1).
- **What is stored:** no raw OCR text is stored for KYC documents. `PQG_KYC_RETAIN_IMAGES=0` deletes every image right after processing.
- **External services:** no data is sent anywhere. No external LLM or API is used, and no Aadhaar authentication is performed.

### External verification: not implemented

Checking a PAN with the Income Tax Department, an Aadhaar via UIDAI offline XML, or documents via DigiLocker all need separate, explicitly authorised integrations with consent handling. None exist here, so decision E is always `NOT_STARTED`. **A format match is not proof that a document is genuine or belongs to the applicant.**

### KYC evaluation

On a labelled synthetic set (`dataset/kyc`): 25 document photos of fictional people, all marked SPECIMEN, and 18 applications. The figures come from `python -m app.kyc.evaluation`.

| Metric | Result |
|---|---|
| Field extraction accuracy | 65/67 (97.0%) |
| **Silent field errors** (wrong value marked `extracted`) | **0/67** |
| Wrong fields sent to review | 2/2 |
| Completeness judged correctly | 22/22 |
| Cross-document comparisons correct | 40/40 |
| Document: false accepts / false rejects / sent to review | 0/6 · 0/19 · 2/19 |
| Application: false accepts / false rejects / sent to review | 0/11 · 0/7 · 2/7 |
| Exact document status · application status | 23/25 · 16/18 |

The two documents sent to review are both **genuine OCR misreads that were caught**: the `Q`→`O` PAN, and the passport number whose MRZ and re-reads disagree with the printed reading. The two applications sent to review use that PAN.

**Before the Phase 9 fixes**, on the first run of the set, two fields were silently wrong, there was 1 application false accept, and 5 complete documents were rejected or sent to review. The fixes were: re-read verification, the known-confusion rule, OCR-tolerant labels, labels split across lines, and the duplicate-versus-conflict distinction. One label was corrected along the way: a second photo of the *same* PAN is harmless, so it is a note and not `ACTION_REQUIRED`. A new scenario with two *different* PANs tests the real conflict.

**These are clean renders of fictional documents.** They show the logic works as designed. They are not an estimate of real-world accuracy on phone photos of real cards, which would need a consented, labelled real-world set.

### KYC limitations

- **Systematic OCR confusions** beyond those listed in `ocr_confusions.json` can still produce a wrong identifier that looks reliable. Real deployments need a second OCR engine, or verification with the issuer.
- **Layouts** are simplified approximations, with no emblems or security features. Real cards (older PAN designs without labels, regional-language text, Aadhaar QR codes) are not handled.
- **Authenticity:** forgery and tampering are not detected. Signatures and photos are not checked, and photo-to-person matching is out of scope.
- **Persistence:** single process; JSON files per application. Production would need a database, encryption at rest, retention schedules and authentication.
- **One workflow:** only one is configured. College admission and employee onboarding would be new workflow files, with new schemas for marksheets and similar documents.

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
| KYC: schema registry, field extraction with statuses, versions | `kyc/registry.py`, `kyc/config/documents/*.json`, `kyc/extract.py`, `kyc/layout.py`, `kyc/reread.py` |
| KYC: per-document decisions (A, B, C) | `kyc/document.py`, `kyc/validators.py`, `kyc/normalise.py` |
| KYC: applications, replace/reprocess/delete, duplicates, consistency, D and E | `kyc/applications.py`, `kyc/consistency.py`, `kyc/workflow.py`, `kyc/api.py` |
| KYC: masking, redaction, retention | `kyc/masking.py`, `kyc/redact.py` |
| KYC: frontend | `frontend/src/components/kyc/*`, `lib/kyc.js` |
| KYC: labelled set, metrics, tests | `dataset/kyc_synth.py`, `dataset/kyc_generate.py`, `kyc/evaluation.py`, `tests/test_kyc_*.py`, `e2e/kyc.mjs` |
