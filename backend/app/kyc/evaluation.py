"""Evaluate the KYC layer on the labelled synthetic set (dataset/kyc).

    python -m app.kyc.evaluation        # prints a report

Metrics (each over the labelled items it applies to):
  identification accuracy        predicted document type == label
  document status accuracy       predicted status == label
  field extraction accuracy      labelled field read with the right value
  completeness accuracy          COMPLETE / INCOMPLETE judgement == label
                                 (documents that passed quality and were identified)
  cross-document accuracy        per application and compared field: mismatch flagged iff labelled
  application status accuracy
  false acceptance rate (FAR)    labelled NOT complete/ready, predicted complete/ready
  false rejection rate (FRR)     labelled complete/ready, predicted anything else

The set is small and synthetic: the numbers show the logic works as designed
on clean renders, not real-world accuracy (no real documents were used).
"""
import json
import threading
import time
from pathlib import Path

from .. import storage
from ..config import BACKEND_DIR
from .applications import build_report, process_document
from .masking import fingerprint
from .registry import schemas

DATASET = BACKEND_DIR / "dataset" / "kyc"
_cache: dict = {}
_lock = threading.Lock()


def _rate(num, den):
    return {"value": round(num / den, 4) if den else None, "numerator": num, "denominator": den}


def _field_correct(doc_type, name, truth, f) -> bool:
    if not f or f["status"] not in ("extracted", "low_confidence"):
        return False
    if f.get("fingerprint"):
        return f["fingerprint"] == fingerprint(doc_type, truth)
    return f["normalised"] == truth


def run_kyc_evaluation(dataset: Path = DATASET) -> dict:
    labels = json.loads((dataset / "labels.json").read_text())
    started = time.time()
    records, doc_rows = {}, []
    for item in labels["documents"]:
        data = (dataset / "images" / item["file"]).read_bytes()
        image_id = storage.new_image_id()
        storage.save_original(image_id, data, "jpeg")
        rec = process_document(image_id, data, item["file"], "jpeg", 0, 0)
        storage.delete_image(image_id)                     # evaluation keeps no images
        records[item["file"]] = rec
        k = rec["kyc"]
        fields = []
        for name, truth in item["fields"].items():
            f = k["fields"].get(name)
            correct = _field_correct(item["expected_type"], name, truth, f)
            status_ = f["status"] if f else "not_extracted"
            fields.append({"field": name, "correct": correct, "status": status_,
                           "predicted": f["normalised"] if f else None,
                           # the dangerous case: a wrong value presented as reliable
                           "silent_error": status_ == "extracted" and not correct})
        doc_rows.append({
            "file": item["file"], "description": item["description"],
            "expected_type": item["expected_type"], "predicted_type": k["document_type"],
            "expected_status": item["expected_status"], "predicted_status": k["status"],
            "quality": rec["inspection"]["decision"], "explanation": k["explanation"],
            "fields": fields,
        })

    app_rows = []
    for a in labels["applications"]:
        docs = [json.loads(json.dumps({**records[f], "id": f"DOC-{i}"})) for i, f in enumerate(a["documents"])]
        report = build_report({"id": "APP-EVAL", "workflow_id": labels["workflow"], "reference": None,
                               "created_at": 0, "updated_at": 0, "documents": docs})
        compared = {c["field"] for c in report["consistency"] if c["field"] in ("name", "dob", "father_name")}
        flagged = sorted({c["field"] for c in report["consistency"] if c["severity"] == "review"})
        app_rows.append({
            "id": a["id"], "description": a["description"], "documents": a["documents"],
            "expected_status": a["expected_status"], "predicted_status": report["status"],
            "expected_mismatches": sorted(a["expected_mismatches"]), "predicted_mismatches": flagged,
            "compared_fields": sorted(compared), "explanation": report["explanation"],
        })

    # ---- metrics ----
    d = doc_rows
    ident = _rate(sum(r["predicted_type"] == r["expected_type"] for r in d), len(d))
    status = _rate(sum(r["predicted_status"] == r["expected_status"] for r in d), len(d))
    all_fields = [f for r in d for f in r["fields"]]
    per_field = {}
    for f in all_fields:
        s = per_field.setdefault(f["field"], [0, 0])
        s[0] += f["correct"]
        s[1] += 1
    fields = _rate(sum(f["correct"] for f in all_fields), len(all_fields))

    judged = [r for r in d if r["expected_status"] in ("DOCUMENT_COMPLETE", "EXTRACTION_INCOMPLETE")
              and r["quality"] != "REJECTED" and r["predicted_type"]]
    complete_ok = sum((r["predicted_status"] != "EXTRACTION_INCOMPLETE") ==
                      (r["expected_status"] != "EXTRACTION_INCOMPLETE") for r in judged)

    silent = sum(f["silent_error"] for f in all_fields)
    flagged_wrong = sum(1 for f in all_fields if not f["correct"] and f["status"] in ("low_confidence", "ambiguous"))
    neg = [r for r in d if r["expected_status"] != "DOCUMENT_COMPLETE"]
    pos = [r for r in d if r["expected_status"] == "DOCUMENT_COMPLETE"]
    a_neg = [r for r in app_rows if r["expected_status"] != "READY_FOR_VERIFICATION"]
    a_pos = [r for r in app_rows if r["expected_status"] == "READY_FOR_VERIFICATION"]

    pairs = total = 0
    for r in app_rows:
        for fld in r["compared_fields"]:
            total += 1
            pairs += (fld in r["expected_mismatches"]) == (fld in r["predicted_mismatches"])

    return {
        "dataset": {"documents": len(d), "applications": len(app_rows), "synthetic": True,
                    "supported_types": sorted(schemas())},
        "metrics": {
            "identification_accuracy": ident,
            "document_status_accuracy": status,
            "field_extraction_accuracy": fields,
            "field_extraction_by_field": {k: _rate(v[0], v[1]) for k, v in sorted(per_field.items())},
            "completeness_accuracy": _rate(complete_ok, len(judged)),
            "cross_document_accuracy": _rate(pairs, total),
            "application_status_accuracy": _rate(sum(r["predicted_status"] == r["expected_status"] for r in app_rows),
                                                 len(app_rows)),
            "silent_field_errors": _rate(silent, len(all_fields)),
            "wrong_fields_flagged_for_review": _rate(flagged_wrong, len(all_fields) - sum(f["correct"] for f in all_fields)),
            # Three outcomes: accepted / sent to manual review / rejected.
            "document_false_acceptance_rate": _rate(sum(r["predicted_status"] == "DOCUMENT_COMPLETE" for r in neg), len(neg)),
            "document_false_rejection_rate": _rate(sum(r["predicted_status"] not in ("DOCUMENT_COMPLETE", "NEEDS_REVIEW") for r in pos), len(pos)),
            "document_manual_review_rate": _rate(sum(r["predicted_status"] == "NEEDS_REVIEW" for r in pos), len(pos)),
            "application_false_acceptance_rate": _rate(sum(r["predicted_status"] == "READY_FOR_VERIFICATION" for r in a_neg), len(a_neg)),
            "application_false_rejection_rate": _rate(sum(r["predicted_status"] not in ("READY_FOR_VERIFICATION", "NEEDS_REVIEW") for r in a_pos), len(a_pos)),
            "application_manual_review_rate": _rate(sum(r["predicted_status"] == "NEEDS_REVIEW" for r in a_pos), len(a_pos)),
        },
        "documents": doc_rows,
        "applications": app_rows,
        "elapsed_s": round(time.time() - started, 1),
        "caveat": "Synthetic, clean renders of fictional documents. These figures validate the logic; they "
                  "are not an estimate of accuracy on real phone photos of real documents.",
    }


def get_kyc_evaluation(refresh: bool = False) -> dict:
    if not (DATASET / "labels.json").exists():
        raise FileNotFoundError("KYC dataset not generated: run `python -m dataset.kyc_generate`.")
    with _lock:
        if refresh or "result" not in _cache:
            _cache["result"] = run_kyc_evaluation()
        return _cache["result"]


if __name__ == "__main__":
    r = run_kyc_evaluation()
    for k, v in r["metrics"].items():
        if k == "field_extraction_by_field":
            for f, s in v.items():
                print(f"    {f:18} {s['numerator']}/{s['denominator']}")
        else:
            print(f"{k:36} {v['numerator']}/{v['denominator']}  {v['value']}")
    print("\nDocument errors:")
    for row in r["documents"]:
        wrong = [f for f in row["fields"] if not f["correct"]]
        if row["predicted_status"] != row["expected_status"] or row["predicted_type"] != row["expected_type"] or wrong:
            print(f"  {row['file']}: expected {row['expected_status']} got {row['predicted_status']} "
                  f"({row['quality']}) - {row['explanation'][:120]}")
            for f in wrong:
                print(f"      field {f['field']}: {f['status']} {f['predicted']}")
    print("\nApplication errors:")
    for row in r["applications"]:
        if row["predicted_status"] != row["expected_status"] or row["expected_mismatches"] != row["predicted_mismatches"]:
            print(f"  {row['id']}: expected {row['expected_status']} {row['expected_mismatches']} got "
                  f"{row['predicted_status']} {row['predicted_mismatches']} - {row['explanation'][:100]}")
    print(f"\n{r['elapsed_s']} s")
