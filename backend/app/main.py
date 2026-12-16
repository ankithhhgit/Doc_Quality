"""FastAPI application: routes, CORS and error handling.

Endpoints are plain `def` (not `async def`) on purpose: image processing is
CPU-bound, and FastAPI runs sync endpoints in a thread pool so one slow image
does not block the event loop for other requests.
"""
import logging
import time

import cv2
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import storage
from .config import BACKEND_DIR, settings
from .evaluation import get_evaluation
from .kyc.api import router as kyc_router
from .kyc.masking import install_log_masking
from .ocr import tesseract_status
from .pipeline import inspect_image
from .results_store import store
from .validation import ImageValidationError, validate_upload

logger = logging.getLogger("pqg")
install_log_masking()   # PAN / Aadhaar / account numbers never reach the logs unmasked

app = FastAPI(title="Photo Quality Gate", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=list(settings.cors_origins),
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


# ---------- Early request-size limit ----------

@app.middleware("http")
async def reject_oversized_requests(request: Request, call_next):
    """Refuse oversized uploads from the Content-Length header, before the body is read.

    The per-file streaming check in validation.py still applies (and covers
    chunked uploads with no Content-Length), but by then the multipart parser has
    already spooled the body to disk. In production, also cap the body size at
    the reverse proxy (e.g. nginx client_max_body_size).
    """
    path = request.url.path
    if request.method == "POST" and (path.startswith("/api/inspect") or path.startswith("/api/applications/")):
        files = settings.max_batch_files if path.endswith("/batch") else 1
        limit = files * settings.max_upload_bytes + 1024 * 1024   # + 1 MB multipart overhead
        length = request.headers.get("content-length", "")
        if length.isdigit() and int(length) > limit:
            return JSONResponse(status_code=413, content=_error_body(
                "request_too_large", f"Upload exceeds the {limit // (1024 * 1024)} MB request limit."))
    return await call_next(request)


# ---------- Error handling ----------

def _error_body(code: str, message: str) -> dict:
    return {"error": {"code": code, "message": message}}


@app.exception_handler(ImageValidationError)
def _validation_error_handler(_: Request, exc: ImageValidationError):
    return JSONResponse(status_code=exc.status_code, content=_error_body(exc.code, exc.message))


@app.exception_handler(Exception)
def _unexpected_error_handler(_: Request, exc: Exception):
    # Log the detail server-side; never leak stack traces to the client.
    logger.error("Unhandled error: %s", exc, exc_info=exc)
    return JSONResponse(status_code=500, content=_error_body("internal_error", "Unexpected server error."))


# ---------- Core processing ----------

def process_upload(upload: UploadFile) -> dict:
    """Validate, store and (from Stage 2 on) inspect one image.

    Raises ImageValidationError for client errors.
    """
    started = time.perf_counter()
    image = validate_upload(upload.filename, upload.file)
    image_id = storage.new_image_id()
    storage.save_original(image_id, image.data, image.fmt)
    inspection = inspect_image(image_id, image.data)
    result = {
        "id": image_id,
        "filename": image.display_name,
        "format": image.fmt,
        "width": image.width,
        "height": image.height,
        "size_bytes": len(image.data),
        "original_url": f"/api/images/originals/{image_id}",
        "corrected_url": f"/api/images/corrected/{image_id}",
        **inspection,
        "processing_ms": round((time.perf_counter() - started) * 1000),
        "inspected_at": time.time(),
    }
    store.add(result)
    return result


# ---------- Routes ----------

@app.get("/api/health")
def health():
    ocr = tesseract_status()
    return {
        "status": "ok",
        "opencv_version": cv2.__version__,
        "ocr": ocr,
        "limits": {
            "max_upload_mb": settings.max_upload_bytes // (1024 * 1024),
            "max_batch_files": settings.max_batch_files,
            "allowed_extensions": sorted(settings.allowed_extensions),
        },
    }


@app.post("/api/inspect")
def inspect(file: UploadFile = File(...)):
    return process_upload(file)


@app.post("/api/inspect/batch")
def inspect_batch(files: list[UploadFile] = File(...)):
    if len(files) > settings.max_batch_files:
        raise HTTPException(
            status_code=400,
            detail=f"Too many files: {len(files)} (maximum {settings.max_batch_files}).",
        )

    results = []
    for upload in files:
        # One bad image must never fail the whole batch.
        try:
            results.append({"status": "ok", "result": process_upload(upload)})
        except ImageValidationError as exc:
            results.append({
                "status": "error",
                "filename": upload.filename,
                **_error_body(exc.code, exc.message),
            })
        except Exception as exc:
            logger.exception("Batch item failed: %s", exc)
            results.append({
                "status": "error",
                "filename": upload.filename,
                **_error_body("internal_error", "Unexpected error while processing this image."),
            })

    succeeded = sum(r["status"] == "ok" for r in results)
    return {"total": len(results), "succeeded": succeeded,
            "failed": len(results) - succeeded, "items": results}


@app.get("/api/results")
def list_results():
    """Results inspected since the server started (in-memory, newest first)."""
    items = store.list()
    accepted = sum(r["decision"] != "REJECTED" for r in items)
    return {
        "stats": {
            "total": len(items),
            "accepted": accepted,
            "rejected": len(items) - accepted,
            "accepted_after_correction": sum(r["decision"] == "ACCEPTED_AFTER_CORRECTION" for r in items),
            "acceptance_rate": round(100 * accepted / len(items), 1) if items else None,
        },
        "items": items,
    }


@app.get("/api/evaluate")
def evaluate(refresh: bool = False):
    """Run the labelled synthetic dataset through the real pipeline (~20 s; cached)."""
    try:
        return get_evaluation(refresh=refresh)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@app.get("/api/images/{kind}/{image_id}")
def get_image(kind: str, image_id: str):
    path = storage.find_image(kind, image_id)
    if path is None:
        raise HTTPException(status_code=404, detail="Image not found.")
    return FileResponse(path)


app.include_router(kyc_router)


# ---------- Optional: serve the built frontend (single-process demo) ----------
# After `npm run build` in frontend/, `uvicorn app.main:app` serves the whole app
# at http://127.0.0.1:8000. Mounted last so every /api route above takes priority.
_FRONTEND_DIST = BACKEND_DIR.parent / "frontend" / "dist"
if _FRONTEND_DIST.is_dir():
    app.mount("/", StaticFiles(directory=_FRONTEND_DIST, html=True), name="frontend")
