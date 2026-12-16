"""Shared result type for every quality check.

A uniform shape lets the decision engine combine checks without knowing how
each one works, and lets the frontend render any check generically.
"""
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

import numpy as np

Status = Literal["pass", "warn", "fail", "inconclusive"]


def to_jsonable(v: Any) -> Any:
    """Convert NumPy scalars/arrays (which json cannot encode) to plain Python."""
    if isinstance(v, dict):
        return {k: to_jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [to_jsonable(x) for x in v]
    if isinstance(v, np.ndarray):
        return v.tolist()
    if isinstance(v, np.generic):
        return v.item()
    return v


@dataclass
class CheckResult:
    name: str                       # e.g. "blur"
    status: Status
    score: float | None             # the measured value
    threshold: float | None         # the value it was compared against
    unit: str                       # how to read the score
    message: str                    # what we found, in plain language
    fix: str | None = None          # what the user should do (fail/warn only)
    details: dict = field(default_factory=dict)
    code: str | None = None         # stable reason code for fail/warn, e.g. "too_dark"

    def to_dict(self) -> dict:
        d = to_jsonable(asdict(self))
        d["score"] = None if self.score is None else round(float(self.score), 2)
        d["threshold"] = None if self.threshold is None else float(self.threshold)
        return d
