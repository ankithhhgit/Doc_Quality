"""The labelled dataset and the evaluation endpoint."""
import json
from collections import Counter
from pathlib import Path

import pytest

LABELS = Path(__file__).resolve().parent.parent / "dataset" / "labels.json"


def test_dataset_meets_the_specification():
    images = json.loads(LABELS.read_text())["images"]
    counts = Counter(i["category"] for i in images)
    required = {"clear": 4, "blurry": 3, "dark": 2, "glare": 2, "cropped": 2,
                "low_resolution": 2, "non_document": 2, "rotated": 1}
    for cat, n in required.items():
        assert counts[cat] >= n, cat
    assert len(images) >= 18
    assert any(i["layout"] == "minimal" and i["category"] == "clear" for i in images)
    for i in images:
        assert (LABELS.parent / "images" / i["file"]).is_file()
        if i["expected_decision"] == "REJECTED":
            assert i["expected_reasons"], f"{i['file']} must say why it should be rejected"


@pytest.fixture(scope="module")
def evaluation(client):
    r = client.get("/api/evaluate?refresh=true")
    assert r.status_code == 200, r.text
    return r.json()


def test_evaluation_numbers_are_internally_consistent(evaluation):
    e = evaluation
    cm = e["confusion_matrix"]["matrix"]
    assert sum(sum(row.values()) for row in cm.values()) == e["total"]
    assert e["correct_decisions"] == cm["ACCEPT"]["ACCEPT"] + cm["REJECT"]["REJECT"]
    assert e["false_accepts"] == cm["REJECT"]["ACCEPT"] and e["false_rejects"] == cm["ACCEPT"]["REJECT"]
    assert e["correct_decisions"] + e["incorrect_decisions"] == e["total"]
    assert sum(c["total"] for c in e["per_category"].values()) == e["total"]


def test_evaluation_quality_bar(evaluation):
    """Regression guard: a quality gate must never let a bad photo through."""
    assert evaluation["false_accepts"] == 0, evaluation["failures"]
    assert evaluation["accuracy_pct"] >= 90, evaluation["failures"]


def test_evaluation_result_images_are_served(client, evaluation):
    row = evaluation["results"][0]
    assert client.get(row["corrected_url"]).status_code == 200
