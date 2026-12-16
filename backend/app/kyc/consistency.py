"""Cross-document consistency: do the documents describe the same person?

Compares name, date of birth, father's/relative's name and address between
every pair of documents that both carry the field. Outcomes:

    match            same after normalisation (case, spacing, punctuation, order)
    minor_variation  initials, a missing middle name, or a close spelling
                     (transliteration: MOHAMMAD / MOHAMMED) -> shown, not blocking
    mismatch         clearly different -> routed to human review
    not_comparable   e.g. age on an old voter ID vs a date of birth

A mismatch is never resolved automatically: both values are shown and a
person decides. Differences are not treated as fraud.
"""
from difflib import SequenceMatcher
from itertools import combinations

from .normalise import address_pin


def compare_names(a: str, b: str) -> tuple[str, str]:
    ta, tb = a.split(), b.split()
    if ta == tb:
        return "match", "Identical."
    if sorted(ta) == sorted(tb):
        return "match", "Same names in a different order."
    short, long_ = (ta, tb) if len(ta) <= len(tb) else (tb, ta)

    def covered(tok, pool):
        return any(p == tok or (len(tok) == 1 and p.startswith(tok)) for p in pool)

    if all(covered(t, long_) for t in short) and sum(len(t) > 1 for t in short) >= 1:
        initials = any(len(t) == 1 for t in short)
        return "minor_variation", ("Initials used for part of the name." if initials
                                   else "One document omits part of the name (e.g. a middle name).")
    ratio = SequenceMatcher(None, " ".join(sorted(ta)), " ".join(sorted(tb))).ratio()
    if ratio >= 0.85:
        return "minor_variation", f"Very similar spelling ({ratio:.0%} similar): possibly transliteration."
    return "mismatch", f"Names differ ({ratio:.0%} similar)."


def compare_dates(a: dict, b: dict) -> tuple[str, str]:
    """a/b: {"kind": dob|yob|age, "value": ...}"""
    kinds = {a["kind"], b["kind"]}
    if kinds == {"dob"}:
        return ("match", "Same date.") if a["value"] == b["value"] else \
            ("mismatch", "Dates of birth differ.")
    if kinds == {"dob", "yob"} or kinds == {"yob"}:
        ya = a["value"][:4]
        yb = b["value"][:4]
        return ("match", "Same year of birth (only the year is printed on one document).") if ya == yb else \
            ("mismatch", "Years of birth differ.")
    return "not_comparable", "One document shows only an age, which cannot be compared exactly with a date."


def compare_addresses(a: str, b: str) -> tuple[str, str]:
    pa, pb = address_pin(a), address_pin(b)
    ta, tb = set(a.replace(",", " ").split()), set(b.replace(",", " ").split())
    jac = len(ta & tb) / max(1, len(ta | tb))
    if pa and pa == pb and jac >= 0.6:
        return "match", f"Same PIN code {pa}; address text {jac:.0%} similar."
    if pa and pa == pb:
        return "minor_variation", f"Same PIN code {pa}, but the address is written differently."
    return "different", "Different addresses (people move; the address on the OVD is what counts)."


SEVERITY = {"match": "ok", "minor_variation": "note", "not_comparable": "note",
            "mismatch": "review", "different": "info"}


def _values(doc: dict) -> dict:
    out = {}
    for f in (doc.get("kyc") or {}).get("fields", {}).values():
        if f["status"] not in ("extracted", "low_confidence") or not f.get("compare_as"):
            continue
        key = f["compare_as"]
        if key in ("dob", "yob", "age"):
            out["dob"] = {"kind": key, "value": f["normalised"]}
        else:
            out[key] = f["normalised"]
    return out


def check_consistency(docs: list[dict], blocking: list[str]) -> list[dict]:
    """docs: application document records (non-duplicate, readable)."""
    vals = [(d, _values(d)) for d in docs]
    results = []
    for field in ("name", "dob", "father_name", "address"):
        holders = [(d, v[field]) for d, v in vals if field in v]
        for (d1, v1), (d2, v2) in combinations(holders, 2):
            if field == "dob":
                res, why = compare_dates(v1, v2)
                shown = (v1["value"], v2["value"])
            elif field == "address":
                res, why = compare_addresses(v1, v2)
                shown = (v1, v2)
            else:
                res, why = compare_names(v1, v2)
                shown = (v1, v2)
            sev = SEVERITY[res]
            if res == "mismatch" and field not in blocking:
                sev = "info"
            results.append({
                "field": field, "result": res, "severity": sev, "explanation": why,
                "documents": [{"id": d1["id"], "name": d1["kyc"]["document_name"], "value": shown[0]},
                              {"id": d2["id"], "name": d2["kyc"]["document_name"], "value": shown[1]}],
            })
    return results
