"""Which supported document is this? Weighted keyword evidence from each schema.

Same idea as the existing classifier (app/classifier.py), but driven by the
schema registry: a new document type brings its own keywords. Rules:
  * best score >= MIN_SCORE (enough evidence)
  * best beats the runner-up by MIN_MARGIN (not ambiguous)
  * a schema's `exclude` phrases veto it (Form 60 mentions "permanent account
    number" but is not a PAN card)
"""
from .masking import mask_text
from .registry import schemas

MIN_SCORE = 3.0
MIN_MARGIN = 1.5


def identify(text: str) -> dict:
    scores, evidence = {}, {}
    for s in schemas().values():
        if any(rx.search(text) for rx in s.exclude):
            scores[s.type], evidence[s.type] = 0.0, []
            continue
        # Evidence echoes matched text: mask it (a keyword may match an ID number).
        hits = [(mask_text(m.group(0)), w) for rx, w, _ in s.keywords if (m := rx.search(text))]
        scores[s.type] = round(sum(w for _, w in hits), 2)
        evidence[s.type] = [h for h, _ in hits]

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    (best, top), (second, runner) = ranked[0], ranked[1]
    base = {"scores": scores, "evidence": evidence.get(best, [])}
    if top < MIN_SCORE:
        return {**base, "document_type": None, "confidence": "none",
                "explanation": "No supported document type has enough evidence "
                               f"(best: {schemas()[best].name}, score {top} < {MIN_SCORE})."}
    if top - runner < MIN_MARGIN:
        return {**base, "document_type": None, "confidence": "low",
                "explanation": f"Ambiguous between {schemas()[best].name} ({top}) and "
                               f"{schemas()[second].name} ({runner})."}
    return {**base, "document_type": best, "confidence": "high" if top >= 5 else "medium",
            "explanation": f"Identified as {schemas()[best].name} (score {top}) from: "
                           f"{', '.join(evidence[best])}."}
