"""Loads document schemas and workflows from config/ (JSON) and checks them.

A schema describes WHAT a document contains (fields, formats, versions).
A workflow describes WHICH documents a use case needs. They are kept apart:
"is this a valid PAN card?" and "does a bank account need a PAN?" are
different questions with different owners.
"""
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

CONFIG = Path(__file__).resolve().parent / "config"
FLAGS = re.IGNORECASE | re.MULTILINE


class SchemaError(ValueError):
    pass


@dataclass(frozen=True)
class FieldSpec:
    name: str
    label: str
    kind: str                      # identifier | name | date | year | number | text | address
    labels: tuple                  # compiled label regexes
    strategies: tuple
    normaliser: str
    validators: tuple
    pattern: re.Pattern | None = None
    template: str | None = None
    sensitive: bool = False
    mask: str = "none"
    min_confidence: float = 70.0
    compare_as: str | None = None


@dataclass(frozen=True)
class Version:
    id: str
    label: str
    markers: tuple                 # compiled; all must match the text
    required: tuple                # entries: "field" or ("a", "b") meaning a OR b
    optional: tuple


@dataclass(frozen=True)
class DocumentSchema:
    type: str
    name: str
    issuer: str
    keywords: tuple                # (compiled regex, weight, source)
    exclude: tuple
    id_field: str | None
    versions: tuple
    fields: dict
    other_labels: tuple
    derived: dict = field(default_factory=dict)
    checks: tuple = ()
    notes: str = ""

    def version(self, version_id: str) -> Version:
        return next(v for v in self.versions if v.id == version_id)

    def all_labels(self) -> list:
        out = list(self.other_labels)
        for f in self.fields.values():
            out.extend(f.labels)
        return out


def _compile(patterns) -> tuple:
    return tuple(re.compile(p, FLAGS) for p in patterns)


def _field(name: str, raw: dict, where: str) -> FieldSpec:
    from .normalise import NORMALISERS
    from .validators import VALIDATORS
    if raw["normaliser"] not in NORMALISERS:
        raise SchemaError(f"{where}: unknown normaliser {raw['normaliser']!r}")
    for v in raw.get("validators", []):
        if v not in VALIDATORS:
            raise SchemaError(f"{where}: unknown validator {v!r}")
    return FieldSpec(
        name=name, label=raw["label"], kind=raw["kind"],
        labels=_compile(raw.get("labels", [])),
        strategies=tuple(raw.get("strategies", ["label"])),
        normaliser=raw["normaliser"], validators=tuple(raw.get("validators", [])),
        pattern=re.compile(raw["pattern"]) if raw.get("pattern") else None,
        template=raw.get("template"), sensitive=raw.get("sensitive", False),
        mask=raw.get("mask", "none"), min_confidence=float(raw.get("min_confidence", 70)),
        compare_as=raw.get("compare_as"),
    )


def _schema(raw: dict) -> DocumentSchema:
    fields = {n: _field(n, f, f"{raw['type']}.{n}") for n, f in raw["fields"].items()}
    versions = []
    for v in raw["versions"]:
        req = tuple(tuple(r) if isinstance(r, list) else r for r in v["required"])
        for r in req + tuple(v.get("optional", [])):
            for name in (r if isinstance(r, tuple) else (r,)):
                if name not in fields:
                    raise SchemaError(f"{raw['type']}/{v['id']}: unknown field {name!r}")
        versions.append(Version(v["id"], v["label"], _compile(v.get("markers", [])), req, tuple(v.get("optional", []))))
    ident = raw["identify"]
    return DocumentSchema(
        type=raw["type"], name=raw["name"], issuer=raw.get("issuer", ""),
        keywords=tuple((re.compile(p, FLAGS), float(w), p) for p, w in ident["keywords"]),
        exclude=_compile(ident.get("exclude", [])), id_field=ident.get("id_field"),
        versions=tuple(versions), fields=fields, other_labels=_compile(raw.get("other_labels", [])),
        derived=raw.get("derived", {}), checks=tuple(raw.get("checks", [])), notes=raw.get("notes", ""),
    )


@lru_cache(maxsize=1)
def schemas() -> dict[str, DocumentSchema]:
    out = {}
    for path in sorted((CONFIG / "documents").glob("*.json")):
        s = _schema(json.loads(path.read_text()))
        out[s.type] = s
    return out


@lru_cache(maxsize=1)
def planned_types() -> dict[str, str]:
    data = json.loads((CONFIG / "planned_documents.json").read_text())
    return {d["type"]: d["name"] for d in data["planned"]}


@lru_cache(maxsize=1)
def workflows() -> dict[str, dict]:
    out = {}
    known = set(schemas()) | set(planned_types())
    for path in sorted((CONFIG / "workflows").glob("*.json")):
        wf = json.loads(path.read_text())
        for req in wf["requirements"]:
            for t in req["any_of"]:
                if t not in known:
                    raise SchemaError(f"workflow {wf['id']}: unknown document type {t!r}")
        out[wf["id"]] = wf
    return out


def type_name(doc_type: str | None) -> str:
    if doc_type in schemas():
        return schemas()[doc_type].name
    return planned_types().get(doc_type, doc_type or "Unknown")


def describe() -> dict:
    """Public description of what is (and is not) supported."""
    return {
        "supported": [
            {"type": s.type, "name": s.name, "issuer": s.issuer, "notes": s.notes,
             "versions": [{"id": v.id, "label": v.label,
                           "required": [list(r) if isinstance(r, tuple) else r for r in v.required],
                           "optional": list(v.optional)} for v in s.versions],
             "fields": {n: {"label": f.label, "kind": f.kind, "sensitive": f.sensitive} for n, f in s.fields.items()}}
            for s in schemas().values()
        ],
        "planned": [{"type": t, "name": n} for t, n in planned_types().items()],
    }
