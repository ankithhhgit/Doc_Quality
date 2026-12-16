"""HTTP routes for the KYC layer (mounted by app/main.py).

    GET    /api/kyc/document-types                 supported + planned types
    GET    /api/kyc/workflows                      configured workflows
    GET    /api/kyc/evaluate                       labelled KYC test-set metrics
    POST   /api/applications                       create {workflow_id, reference?}
    GET    /api/applications                       list (summaries)
    GET    /api/applications/{id}                  consolidated report
    DELETE /api/applications/{id}                  delete it and its images
    POST   /api/applications/{id}/documents        upload one document
    POST   /api/applications/{id}/documents/{doc}/replace    re-upload
    POST   /api/applications/{id}/documents/{doc}/reprocess  re-run on stored image
    DELETE /api/applications/{id}/documents/{doc}
"""
from fastapi import APIRouter, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from .. import storage
from ..validation import validate_upload
from . import registry
from .applications import NotFound, build_report, process_document, reprocess, store, summary
from .workflow import describe_workflow

router = APIRouter()


class CreateApplication(BaseModel):
    workflow_id: str = Field(max_length=64)
    reference: str | None = Field(default=None, max_length=60,
                                  description="Optional internal reference. Do not put personal data here.")


def _get(app_id: str) -> dict:
    try:
        return store.get(app_id)
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/api/kyc/document-types")
def document_types():
    return registry.describe()


@router.get("/api/kyc/workflows")
def list_workflows():
    return {"workflows": [describe_workflow(w) for w in registry.workflows().values()]}


@router.get("/api/kyc/evaluate")
def kyc_evaluate(refresh: bool = False):
    from .evaluation import get_kyc_evaluation
    try:
        return get_kyc_evaluation(refresh=refresh)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc))


@router.post("/api/applications", status_code=201)
def create_application(body: CreateApplication):
    try:
        app = store.create(body.workflow_id, body.reference)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return build_report(app)


@router.get("/api/applications")
def list_applications():
    return {"applications": [summary(a) for a in store.list()]}


@router.get("/api/applications/{app_id}")
def get_application(app_id: str):
    return build_report(_get(app_id))


@router.delete("/api/applications/{app_id}")
def delete_application(app_id: str):
    _get(app_id)
    store.delete(app_id)
    return {"deleted": app_id}


def _ingest(app_id: str, file: UploadFile, replace_id: str | None = None) -> dict:
    _get(app_id)                                     # 404 before doing any work
    image = validate_upload(file.filename, file.file)
    image_id = storage.new_image_id()
    storage.save_original(image_id, image.data, image.fmt)
    doc = process_document(image_id, image.data, image.display_name, image.fmt, image.width, image.height)
    try:
        app = store.put_document(app_id, doc, replace_id=replace_id)
    except NotFound as exc:
        storage.delete_image(image_id)
        raise HTTPException(status_code=404, detail=str(exc))
    report = build_report(app)
    document = next(d for d in report["documents"] if d["id"] == doc["id"])
    return {"document": document, "application": report}


@router.post("/api/applications/{app_id}/documents", status_code=201)
def upload_document(app_id: str, file: UploadFile = File(...)):
    return _ingest(app_id, file)


@router.post("/api/applications/{app_id}/documents/{doc_id}/replace")
def replace_document(app_id: str, doc_id: str, file: UploadFile = File(...)):
    app = _get(app_id)
    if not any(d["id"] == doc_id for d in app["documents"]):
        raise HTTPException(status_code=404, detail="Document not found.")
    return _ingest(app_id, file, replace_id=doc_id)


@router.post("/api/applications/{app_id}/documents/{doc_id}/reprocess")
def reprocess_document(app_id: str, doc_id: str):
    _get(app_id)
    try:
        return {"application": build_report(reprocess(app_id, doc_id))}
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.delete("/api/applications/{app_id}/documents/{doc_id}")
def delete_document(app_id: str, doc_id: str):
    _get(app_id)
    try:
        return {"application": build_report(store.remove_document(app_id, doc_id))}
    except NotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc))
