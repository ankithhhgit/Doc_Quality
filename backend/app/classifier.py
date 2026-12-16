"""Explainable rule-based document classification.

Each document type has weighted phrase patterns. Weights reflect how specific
a phrase is: "opening balance" almost only appears on bank statements (2.5),
"debit" also appears on invoices and letters (0.5). Each pattern counts once,
so a statement listing "debit" 30 times does not drown out other evidence.

The best type wins only if:
  * its score >= classify_min_score  (enough evidence), and
  * it beats the runner-up by classify_min_margin  (not ambiguous).
Otherwise we return "Unknown" and say why. We never force a label.
"""
import re

from .config import settings

RULES: dict[str, list[tuple[str, float]]] = {
    "Invoice": [
        (r"\binvoice\b", 3.0), (r"\binvoice\s*(no|number|#)", 2.0), (r"\bbill(ed)?\s+to\b", 2.0),
        (r"\bsub\s?total\b", 1.5), (r"\b(total|amount|balance)\s+due\b", 2.0),
        (r"\bunit\s+price\b", 1.5), (r"\b(qty|quantity)\b", 1.0), (r"\b(vat|tax)\b", 1.0),
        (r"\bdue\s+date\b", 1.0), (r"\bpayment\s+terms\b", 1.0),
    ],
    "Bank statement": [
        (r"\b(bank|account)\s+statement\b", 3.0), (r"\bstatement\s+period\b", 2.0),
        (r"\bopening\s+balance\b", 2.5), (r"\bclosing\s+balance\b", 2.5),
        (r"\bsort\s+code\b", 1.0), (r"\baccount\s+(number|no)\b", 1.0), (r"\bbank\b", 0.5),
        (r"\bdebit\b", 0.5), (r"\bcredit\b", 0.5), (r"\b(direct\s+debit|standing\s+order)\b", 1.0),
    ],
    "Identity document": [
        (r"\b(identity\s+card|id\s+card|passport|driving\s+licen[cs]e|residence\s+permit)\b", 3.0),
        (r"\bdate\s+of\s+birth\b", 1.5), (r"\bnationality\b", 1.5), (r"\bsurname\b", 1.0),
        (r"\bgiven\s+names?\b", 1.5), (r"\b(date\s+of\s+)?expiry\b", 1.0),
        (r"\bdocument\s+(no|number)\b", 1.5),
        (r"[A-Z0-9]{2,}<<[A-Z0-9<]{5,}", 3.0),          # machine-readable zone
    ],
    "Letter": [
        (r"^\s*dear\s+\w+", 2.5), (r"\byours\s+(sincerely|faithfully|truly)\b", 3.0),
        (r"\b(kind|best|warm)\s+regards\b", 2.0), (r"\bthank\s+you\s+for\s+your\b", 1.0),
        (r"\bplease\s+do\s+not\s+hesitate\b", 1.0),
    ],
    "Form": [
        (r"\b(application|registration|claim|request)\s+form\b", 3.0), (r"\bform\b", 1.0),
        (r"\bplease\s+complete\b", 2.0), (r"\bblock\s+capitals\b", 1.5),
        (r"\bsignature\b", 1.5), (r"\bdeclaration\b", 1.0), (r"\bfor\s+office\s+use\b", 2.0),
        (r"_{4,}", 1.0),                                   # fill-in blanks
    ],
}

_COMPILED = {k: [(re.compile(p, re.IGNORECASE | re.MULTILINE), w, p) for p, w in v]
             for k, v in RULES.items()}


def classify(text: str) -> dict:
    t = settings.thresholds
    scores: dict[str, float] = {}
    evidence: dict[str, list[str]] = {}
    for doc_type, patterns in _COMPILED.items():
        hits = []
        for rx, weight, _ in patterns:
            m = rx.search(text or "")
            if m:
                hits.append((m.group(0).strip(), weight))
        scores[doc_type] = round(sum(w for _, w in hits), 2)
        evidence[doc_type] = [h for h, _ in hits]

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, best_score), (second, second_score) = ranked[0], ranked[1]
    result = {"scores": scores, "matched_keywords": evidence[best] if best_score else []}

    if best_score < t.classify_min_score:
        return {**result, "document_type": "Unknown", "confidence": "none",
                "explanation": "Not enough distinctive keywords to determine the document type."}
    if best_score - second_score < t.classify_min_margin:
        return {**result, "document_type": "Unknown", "confidence": "low",
                "explanation": f"Ambiguous: evidence for {best} ({best_score}) and "
                               f"{second} ({second_score}) is too close to call."}
    confidence = "high" if best_score >= 2 * t.classify_min_score else "medium"
    return {**result, "document_type": best, "confidence": confidence,
            "explanation": f"Classified as {best} (score {best_score}) based on: "
                           f"{', '.join(evidence[best])}."}
