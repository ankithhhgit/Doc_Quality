"""Multi-document applications: one customer, one workflow, many uploads.

Storage: an in-memory dict, written through to one JSON file per application
(storage/applications/APP-XXXXXXXX.json), so state survives separate requests
AND server restarts without a database. Same trade-offs as the existing results
store: single process only; production would use Postgres.

What is stored per document: the quality verdict, the extracted fields (with
identifiers masked + a keyed fingerprint), and decisions. NOT stored: raw OCR
text, unmasked identifiers. Images stay on local disk until the document or
application is deleted (or are deleted at once with PQG_KYC_RETAIN_IMAGES=0).

The report (status, requirements, consistency) is recomputed from the stored
documents on every read, so it can never go stale after a replace or delete.
"""
import hashlib
import json
import os
import re
import secrets
import threading
import time

from .. import storage
from ..config import settings
from .consistency import check_consistency
from .document import evaluate_document
from .masking import mask_text
from .registry import workflows
from .workflow import evaluate_requirements

_ID = re.compile(r"^APP-[A-Z2-7]{8}$")
_DOC_ID = re.compile(r"^DOC-[A-Z2-7]{8}$")
RETAIN_IMAGES = os.environ.get("PQG_KYC_RETAIN_IMAGES", "1") != "0"


class NotFound(Exception):
    pass


def _new_id(prefix: str) -> str:
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567"
    return prefix + "".join(secrets.choice(alphabet) for _ in range(8))


def valid_app_id(app_id: str) -> bool:
    return bool(_ID.fullmatch(app_id or ""))


class ApplicationStore:
    def __init__(self):
        self._apps: dict[str, dict] = {}
        self._lock = threading.RLock()
        self._loaded = False

    @property
    def dir(self):
        return settings.storage_dir / "applications"

    def _load(self):
        if self._loaded:
            return
        self._loaded = True
        if self.dir.is_dir():
            for path in self.dir.glob("APP-*.json"):
                try:
                    app = json.loads(path.read_text())
                    self._apps[app["id"]] = app
                except (OSError, ValueError, KeyError):
                    continue           # a corrupt file must not stop the server

    def _save(self, app: dict):
        self.dir.mkdir(parents=True, exist_ok=True)
        tmp = self.dir / f".{app['id']}.tmp"
        tmp.write_text(json.dumps(app))
        os.replace(tmp, self.dir / f"{app['id']}.json")      # atomic on POSIX

    # ---- applications ----
    def create(self, workflow_id: str, reference: str | None = None) -> dict:
        if workflow_id not in workflows():
            raise ValueError(f"Unknown workflow '{workflow_id}'.")
        now = time.time()
        app = {"id": _new_id("APP-"), "workflow_id": workflow_id,
               "reference": (reference or "").strip()[:60] or None,
               "created_at": now, "updated_at": now, "documents": []}
        with self._lock:
            self._load()
            self._apps[app["id"]] = app
            self._save(app)
        return app

    def get(self, app_id: str) -> dict:
        with self._lock:
            self._load()
            app = self._apps.get(app_id) if valid_app_id(app_id) else None
            if app is None:
                raise NotFound("Application not found.")
            return json.loads(json.dumps(app))                 # a copy: callers can't mutate state

    def list(self) -> list[dict]:
        with self._lock:
            self._load()
            return sorted((json.loads(json.dumps(a)) for a in self._apps.values()),
                          key=lambda a: a["created_at"], reverse=True)

    def delete(self, app_id: str):
        with self._lock:
            app = self.get(app_id)
            for d in app["documents"]:
                storage.delete_image(d["image_id"])
            self._apps.pop(app_id, None)
            (self.dir / f"{app_id}.json").unlink(missing_ok=True)

    # ---- documents ----
    def put_document(self, app_id: str, doc: dict, replace_id: str | None = None) -> dict:
        with self._lock:
            app = self._apps.get(app_id)
            if app is None:
                raise NotFound("Application not found.")
            if replace_id:
                idx = next((i for i, d in enumerate(app["documents"]) if d["id"] == replace_id), None)
                if idx is None:
                    raise NotFound("Document not found.")
                old = app["documents"][idx]
                storage.delete_image(old["image_id"])
                doc["id"] = old["id"]
                doc["uploaded_at"] = old["uploaded_at"]
                doc["versions"] = old.get("versions", 1) + 1
                app["documents"][idx] = doc
            else:
                app["documents"].append(doc)
            app["updated_at"] = time.time()
            self._save(app)
            return json.loads(json.dumps(app))

    def remove_document(self, app_id: str, doc_id: str) -> dict:
        with self._lock:
            app = self._apps.get(app_id)
            if app is None:
                raise NotFound("Application not found.")
            doc = next((d for d in app["documents"] if d["id"] == doc_id), None)
            if doc is None:
                raise NotFound("Document not found.")
            storage.delete_image(doc["image_id"])
            app["documents"].remove(doc)
            app["updated_at"] = time.time()
            self._save(app)
            return json.loads(json.dumps(app))

    def clear(self):
        with self._lock:
            self._apps.clear()
            self._loaded = True


store = ApplicationStore()


# ------------------------------------------------------------ processing --

def process_document(image_id: str, data: bytes, filename: str, fmt: str, width: int, height: int) -> dict:
    """Run the existing quality pipeline, then the KYC layer, for one image."""
    from ..pipeline import inspect_image_full
    started = time.perf_counter()
    inspection, ocr = inspect_image_full(image_id, data)
    kyc = evaluate_document(inspection, ocr)

    retained = RETAIN_IMAGES
    aadhaar = kyc["fields"].get("aadhaar_number")
    if aadhaar and aadhaar["facts"].get("masked") is False:
        retained = False           # never keep an image showing a full Aadhaar number
    redacted_regions = 0
    if retained:
        corrected = storage.find_image("corrected", image_id)
        if corrected:
            from PIL import Image
            from .redact import redact
            with Image.open(corrected) as im:
                copy, redacted_regions = redact(im, kyc["fields"], ocr.tokens if ocr.available else [])
            storage.save_redacted(image_id, copy)
    else:
        storage.delete_image(image_id)

    return {
        "id": _new_id("DOC-"),
        "image_id": image_id,
        "filename": filename, "format": fmt, "width": width, "height": height,
        "sha256": hashlib.sha256(data).hexdigest(),
        "uploaded_at": time.time(), "processed_at": time.time(),
        "versions": 1,
        "image_retained": retained,
        "redacted_regions": redacted_regions,
        "inspection": {   # the quality verdict - without OCR text
            "decision": inspection["decision"], "summary": inspection["summary"],
            "recommended_action": inspection["recommended_action"], "reasons": inspection["reasons"],
            "warnings": inspection["warnings"], "checks": inspection["checks"],
            "orientation": inspection["orientation"],
            "ocr": {k: v for k, v in inspection["ocr"].items() if k != "text"},
        },
        "kyc": kyc,
        "processing_ms": round((time.perf_counter() - started) * 1000),
    }


def reprocess(app_id: str, doc_id: str) -> dict:
    app = store.get(app_id)
    doc = next((d for d in app["documents"] if d["id"] == doc_id), None)
    if doc is None:
        raise NotFound("Document not found.")
    data = storage.read_original(doc["image_id"])
    if data is None:
        raise NotFound("The original image is no longer stored (deleted for privacy); upload it again.")
    image_id = storage.new_image_id()
    storage.save_original(image_id, data, doc["format"])
    new = process_document(image_id, data, doc["filename"], doc["format"], doc["width"], doc["height"])
    return store.put_document(app_id, new, replace_id=doc_id)


# ------------------------------------------------------------ report --

FIELD_LABELS = {"name": "Name", "dob": "Date of birth", "father_name": "Father's / relative's name",
                "address": "Address"}
APP_STATUSES = ("INCOMPLETE", "ACTION_REQUIRED", "VALIDATION_FAILED", "NEEDS_REVIEW", "READY_FOR_VERIFICATION")


def _mark_duplicates(docs: list[dict]) -> None:
    """First upload wins; later copies point at it. Recomputed on every read,
    so deleting the original automatically promotes the copy."""
    seen_hash, seen_id = {}, {}
    for d in docs:
        d["duplicate_of"] = None
        k = d["kyc"]
        if d["sha256"] in seen_hash:
            d["duplicate_of"], d["duplicate_reason"] = seen_hash[d["sha256"]], "Same image file uploaded again."
            continue
        seen_hash[d["sha256"]] = d["id"]
        id_fields = [f for f in k["fields"].values() if f.get("fingerprint")]
        if k["document_type"] and id_fields and k.get("version"):
            key = (k["document_type"], k["version"]["id"], id_fields[0]["fingerprint"])
            if key in seen_id:
                d["duplicate_of"] = seen_id[key]
                d["duplicate_reason"] = f"Same {k['document_name']} ({id_fields[0]['label']} {id_fields[0]['normalised']}) already uploaded."
            else:
                seen_id[key] = d["id"]


def _identity_conflicts(active: list[dict]) -> list[dict]:
    """Two different identifiers of the same type in one application (e.g. two
    different PAN numbers) - unlike a duplicate, this must be resolved by a
    person: one person should hold one PAN, and a mix-up of documents from two
    people looks exactly like this."""
    by_type: dict = {}
    for d in active:
        k = d["kyc"]
        for f in k.get("fields", {}).values():
            if f.get("fingerprint") and f["status"] in ("extracted", "low_confidence"):
                by_type.setdefault(k["document_type"], {}).setdefault(f["fingerprint"], []).append((d, f))
    out = []
    for doc_type, prints in by_type.items():
        if len(prints) > 1:
            entries = [v[0] for v in prints.values()]
            # Values are already masked; mask_text again as defence in depth.
            shown = [mask_text(str(f["normalised"])) for _, f in entries]
            out.append({
                "document_type": doc_type, "field": entries[0][1]["label"],
                "documents": [{"id": d["id"], "name": d["kyc"]["document_name"], "value": v}
                              for (d, _), v in zip(entries, shown)],
                "explanation": f"{len(prints)} different {entries[0][1]['label']} values in one application "
                               f"({', '.join(shown)}). Confirm which document belongs to the applicant.",
            })
    return out


def _public_doc(app_id: str, d: dict) -> dict:
    out = {k: v for k, v in d.items() if k not in ("sha256", "image_id")}
    if d.get("image_retained"):
        # Shown by default: identifiers blacked out. The unredacted copies are for
        # a reviewer confirming a flagged character (production: behind a
        # reviewer role + audit log; this prototype has no authentication).
        out["redacted_url"] = f"/api/images/redacted/{d['image_id']}"
        out["original_url"] = f"/api/images/originals/{d['image_id']}"
        out["corrected_url"] = f"/api/images/corrected/{d['image_id']}"
    for f in out["kyc"].get("fields", {}).values():
        f.pop("fingerprint", None)
    return out


def build_report(app: dict) -> dict:
    wf = workflows()[app["workflow_id"]]
    docs = app["documents"]
    _mark_duplicates(docs)
    active = [d for d in docs if not d["duplicate_of"]]

    requirements = evaluate_requirements(wf, active)
    used = {i for r in requirements for o in r["options"] for i in o["documents"]}
    readable = [d for d in active if d["kyc"]["status"] in ("DOCUMENT_COMPLETE", "NEEDS_REVIEW", "VALIDATION_FAILED")]
    consistency = check_consistency(readable, wf.get("consistency", {}).get("blocking", []))

    conflicts = _identity_conflicts(active)
    actions, review, notes = [], [], []
    for d in active:
        k = d["kyc"]
        label = k["document_name"] or d["filename"]
        if k["status"] in ("QUALITY_FAILED", "EXTRACTION_INCOMPLETE"):
            actions.append({"document_id": d["id"], "kind": "replace", "text": f"{label}: {k['next_action']}"})
        elif k["status"] == "DOCUMENT_UNIDENTIFIED":
            actions.append({"document_id": d["id"], "kind": "replace",
                            "text": f"'{d['filename']}' is not a supported document. Replace it, remove it, "
                                    "or send it for manual review."})
        elif k["status"] == "NEEDS_REVIEW":
            review.append({"document_id": d["id"], "text": f"{label}: {k['explanation']}"})
    for d in docs:
        if d["duplicate_of"]:
            # Same document again: harmless, so a note - not a blocker.
            notes.append({"document_id": d["id"], "kind": "duplicate",
                          "text": f"'{d['filename']}' is a duplicate ({d['duplicate_reason']}). It is ignored; "
                                  "you can remove it."})
    for c in conflicts:
        review.append({"document_id": None, "text": c["explanation"]})
    for r in requirements:
        if r["status"] in ("missing", "missing_fields", "action_required", "ineligible", "validation_failed") and r["action"]:
            if not any(a["text"].endswith(r["action"]) for a in actions):
                actions.append({"document_id": None, "kind": "upload", "text": f"{r['label']}: {r['action']}"})
    for c in consistency:
        if c["severity"] == "review":
            a, b = c["documents"]
            review.append({"document_id": None,
                           "text": f"{FIELD_LABELS.get(c['field'], c['field'])} differs: {a['name']} says '{a['value']}', "
                                   f"{b['name']} says '{b['value']}'. Confirm which is correct with the customer."})

    req_states = {r["status"] for r in requirements}
    doc_states = {d["kyc"]["status"] for d in active}
    blocking_docs = doc_states & {"QUALITY_FAILED", "EXTRACTION_INCOMPLETE", "DOCUMENT_UNIDENTIFIED"}
    if blocking_docs or req_states & {"action_required", "missing_fields"}:
        status = "ACTION_REQUIRED"
        explanation = "Some documents must be re-uploaded or completed before the application can proceed."
    elif "VALIDATION_FAILED" in doc_states or req_states & {"ineligible", "validation_failed"}:
        status = "VALIDATION_FAILED"
        explanation = "A document failed a validation or eligibility rule."
    elif "missing" in req_states:
        status = "INCOMPLETE"
        missing = [r["label"] for r in requirements if r["status"] == "missing"]
        explanation = "Still needed: " + "; ".join(missing) + "."
    elif review:
        status = "NEEDS_REVIEW"
        explanation = "All required documents are present, but a person must check the flagged items."
    else:
        status = "READY_FOR_VERIFICATION"
        explanation = ("All configured document requirements are met and the documents agree with each other. "
                       "This is NOT KYC approval: the documents still need verification with the issuing "
                       "authorities and the bank's own checks.")

    def count(pred):
        return sum(1 for d in active if pred(d))

    return {
        "id": app["id"], "workflow": {"id": wf["id"], "name": wf["name"]}, "reference": app.get("reference"),
        "created_at": app["created_at"], "updated_at": app["updated_at"],
        "status": status, "explanation": explanation,
        "next_actions": actions, "notes": notes, "identity_conflicts": conflicts,
        "requirements": requirements,
        "consistency": consistency,
        "documents": [_public_doc(app["id"], d) for d in docs],
        "unassigned_documents": [d["id"] for d in active if d["id"] not in used],
        "decisions": {
            "image_quality": {"passed": count(lambda d: d["inspection"]["decision"] != "REJECTED"),
                              "failed": count(lambda d: d["inspection"]["decision"] == "REJECTED")},
            "document_completeness": {"complete": count(lambda d: d["kyc"]["completeness"]["status"] == "COMPLETE"),
                                      "incomplete": count(lambda d: d["kyc"]["completeness"]["status"] == "INCOMPLETE")},
            "field_validation": {s.lower(): count(lambda d, s=s: d["kyc"]["field_validation"]["status"] == s)
                                 for s in ("PASSED", "REVIEW", "FAILED")},
            "application": status,
            "verification": {
                "status": "NOT_STARTED",
                "explanation": "No external verification has been performed. Checking a PAN, Aadhaar or "
                               "other document with its issuer needs a separate, explicitly authorised "
                               "integration, which this prototype does not include.",
            },
            "human_review": {"required": bool(review), "items": review},
        },
        "disclaimer": "Checks are OCR and format based. A format match does not prove a document is genuine "
                      "or belongs to the applicant.",
    }


def summary(app: dict) -> dict:
    r = build_report(app)
    return {"id": r["id"], "workflow": r["workflow"], "reference": r["reference"], "status": r["status"],
            "created_at": r["created_at"], "updated_at": r["updated_at"], "documents": len(app["documents"])}
