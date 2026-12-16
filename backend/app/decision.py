"""Central decision engine.

Input: every CheckResult plus the orientation info. Output: one verdict.

  any primary failure                  -> REJECTED (with every primary reason)
  no failures, orientation was fixed   -> ACCEPTED_AFTER_CORRECTION
  no failures                          -> ACCEPTED

Root-cause suppression: some failures are *consequences* of others. A blurry
photo is also unreadable, and its letters merge into blobs that look "too
small". Reporting those would bury the real fix, so a derived failure is
suppressed when one of its root causes also failed. Suppressed failures stay
visible in the per-check metrics; they are just not listed as reasons.
"""
from enum import Enum

from .checks.base import CheckResult


class Decision(str, Enum):
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    ACCEPTED_AFTER_CORRECTION = "ACCEPTED_AFTER_CORRECTION"


# reason code -> reason codes that explain it (root causes)
SUPPRESSED_BY: dict[str, set[str]] = {
    "unreadable": {"blurry", "motion_blur", "too_dark", "glare", "low_resolution", "text_too_small"},
    "text_too_small": {"blurry", "motion_blur"},
    "document_unverified": {"too_dark", "blurry", "motion_blur", "low_resolution"},
}

# Most fundamental first: the order the user should fix things in.
PRIORITY = ["not_a_document", "too_dark", "motion_blur", "blurry", "cut_off", "glare",
            "low_resolution", "text_too_small", "document_unverified", "unreadable"]


def _reason(c: CheckResult) -> dict:
    return {"check": c.name, "code": c.code, "message": c.message, "fix": c.fix,
            "measured": None if c.score is None else round(float(c.score), 2),
            "threshold": c.threshold, "unit": c.unit}


def decide(checks: dict[str, CheckResult], orientation_corrected: bool) -> dict:
    failed = [c for c in checks.values() if c.status == "fail"]
    codes = {c.code for c in failed}

    reasons, suppressed = [], []
    for c in failed:
        roots = SUPPRESSED_BY.get(c.code, set()) & codes
        if roots:
            suppressed.append({"check": c.name, "code": c.code, "explained_by": sorted(roots)})
        else:
            reasons.append(_reason(c))
    reasons.sort(key=lambda r: PRIORITY.index(r["code"]) if r["code"] in PRIORITY else len(PRIORITY))

    warnings = [{"check": c.name, "status": c.status, "message": c.message, "fix": c.fix}
                for c in checks.values() if c.status in ("warn", "inconclusive")]

    if reasons:
        decision = Decision.REJECTED
        summary = reasons[0]["message"] if len(reasons) == 1 else \
            f"{len(reasons)} problems found. Main issue: {reasons[0]['message']}"
        action = reasons[0]["fix"]
    elif orientation_corrected:
        decision = Decision.ACCEPTED_AFTER_CORRECTION
        summary = "Document accepted after correcting its orientation."
        action = None
    else:
        decision = Decision.ACCEPTED
        summary = "Document accepted: all quality checks passed."
        action = None

    return {"decision": decision.value, "summary": summary, "recommended_action": action,
            "reasons": reasons, "suppressed": suppressed, "warnings": warnings}
