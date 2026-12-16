"""Field validators: format and plausibility, never authenticity.

Each returns a Check: ok, message, and `facts` (structured observations such as
`expired` or `holder_type`). Facts let a *workflow* decide eligibility, e.g.
"an expired passport is not an acceptable OVD", without the schema knowing
anything about bank-account rules.

A format match proves nothing about whether the document is genuine or belongs
to the applicant; that needs an authorised external verification.
"""
import re
from dataclasses import dataclass, field
from datetime import date


@dataclass
class Check:
    ok: bool
    message: str
    facts: dict = field(default_factory=dict)
    status: str = "invalid_format"      # field status to use when not ok


def _today() -> date:
    return date.today()


PAN_HOLDER = {"P": "individual", "C": "company", "H": "Hindu undivided family", "F": "firm",
              "A": "association of persons", "T": "trust", "B": "body of individuals",
              "L": "local authority", "J": "artificial juridical person", "G": "government"}


def pan_structure(v: str) -> Check:
    if not re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", v):
        return Check(False, "Not in PAN format (5 letters, 4 digits, 1 letter).")
    holder = PAN_HOLDER.get(v[3])
    if not holder:
        return Check(False, f"4th character '{v[3]}' is not a valid PAN holder-type code.")
    return Check(True, f"PAN format valid; 4th character '{v[3]}' = {holder}. "
                       "Format only: not verified with the Income Tax Department.",
                 {"holder_type": v[3], "holder_type_name": holder})


# Verhoeff checksum (used by Aadhaar numbers).
_D = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
      [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
      [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
      [9, 8, 7, 6, 5, 4, 3, 2, 1, 0]]
_P = [[0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 2, 4, 1],
      [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
      [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8]]


def verhoeff_ok(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def aadhaar_number(v: str) -> Check:
    if re.fullmatch(r"X{8}[0-9]{4}", v):
        return Check(True, "Masked Aadhaar number (only the last 4 digits visible), as expected.",
                     {"masked": True})
    if re.fullmatch(r"[2-9][0-9]{11}", v):
        if not verhoeff_ok(v):
            return Check(False, "12 digits, but the Verhoeff checksum fails: likely misread.", {"masked": False})
        return Check(True, "Unmasked Aadhaar number with a valid checksum. It must be redacted: "
                           "it is masked here and never stored.", {"masked": False})
    return Check(False, "Not a 12-digit Aadhaar number or a masked one.")


def passport_number(v: str) -> Check:
    ok = bool(re.fullmatch(r"[A-Z][0-9]{7}", v))
    return Check(ok, "Passport number format valid (1 letter + 7 digits)." if ok
                 else "Not in Indian passport-number format (1 letter + 7 digits).")


STATE_CODES = set("AN AP AR AS BR CG CH DD DL DN GA GJ HP HR JH JK KA KL LA LD MH ML MN MP MZ NL OD OR PB PY RJ SK TN TR TS UK UP WB".split())


def dl_number(v: str) -> Check:
    if not re.fullmatch(r"[A-Z]{2}[0-9]{13}", v):
        return Check(False, "Not in licence-number format SS RR YYYY NNNNNNN (2 letters + 13 digits).")
    state, year = v[:2], int(v[4:8])
    if state not in STATE_CODES:
        return Check(False, f"'{state}' is not an Indian state / UT code.")
    if not 1950 <= year <= _today().year:
        return Check(False, f"Year of issue {year} inside the number is not plausible.")
    return Check(True, f"Licence-number format valid (state {state}, RTO {v[2:4]}, year {year}).",
                 {"state": state, "rto": v[2:4], "year": year})


def epic_number(v: str) -> Check:
    ok = bool(re.fullmatch(r"[A-Z]{3}[0-9]{7}", v))
    return Check(ok, "EPIC number format valid (3 letters + 7 digits)." if ok
                 else "Not in EPIC format (3 letters + 7 digits).")


def person_name(v: str) -> Check:
    words = v.split()
    if len(v) < 3 or not words or sum(c.isalpha() for c in v) < 3:
        return Check(False, "Too short to be a full name.")
    if len(words) > 6:
        return Check(False, "Too many words for a name: probably picked up surrounding text.")
    if len(words) == 1:
        return Check(True, "Single-word name (valid, but harder to match across documents).", {"single_word": True})
    return Check(True, "Looks like a personal name.")


def person_name_part(v: str) -> Check:
    if sum(c.isalpha() for c in v) < 2 or len(v.split()) > 4:
        return Check(False, "Not a plausible name part.")
    return Check(True, "Plausible name part.")


def _d(v: str) -> date:
    return date.fromisoformat(v)


def date_of_birth(v: str) -> Check:
    d, today = _d(v), _today()
    if d > today:
        return Check(False, "Date of birth is in the future.")
    age = today.year - d.year - ((today.month, today.day) < (d.month, d.day))
    if age > 120:
        return Check(False, f"Implies an age of {age}: not plausible.")
    return Check(True, f"Plausible date of birth (age {age}).", {"age": age, "minor": age < 18})


def year_of_birth(v: str) -> Check:
    y = int(v)
    ok = 1900 <= y <= _today().year
    return Check(ok, "Plausible year of birth." if ok else "Implausible year of birth.")


def date_not_future(v: str) -> Check:
    ok = _d(v) <= _today()
    return Check(ok, "Date is not in the future." if ok else "Issue date is in the future.")


def expiry_date(v: str) -> Check:
    expired = _d(v) < _today()
    return Check(True, ("Expired on " if expired else "Valid until ") + v + ".", {"expired": expired})


def voter_age(v: str) -> Check:
    a = int(v)
    ok = 18 <= a <= 120
    return Check(ok, f"Age {a}." if ok else f"Age {a} is not plausible for a registered voter (18+).",
                 {"age": a})


def nationality_indian(v: str) -> Check:
    ok = v.startswith("INDIA")
    return Check(ok, "Nationality: Indian." if ok else f"Unexpected nationality '{v}'.")


def address_pin(v: str) -> Check:
    from .normalise import address_pin as pin
    p = pin(v)
    if not p:
        return Check(False, "No 6-digit PIN code found: the address may be cut off or unreadable.",
                     status="unreadable")
    return Check(True, f"Address includes PIN code {p}.", {"pin": p})


VALIDATORS = {
    "pan_structure": pan_structure, "aadhaar_number": aadhaar_number, "passport_number": passport_number,
    "dl_number": dl_number, "epic_number": epic_number, "person_name": person_name,
    "person_name_part": person_name_part, "date_of_birth": date_of_birth, "year_of_birth": year_of_birth,
    "date_not_future": date_not_future, "expiry_date": expiry_date, "voter_age": voter_age,
    "nationality_indian": nationality_indian, "address_pin": address_pin,
}
