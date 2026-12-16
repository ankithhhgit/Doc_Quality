"""Evaluate an application's documents against a workflow's requirements.

A requirement is satisfied by ANY ONE of its alternative document types
("PAN or Form 60"; "passport or driving licence or voter ID or ..."). Several
images of one type are combined (Aadhaar front + back; passport data page +
last page), because the requirement may need fields printed on different pages.

Eligibility rules (expired passport, unmasked Aadhaar, non-individual PAN) come
from the workflow, not the document schema: they are policy, not identification.
"""
from .registry import planned_types, schemas, type_name

USABLE = {"DOCUMENT_COMPLETE", "NEEDS_REVIEW"}
FIXABLE = {"QUALITY_FAILED", "EXTRACTION_INCOMPLETE"}

# Lower = better; the requirement takes its best alternative.
RANK = {"satisfied": 0, "needs_review": 1, "missing_fields": 2, "action_required": 3,
        "ineligible": 4, "validation_failed": 5, "missing": 6}


def _field(doc, name):
    return doc["kyc"]["fields"].get(name)


def _has(docs, name) -> bool:
    for d in docs:
        for f in d["kyc"]["fields"].values():
            if (f["name"] == name or f.get("compare_as") == name) and f["status"] in ("extracted", "low_confidence"):
                return True
    return False


def _eligibility(docs, rules: dict) -> list[str]:
    problems = []
    for d in docs:
        if "not_expired" in rules:
            f = _field(d, rules["not_expired"])
            if f and f["facts"].get("expired"):
                problems.append(f"{d['kyc']['document_name']} expired on {f['normalised']}.")
        if rules.get("aadhaar_masked"):
            f = _field(d, "aadhaar_number")
            if f and f["facts"].get("masked") is False:
                problems.append("The Aadhaar number is not masked. The customer must redact the first 8 digits "
                                "(RBI KYC Direction para 16, Explanation 1).")
        if "pan_holder_types" in rules:
            f = _field(d, "pan_number")
            ht = f and f["facts"].get("holder_type")
            if ht and ht not in rules["pan_holder_types"]:
                problems.append(f"PAN holder type is '{f['facts'].get('holder_type_name')}', "
                                "but this workflow needs an individual's PAN.")
    return problems


def _option(doc_type: str, docs: list[dict], req: dict) -> dict:
    name = type_name(doc_type)
    if not docs:
        return {"type": doc_type, "name": name, "state": "missing", "documents": [],
                "explanation": f"No {name} uploaded."}
    ids = [d["id"] for d in docs]
    usable = [d for d in docs if d["kyc"]["status"] in USABLE]
    fixable = [d for d in docs if d["kyc"]["status"] in FIXABLE]
    failed = [d for d in docs if d["kyc"]["status"] == "VALIDATION_FAILED"]
    if not usable:
        if fixable:
            return {"type": doc_type, "name": name, "state": "action_required", "documents": ids,
                    "explanation": f"The {name} needs a new photo: {fixable[0]['kyc']['explanation']}",
                    "action": fixable[0]["kyc"]["next_action"]}
        return {"type": doc_type, "name": name, "state": "validation_failed", "documents": ids,
                "explanation": failed[0]["kyc"]["explanation"] if failed else f"The {name} could not be used.",
                "action": failed[0]["kyc"]["next_action"] if failed else None}

    problems = _eligibility(usable, req.get("eligibility", {}).get(doc_type, {}))
    if problems:
        return {"type": doc_type, "name": name, "state": "ineligible", "documents": ids,
                "explanation": " ".join(problems),
                "action": "Provide another acceptable document for this requirement."}

    missing = [f for f in req.get("required_fields", []) if not _has(usable, f)]
    if missing:
        hint = " Upload the passport's last page, which shows the address." if (
            doc_type == "PASSPORT" and "address" in missing) else (
            " Upload the other side of the card." if doc_type in ("AADHAAR", "VOTER_ID") else "")
        return {"type": doc_type, "name": name, "state": "missing_fields", "documents": ids,
                "explanation": f"The {name} does not show the customer's {', '.join(missing)}, "
                               f"which this requirement needs.{hint}",
                "action": f"Upload the page of the {name} that shows the {', '.join(missing)}."}

    if any(d["kyc"]["status"] == "NEEDS_REVIEW" for d in usable):
        return {"type": doc_type, "name": name, "state": "needs_review", "documents": ids,
                "explanation": f"The {name} is usable, but some fields need a human check."}
    return {"type": doc_type, "name": name, "state": "satisfied", "documents": ids,
            "explanation": f"Satisfied by the {name}."}


def evaluate_requirements(workflow: dict, docs: list[dict]) -> list[dict]:
    out = []
    for req in workflow["requirements"]:
        options, alternatives = [], []
        for t in req["any_of"]:
            supported = t in schemas()
            alternatives.append({"type": t, "name": type_name(t), "supported": supported})
            if supported:
                options.append(_option(t, [d for d in docs if d["kyc"]["document_type"] == t], req))
        best = min(options, key=lambda o: RANK[o["state"]]) if options else None
        state = best["state"] if best else "missing"
        if state == "missing":
            names = [a["name"] for a in alternatives]
            explanation = "Not provided yet. Accepted: " + ", ".join(names[:-1]) + f" or {names[-1]}."
            unsupported = [a["name"] for a in alternatives if not a["supported"]]
            if unsupported:
                explanation += (" (" + ", ".join(unsupported) + " are accepted by the policy but not yet "
                                "supported for automatic checks: they go to manual review.)")
            action = f"Upload one of: {', '.join(a['name'] for a in alternatives if a['supported'])}."
        else:
            explanation, action = best["explanation"], best.get("action")
        out.append({
            "id": req["id"], "label": req["label"], "description": req.get("description"),
            "source": req.get("source"), "status": state,
            "satisfied_by": best["type"] if state in ("satisfied", "needs_review") else None,
            "explanation": explanation, "action": action,
            "alternatives": alternatives, "options": options,
        })
    return out


def describe_workflow(wf: dict) -> dict:
    return {
        "id": wf["id"], "name": wf["name"], "description": wf["description"], "sources": wf.get("sources", []),
        "requirements": [{
            "id": r["id"], "label": r["label"], "description": r.get("description"), "source": r.get("source"),
            "required_fields": r.get("required_fields", []),
            "alternatives": [{"type": t, "name": type_name(t), "supported": t in schemas(),
                              "planned": t in planned_types()} for t in r["any_of"]],
        } for r in wf["requirements"]],
    }
