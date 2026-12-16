"""Field extraction for one identified document.

For each field in the schema:
  1. collect candidates with the field's strategies
       label        value to the right of / below its printed label
       pattern      the identifier format anywhere on the document
       line_above:R the line just above a line matching R (unlabelled names)
       prefix:R     the rest of a line starting with R ("S/O <name>")
       from_prefix:R lines from a line starting with R down to the PIN code
  2. normalise each candidate (dates -> ISO, names -> upper case, ...)
  3. decide the field status:
       missing         nothing found and no label either
       unreadable      label found but value absent, or identifier only partly visible
       invalid_format  a value was read but fails its format rule
       ambiguous       two or more different values
       low_confidence  OCR confidence below the field's threshold
       extracted       one valid value, confident
Nothing is ever guessed: a partly visible identifier is reported, never completed.
"""
import re
from dataclasses import asdict, dataclass, field

from .layout import Line, build_lines, find_labels, make_line, value_regions
from .masking import fingerprint, mask_value
from .normalise import NORMALISERS, apply_template, compact
from .registry import DocumentSchema, FieldSpec
from .validators import VALIDATORS

OK = "extracted"
REVIEW_STATUSES = {"low_confidence", "ambiguous"}
INCOMPLETE_STATUSES = {"missing", "unreadable"}
CORRECTION_PENALTY = 0.9                 # confidence x0.9 per OCR character fix


@dataclass
class Candidate:
    raw: str
    tokens: list
    method: str
    value: str | None = None
    notes: list = field(default_factory=list)
    lines: int = 1

    @property
    def confidence(self) -> float:
        if not self.tokens:
            return 0.0
        c = sum(t["conf"] for t in self.tokens) / len(self.tokens)
        fixes = sum(1 for n in self.notes if "read as" in n)
        return round(c * CORRECTION_PENALTY ** fixes, 1)

    @property
    def box(self):
        if not self.tokens:
            return None
        x0 = min(t["box"][0] for t in self.tokens)
        y0 = min(t["box"][1] for t in self.tokens)
        x1 = max(t["box"][0] + t["box"][2] for t in self.tokens)
        y1 = max(t["box"][1] + t["box"][3] for t in self.tokens)
        return [round(x0, 4), round(y0, 4), round(x1 - x0, 4), round(y1 - y0, 4)]


@dataclass
class FieldResult:
    name: str
    label: str
    status: str
    value: str | None = None             # masked if sensitive
    normalised: str | None = None        # masked if sensitive
    confidence: float | None = None
    box: list | None = None
    method: str | None = None
    validation: dict | None = None       # {ok, message}
    facts: dict = field(default_factory=dict)
    explanation: str = ""
    review_required: bool = False
    sensitive: bool = False
    corrections: list = field(default_factory=list)
    fingerprint: str | None = None       # keyed hash of identifier (duplicates)
    compare_as: str | None = None
    # Transient, never serialised: the unmasked value and pre-penalty confidence,
    # used by re-read verification (reread.py) within the same request.
    _value: str | None = field(default=None, repr=False)
    _base_conf: float | None = field(default=None, repr=False)

    def to_dict(self) -> dict:
        d = asdict(self)
        d.pop("_value", None)
        d.pop("_base_conf", None)
        return d


# ------------------------------------------------------------ strategies --

def _windows(tokens: list, max_len: int = 4):
    for i in range(len(tokens)):
        for n in range(1, max_len + 1):
            if i + n <= len(tokens):
                yield tokens[i:i + n]


def _id_candidates(token_groups: list[list], spec: FieldSpec, method: str) -> list[Candidate]:
    """Windows of 1-4 adjacent tokens whose characters form the identifier."""
    out = []
    for toks in token_groups:
        for win in _windows(toks):
            raw = " ".join(t["text"] for t in win)
            s = compact(raw)
            fixed, fixes = apply_template(s, spec.template)
            if fixed and spec.pattern.fullmatch(fixed):
                out.append(Candidate(raw, win, method, notes=fixes))
    # Keep the shortest window per start token (avoid "ABC1234567 X" duplicates).
    seen, uniq = set(), []
    for c in out:
        key = id(c.tokens[0])
        if key not in seen:
            seen.add(key)
            uniq.append(c)
    return uniq


def _partial_ids(token_groups: list[list], spec: FieldSpec) -> list[str]:
    """Identifier fragments: the start (or end) of the format, but too short.

    Requires every character to already be of the right class (no coercion),
    so ordinary words don't count as fragments.
    """
    n = len(spec.template or "")
    if not n:
        return []
    found = []
    for toks in token_groups:
        for win in _windows(toks, 3):
            s = compact(" ".join(t["text"] for t in win))
            if not (max(4, n // 2) <= len(s) < n) or not any(c.isdigit() for c in s):
                continue
            for tpl in (spec.template[:len(s)], spec.template[-len(s):]):
                if all((c.isalpha() if k == "L" else c.isdigit() if k == "D" else
                        (c.isdigit() or c == "X") if k == "M" else True) for c, k in zip(s, tpl)):
                    found.append(s)
                    break
    return found


def _address_from(lines: list[Line], start: int, first_tokens: list | None, x_min: float, max_lines=5):
    from .normalise import address_pin
    collected, prev = [], lines[start]
    if first_tokens:
        collected.append(first_tokens)
        if address_pin(" ".join(t["text"] for t in first_tokens)):
            return collected
    for j in range(start + 1, len(lines)):
        ln = lines[j]
        if ln.y0 - prev.y1 > 2.2 * prev.height:
            break
        toks = [t for t in ln.tokens if t["box"][0] >= x_min - 0.03]
        if not toks:
            continue
        collected.append(toks)
        prev = ln
        if address_pin(ln.text) or len(collected) >= max_lines:
            break
    return collected


def _label_candidates(spec, lines, hits) -> tuple[list[Candidate], bool, list]:
    own = [h for h in hits if h.owner is spec]
    cands, region_groups = [], []
    for h in own:
        if spec.kind == "address":
            same, _ = value_regions(lines, h, hits, max_lines=0)
            groups = _address_from(lines, h.line_index, same or None, h.x0(lines))
            toks = [t for g in groups for t in g]
            if toks:
                cands.append(Candidate("\n".join(" ".join(t["text"] for t in g) for g in groups),
                                       toks, "label + following lines", lines=len(groups)))
            region_groups.extend(groups)
            continue
        same, below = value_regions(lines, h, hits, max_lines=1)
        groups = [g for g in [same] + below if g]
        region_groups.extend(groups)
        if spec.kind == "identifier":
            cands.extend(_id_candidates(groups, spec, "label + format"))
            continue
        for g, where in ((same, "label (same line)"), (below[0] if below else [], "label (below, same column)")):
            if g:
                cands.append(Candidate(" ".join(t["text"] for t in g).strip(" :"), g, where))
                if spec.kind in ("date", "year", "number"):
                    # Value of this kind must actually parse; otherwise try the next region.
                    v, _ = NORMALISERS[spec.normaliser](cands[-1].raw)
                    if v is None:
                        continue
                break
    return cands, bool(own), region_groups


def _strategy_candidates(spec: FieldSpec, lines: list[Line], hits, text_lines) -> tuple[list, bool, list]:
    cands, label_found, regions = [], False, []
    for strat in spec.strategies:
        if strat == "label":
            c, found, reg = _label_candidates(spec, lines, hits)
            cands += c
            label_found |= found
            regions += reg
        elif strat == "pattern":
            in_label = {id(lines[h.line_index].tokens[i]) for h in hits for i in h.token_idx}
            groups = [[t for t in ln.tokens if id(t) not in in_label] for ln in lines]
            if spec.kind == "identifier":
                cands += _id_candidates(groups, spec, "format match")
            else:
                for g in groups:
                    for t in g:
                        if spec.pattern.fullmatch(t["text"].upper().strip(",.:")):
                            cands.append(Candidate(t["text"], [t], "format match"))
        elif strat.startswith("line_above:"):
            rx = re.compile(strat.split(":", 1)[1], re.IGNORECASE)
            for i, ln in enumerate(lines):
                if rx.search(ln.text) and i > 0:
                    above = lines[i - 1]
                    if ln.y0 - above.y1 < 2.5 * ln.height and not any(h.line_index == i - 1 for h in hits):
                        cands.append(Candidate(above.text, above.tokens, "unlabelled line above date of birth"))
        elif strat.startswith("prefix:"):
            rx = re.compile(r"^\s*" + strat.split(":", 1)[1] + r"\s*[:\-]?\s*(.+?)[,.]?\s*$", re.IGNORECASE)
            for ln in lines:
                m = rx.match(ln.text)
                if m:
                    toks = [t for t, (s, _) in zip(ln.tokens, ln.spans) if s >= m.start(1)]
                    cands.append(Candidate(m.group(1), toks, "prefix (S/O, D/O, W/O, C/O)"))
        elif strat.startswith("from_prefix:"):
            rx = re.compile(r"^\s*" + strat.split(":", 1)[1], re.IGNORECASE)
            for i, ln in enumerate(lines):
                if rx.match(ln.text):
                    groups = _address_from(lines, i, ln.tokens, ln.x0)
                    toks = [t for g in groups for t in g]
                    cands.append(Candidate("\n".join(" ".join(t["text"] for t in g) for g in groups),
                                           toks, "lines from S/O, D/O, W/O, C/O", lines=len(groups)))
    return cands, label_found, regions


# ------------------------------------------------------------ evaluation --

def _mask_raw(spec: FieldSpec, raw: str | None) -> str | None:
    if raw is None or not spec.sensitive:
        return raw
    return mask_value(compact(raw), spec.mask)


def extract_field(spec: FieldSpec, lines, hits, doc_type: str) -> FieldResult:
    cands, label_found, regions = _strategy_candidates(spec, lines, hits, None)
    base = dict(name=spec.name, label=spec.label, sensitive=spec.sensitive, compare_as=spec.compare_as)

    valid, invalid = [], []
    for c in cands:
        src = compact(c.raw) if spec.kind == "identifier" else c.raw
        if spec.kind == "identifier":
            src, fixes = apply_template(src, spec.template)
            c.notes = fixes
        v, notes = NORMALISERS[spec.normaliser](src or "")
        c.notes = c.notes + notes
        c.value = v
        (valid if v else invalid).append(c)

    # Merge candidates that agree; keep the most confident evidence.
    by_value: dict[str, Candidate] = {}
    for c in valid:
        prev = by_value.get(c.value)
        if prev is None or c.confidence > prev.confidence:
            if prev is not None:
                c.method = f"{c.method}; also {prev.method}"
            by_value[c.value] = c
        elif c.method not in prev.method:
            prev.method = f"{prev.method}; also {c.method}"

    if not by_value:
        if invalid:
            c = max(invalid, key=lambda x: x.confidence)
            return FieldResult(**base, status="invalid_format", value=_mask_raw(spec, c.raw),
                               confidence=c.confidence, box=c.box, method=c.method,
                               explanation=f"Text was found for {spec.label} but it could not be read as a "
                                           f"valid {spec.kind}: {'; '.join(c.notes) or 'unrecognised format'}.",
                               review_required=True)
        if spec.kind == "identifier":
            groups = regions if label_found else [ln.tokens for ln in lines]
            partial = _partial_ids(groups, spec)
            if partial:
                shown = mask_value(partial[0], "last4") if spec.sensitive else partial[0]
                return FieldResult(**base, status="unreadable", value=shown, method="partial format match",
                                   explanation=f"Only {len(partial[0])} of {len(spec.template)} characters of the "
                                               f"{spec.label} are visible. It is not reconstructed: upload a photo "
                                               "showing the complete number.",
                                   review_required=False, facts={"partial": True})
        if label_found:
            return FieldResult(**base, status="unreadable",
                               explanation=f"The '{spec.label}' label is present but its value could not be read "
                                           "(cut off, covered or too faint).")
        return FieldResult(**base, status="missing", explanation=f"No {spec.label} found on the document.")

    if len(by_value) > 1:
        vals = list(by_value.values())
        shown = [mask_value(c.value, spec.mask) if spec.sensitive else c.value for c in vals]
        best = max(vals, key=lambda c: c.confidence)
        return FieldResult(**base, status="ambiguous", confidence=best.confidence, box=best.box,
                           method="multiple candidates",
                           explanation=f"Found {len(vals)} different values for {spec.label} "
                                       f"({', '.join(shown)}); not choosing one automatically.",
                           review_required=True)

    c = next(iter(by_value.values()))
    value = c.value
    checks = [VALIDATORS[v](value) for v in spec.validators]
    facts = {k: v for ch in checks for k, v in ch.facts.items()}
    failed = [ch for ch in checks if not ch.ok]
    masked = mask_value(value, spec.mask) if spec.sensitive else value
    res = FieldResult(**base, status=OK, value=_mask_raw(spec, c.raw) if spec.sensitive else c.raw.strip(),
                      normalised=masked, confidence=c.confidence, box=c.box, method=c.method,
                      facts=facts, corrections=[n for n in c.notes if "read as" in n],
                      validation={"ok": not failed,
                                  "message": " ".join(ch.message for ch in (failed or checks)) or "No format rule."})
    if spec.kind == "identifier":
        res.fingerprint = fingerprint(doc_type, value)
        res._value = value
        res._base_conf = round(sum(t["conf"] for t in c.tokens) / len(c.tokens), 1)
    if failed:
        res.status = failed[0].status
        res.explanation = failed[0].message
        res.review_required = res.status == "invalid_format"
    elif c.confidence < spec.min_confidence:
        res.status = "low_confidence"
        res.explanation = (f"Read as '{masked}', but OCR confidence {c.confidence:.0f} is below the "
                           f"{spec.min_confidence:.0f} needed for this field: needs a human check.")
        res.review_required = True
    else:
        res.explanation = f"Read via {c.method} (confidence {c.confidence:.0f})."
        if res.corrections:
            res.explanation += " Format-forced OCR fix: " + "; ".join(res.corrections) + "."
    return res


# ------------------------------------------------------------ MRZ (passport) --

_MRZ_VALS = {**{str(i): i for i in range(10)}, "<": 0, **{chr(c): c - 55 for c in range(65, 91)}}


def _mrz_digit(s: str) -> str:
    return str(sum(_MRZ_VALS.get(ch, 0) * (7, 3, 1)[i % 3] for i, ch in enumerate(s)) % 10)


def check_mrz(lines: list[Line]) -> dict:
    """ICAO 9303 line 2: number, DOB and expiry each carry a check digit.

    Only used when every check digit verifies; an unreadable MRZ is reported
    as such and never 'repaired'.
    """
    rx = re.compile(r"([A-Z0-9<]{9})(\d)IND(\d{6})(\d)[MFX<](\d{6})(\d)")
    for ln in lines:
        s = re.sub(r"\s+", "", ln.text.upper())
        m = rx.search(s)
        if not m:
            continue
        num, c1, dob, c2, exp, c3 = m.groups()
        if _mrz_digit(num) == c1 and _mrz_digit(dob) == c2 and _mrz_digit(exp) == c3:
            return {"readable": True, "passport_number": num.replace("<", ""),
                    "dob": dob, "expiry": exp, "message": "MRZ check digits verified."}
        return {"readable": False, "message": "MRZ found but its check digits do not verify (OCR errors)."}
    return {"readable": False, "message": "MRZ not readable by OCR; visual fields used alone."}


def _yymmdd_to_iso(s: str, future: bool) -> str:
    from datetime import date
    yy = int(s[:2])
    century = 2000 if (future or yy <= date.today().year % 100) else 1900
    return f"{century + yy:04d}-{s[2:4]}-{s[4:6]}"


# ------------------------------------------------------------ document --

def choose_version(schema: DocumentSchema, text: str):
    for v in schema.versions:
        if v.markers and all(m.search(text) for m in v.markers):
            return v
    return next((v for v in schema.versions if not v.markers), schema.versions[-1])


def extract_document(schema: DocumentSchema, tokens: list, text: str, image=None):
    """Returns (version, {field: FieldResult}, extra_checks)."""
    lines = build_lines(tokens)
    version = choose_version(schema, text)
    labelled = [(rx, f) for f in schema.fields.values() for rx in f.labels] + \
               [(rx, None) for rx in schema.other_labels]
    hits = find_labels(lines, labelled)

    wanted = {r for req in version.required for r in (req if isinstance(req, tuple) else (req,))}
    wanted |= set(version.optional)
    fields = {name: extract_field(schema.fields[name], lines, hits, schema.type)
              for name in schema.fields if name in wanted}

    from .reread import verify_identifier
    for name, f in fields.items():
        if schema.fields[name].kind == "identifier":
            verify_identifier(f, schema.fields[name], schema.type, image)

    for name, d in schema.derived.items():
        parts = [fields.get(p) for p in d["join"]]
        if all(p and p.status == OK for p in parts):
            fields[name] = FieldResult(
                name=name, label="Full name", status=OK, value=" ".join(p.normalised for p in parts),
                normalised=" ".join(p.normalised for p in parts),
                confidence=min(p.confidence for p in parts), method="derived: " + " + ".join(d["join"]),
                explanation="Combined from " + " and ".join(d["join"]) + ".",
                compare_as=d.get("compare_as"), validation={"ok": True, "message": "Derived."})

    extra = {}
    if "mrz" in schema.checks and version.id == "data_page":
        mrz = check_mrz(lines)
        extra["mrz"] = {"readable": mrz["readable"], "message": mrz["message"]}
        if mrz["readable"]:
            pn = fields.get("passport_number")
            agrees = []
            if pn and pn.fingerprint:
                agrees.append(pn.fingerprint == fingerprint(schema.type, mrz["passport_number"]))
            dob = fields.get("dob")
            if dob and dob.status == OK:
                agrees.append(dob.normalised == _yymmdd_to_iso(mrz["dob"], False))
            extra["mrz"]["agrees_with_visual_fields"] = all(agrees) if agrees else None
            if agrees and not all(agrees):
                extra["mrz"]["message"] = "MRZ and printed fields disagree: needs review."
    return version, fields, extra


__all__ = ["extract_document", "FieldResult", "OK", "REVIEW_STATUSES", "INCOMPLETE_STATUSES", "make_line"]
