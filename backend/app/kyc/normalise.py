"""Normalisers: raw OCR text -> canonical value (or None if it can't be parsed).

Each returns (value, notes). They never invent characters: positional OCR
fixes (O->0 where the format demands a digit) are recorded in `notes` so the
caller can lower confidence and show what was changed.
"""
import re
from datetime import date

TO_DIGIT = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "|": "1", "Z": "2", "S": "5", "B": "8", "G": "6", "T": "7"}
TO_LETTER = {"0": "O", "1": "I", "2": "Z", "5": "S", "8": "B", "6": "G", "4": "A", "7": "T"}


def compact(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9|]", "", s).upper()


def apply_template(s: str, template: str | None) -> tuple[str | None, list[str]]:
    """Coerce characters to the class the format requires at each position.

    L = letter, D = digit, M = digit or the mask letter X, A = anything.
    Returns (None, []) if a character cannot be coerced (no guessing).
    """
    if not template or len(s) != len(template):
        return (s if not template else None), []
    out, fixes = [], []
    for i, (ch, cls) in enumerate(zip(s, template)):
        if cls == "L" and not ch.isalpha():
            new = TO_LETTER.get(ch)
        elif cls == "D" and not ch.isdigit():
            new = TO_DIGIT.get(ch)
        elif cls == "M" and not (ch.isdigit() or ch == "X"):
            new = TO_DIGIT.get(ch)
        else:
            new = ch
        if new is None:
            return None, []
        if new != ch:
            fixes.append(f"position {i + 1}: '{ch}' read as '{new}'")
        out.append(new)
    return "".join(out), fixes


def compact_upper(raw: str):
    v = compact(raw).replace("|", "1")
    return (v or None), []


def upper(raw: str):
    v = re.sub(r"\s+", " ", raw).strip(" :,.").upper()
    return (v or None), []


HONORIFICS = {"MR", "MRS", "MS", "MISS", "SHRI", "SMT", "KUM", "KUMARI", "DR", "SRI", "SHRIMATI"}


def name(raw: str):
    s = raw.upper().replace("’", "'")
    if re.search(r"\d", s):
        return None, ["contains digits"]
    s = re.sub(r"[^A-Z .'\-]", " ", s)
    words = [w.strip(".'-") for w in s.split()]
    words = [w for w in words if w]
    notes = []
    if words and words[0] in HONORIFICS:
        notes.append(f"honorific '{words[0]}' removed")
        words = words[1:]
    v = " ".join(words)
    return (v or None), notes


_DATE = re.compile(r"([0-9OIlSB|]{1,2})\s*[/\-.]\s*([0-9OIlSB|]{1,2})\s*[/\-.]\s*([0-9OIlSB|]{4})")


def _digits(s):
    fixed = "".join(TO_DIGIT.get(c.upper(), c) if not c.isdigit() else c for c in s)
    return fixed, fixed != s


def date_(raw: str):
    m = _DATE.search(raw)
    if not m:
        return None, []
    parts, notes = [], []
    for g in m.groups():
        d, changed = _digits(g)
        if changed:
            notes.append(f"'{g}' read as '{d}'")
        parts.append(int(d))
    dd, mm, yyyy = parts
    try:
        return date(yyyy, mm, dd).isoformat(), notes     # DD/MM/YYYY: Indian documents
    except ValueError:
        return None, [f"'{m.group(0)}' is not a real calendar date"]


def year(raw: str):
    m = re.search(r"\b(19|20)\d{2}\b", raw)
    return (m.group(0) if m else None), []


def age(raw: str):
    m = re.search(r"\b(\d{1,3})\b", raw)
    return (m.group(1) if m else None), []


_PIN = re.compile(r"\b([1-9][0-9]{5})\b")


def address(raw: str):
    s = re.sub(r"\s+", " ", raw.replace("\n", ", ")).strip(" ,")
    s = re.sub(r"\s*,\s*", ", ", s)
    s = re.sub(r"(,\s*)+", ", ", s)
    # Drop the "S/O <name>," prefix Aadhaar prints before the address proper.
    s = re.sub(r"^\s*[SDWC]\s*/\s*O\s*[:\-]?\s*[A-Za-z .]+,\s*", "", s, flags=re.IGNORECASE)
    return (s.upper() or None), []


def address_pin(value: str | None) -> str | None:
    m = _PIN.search(value or "")
    return m.group(1) if m else None


NORMALISERS = {
    "compact_upper": compact_upper, "upper": upper, "name": name, "date": date_,
    "year": year, "age": age, "address": address,
}
