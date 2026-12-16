"""Evaluate the pipeline against the labelled synthetic dataset.

    python -m app.evaluation          # prints a report
    GET /api/evaluate                 # same numbers as JSON

Two questions are scored separately:
  * decision correct?  accept-vs-reject (ACCEPTED_AFTER_CORRECTION counts as an
                       accept for the confusion matrix), and the exact 3-way status
  * reason correct?    for expected rejections, every expected reason code must
                       appear among the reported (non-suppressed) reasons
Nothing here is hard-coded: every number comes from running the real pipeline.
"""
import json
import threading
import time
from pathlib import Path

from . import storage
from .pipeline import inspect_image

DATASET_DIR = Path(__file__).resolve().parent.parent / "dataset"
_cache: dict | None = None
_lock = threading.Lock()


def _binary(decision: str) -> str:
    return "REJECT" if decision == "REJECTED" else "ACCEPT"


def run_evaluation(dataset_dir: Path = DATASET_DIR) -> dict:
    labels_path = dataset_dir / "labels.json"
    if not labels_path.is_file():
        raise FileNotFoundError("Dataset not found. Run: python -m dataset.generate")
    labels = json.loads(labels_path.read_text())["images"]

    rows = []
    started = time.perf_counter()
    for lab in labels:
        data = (dataset_dir / "images" / lab["file"]).read_bytes()
        image_id = storage.new_image_id()
        storage.save_original(image_id, data, "jpeg")
        t0 = time.perf_counter()
        r = inspect_image(image_id, data)
        got_reasons = [x["code"] for x in r["reasons"]]
        decision_ok = _binary(r["decision"]) == _binary(lab["expected_decision"])
        exact_ok = r["decision"] == lab["expected_decision"]
        reason_ok = exact_ok and all(code in got_reasons for code in lab["expected_reasons"])
        rows.append({
            "file": lab["file"], "category": lab["category"], "description": lab["description"],
            "expected_decision": lab["expected_decision"], "actual_decision": r["decision"],
            "expected_reasons": lab["expected_reasons"], "actual_reasons": got_reasons,
            "decision_correct": decision_ok, "exact_status_correct": exact_ok, "reason_correct": reason_ok,
            "summary": r["summary"],
            "document_type": (r["classification"] or {}).get("document_type"),
            "original_url": f"/api/images/originals/{image_id}",
            "corrected_url": f"/api/images/corrected/{image_id}",
            "processing_ms": round((time.perf_counter() - t0) * 1000),
        })

    n = len(rows)
    cm = {"ACCEPT": {"ACCEPT": 0, "REJECT": 0}, "REJECT": {"ACCEPT": 0, "REJECT": 0}}
    for row in rows:
        cm[_binary(row["expected_decision"])][_binary(row["actual_decision"])] += 1

    per_category: dict[str, dict] = {}
    for row in rows:
        c = per_category.setdefault(row["category"], {"total": 0, "decision_correct": 0, "reason_correct": 0})
        c["total"] += 1
        c["decision_correct"] += row["decision_correct"]
        c["reason_correct"] += row["reason_correct"]

    correct = sum(r["decision_correct"] for r in rows)
    pct = lambda a, b: round(100 * a / b, 1) if b else None
    return {
        "total": n,
        "correct_decisions": correct,
        "incorrect_decisions": n - correct,
        "accuracy_pct": pct(correct, n),
        "exact_status_accuracy_pct": pct(sum(r["exact_status_correct"] for r in rows), n),
        "reason_accuracy_pct": pct(sum(r["reason_correct"] for r in rows), n),
        "correct_accepts": cm["ACCEPT"]["ACCEPT"],
        "correct_rejects": cm["REJECT"]["REJECT"],
        "false_accepts": cm["REJECT"]["ACCEPT"],    # bad photo let through
        "false_rejects": cm["ACCEPT"]["REJECT"],    # good photo refused
        "confusion_matrix": {"rows": "expected", "columns": "predicted", "matrix": cm},
        "per_category": per_category,
        "failures": [r for r in rows if not (r["decision_correct"] and r["reason_correct"])],
        "results": rows,
        "duration_s": round(time.perf_counter() - started, 1),
        "evaluated_at": time.time(),
    }


def get_evaluation(refresh: bool = False) -> dict:
    """Cached: the dataset is fixed, so re-running is only needed after code changes."""
    global _cache
    with _lock:
        if _cache is None or refresh:
            _cache = run_evaluation()
        return _cache


def _print_report(e: dict) -> None:
    print(f"\n{'file':34s} {'expected':26s} {'actual':26s} reasons")
    for r in e["results"]:
        mark = "OK " if r["decision_correct"] and r["reason_correct"] else ("~  " if r["decision_correct"] else "XX ")
        print(f"{mark}{r['file']:31s} {r['expected_decision']:26s} {r['actual_decision']:26s} {r['actual_reasons']}")
    cm = e["confusion_matrix"]["matrix"]
    print(f"\nConfusion matrix (rows = expected, cols = predicted)")
    print(f"              ACCEPT  REJECT")
    print(f"  ACCEPT     {cm['ACCEPT']['ACCEPT']:6d}  {cm['ACCEPT']['REJECT']:6d}")
    print(f"  REJECT     {cm['REJECT']['ACCEPT']:6d}  {cm['REJECT']['REJECT']:6d}")
    print(f"\nDecision accuracy: {e['correct_decisions']}/{e['total']} = {e['accuracy_pct']}%")
    print(f"Exact status accuracy: {e['exact_status_accuracy_pct']}%   Reason accuracy: {e['reason_accuracy_pct']}%")
    print(f"False accepts: {e['false_accepts']}   False rejects: {e['false_rejects']}")
    print("Per category:", {k: f"{v['decision_correct']}/{v['total']} (reason {v['reason_correct']})" for k, v in e["per_category"].items()})
    print(f"Took {e['duration_s']}s")


if __name__ == "__main__":
    _print_report(run_evaluation())
