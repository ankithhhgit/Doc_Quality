"""Synthetic, fictional Indian public-document images for the KYC layer.

Every card says "SPECIMEN - SYNTHETIC TEST DATA". Layouts are simplified
text-only approximations of where each document prints its fields: no emblems,
logos, holograms, photos or official artwork are reproduced. Names and numbers
are invented (identifiers are only *format*-valid, generated for tests).

    render_pan(person)                 PAN card
    render_aadhaar(person, side)       Aadhaar card front / back (masked number)
    render_aadhaar_letter(person)      e-Aadhaar / letter (front + address)
    render_passport_data(person)       passport data page with MRZ
    render_passport_address(person)    passport last page (address)
    render_driving_licence(person)     driving licence card
    render_voter_id(person, version)   EPIC: "new" (DOB) or "old" (age)
    render_form60(person)              Form 60 (person without a PAN)

`crop_card(img, keep)` cuts part of a card *before* it is photographed: the
result is a sharp, complete-looking card outline with information missing,
which the image-quality gate cannot notice - exactly what the KYC layer is for.
"""
from datetime import date

from PIL import Image, ImageDraw

from . import synth as S

INK = (20, 20, 28)
MUTED = (70, 70, 82)
CARD = (236, 238, 232)
SPECIMEN = "SPECIMEN - SYNTHETIC TEST DATA"

PEOPLE = {
    "ananya": {
        "name": "ANANYA RAO SAMPLE", "father_name": "VIKRAM RAO SAMPLE",
        "dob": "12/05/2005", "gender": "FEMALE",
        "address": ["Flat 4B, Test Residency", "12 Example Road, Indiranagar", "Bengaluru, Karnataka 560038"],
        "pin": "560038",
        "pan": "ABCPE1234F", "aadhaar_last4": "4821", "dl": "KA0120230012345",
        "epic": "XYZ1234567", "passport": "Z1234567",
        "passport_issue": "10/01/2023", "passport_expiry": "09/01/2033",
        "dl_issue": "15/06/2023", "dl_valid": "11/05/2045",
    },
    "rohan": {
        "name": "ROHAN MEHTA TESTCASE", "father_name": "SURESH MEHTA TESTCASE",
        "dob": "03/11/1990", "gender": "MALE",
        "address": ["House 22, Sample Nagar", "Near Demo Park, Kothrud", "Pune, Maharashtra 411038"],
        "pin": "411038",
        "pan": "BQRPM5678K", "aadhaar_last4": "7310", "dl": "MH1220150004567",
        "epic": "QWE7654321", "passport": "Y7654321",
        "passport_issue": "05/03/2016", "passport_expiry": "04/03/2026",
        "dl_issue": "20/02/2015", "dl_valid": "02/11/2030",
    },
}


def _t(d, xy, s, size, fill=INK):
    d.text(xy, s, font=S.font(size), fill=fill)


def _card(size=(1012, 638)):
    img = Image.new("RGB", size, CARD)
    return img, ImageDraw.Draw(img)


def _header(d, w, title, sub, colour):
    d.rectangle((0, 0, w, 96), fill=colour)
    _t(d, (28, 12), title, 34, (250, 250, 250))
    _t(d, (28, 56), sub, 22, (235, 235, 240))


def _photo_box(d, x, y, w=170, h=210):
    d.rectangle((x, y, x + w, y + h), outline=INK, width=2, fill=(208, 212, 218))
    _t(d, (x + 40, y + h // 2 - 12), "PHOTO", 22, MUTED)


def _footer(d, w, h):
    _t(d, (28, h - 36), SPECIMEN, 18, MUTED)


# ------------------------------------------------------------------- PAN --

def render_pan(p, pan_override=None, pan_visible=None):
    """pan_visible=k: only the first k characters of the number are printed
    (the rest torn off / covered), simulating a partly missing identifier."""
    img, d = _card()
    w, h = img.size
    _header(d, w, "INCOME TAX DEPARTMENT", "GOVT. OF INDIA", (52, 92, 150))
    _photo_box(d, 28, 120)
    x = 230
    _t(d, (x, 118), "Permanent Account Number Card", 24, MUTED)
    number = pan_override if pan_override is not None else p["pan"]
    _t(d, (x, 150), number[:pan_visible] if pan_visible else number, 40)
    rows = [("Name", p["name"]), ("Father's Name", p["father_name"]), ("Date of Birth", p["dob"])]
    y = 222
    for label, value in rows:
        _t(d, (x, y), label, 22, MUTED)
        _t(d, (x, y + 28), value, 30)
        y += 82
    _footer(d, w, h)
    return img


# --------------------------------------------------------------- Aadhaar --

def render_aadhaar(p, side="front", masked=True, full_number=None):
    img, d = _card()
    w, h = img.size
    _header(d, w, "GOVERNMENT OF INDIA", "Unique Identification Authority of India", (150, 72, 40))
    number = full_number if (not masked and full_number) else f"XXXX XXXX {p['aadhaar_last4']}"
    if side == "front":
        _photo_box(d, 28, 120)
        x, y = 230, 130
        _t(d, (x, y), p["name"], 30)
        _t(d, (x, y + 60), f"DOB: {p['dob']}", 28)
        _t(d, (x, y + 110), p["gender"], 28)
    else:
        x, y = 28, 120
        _t(d, (x, y), "Address:", 26, MUTED)
        _t(d, (x, y + 38), f"S/O {p['father_name']},", 26)
        for i, line in enumerate(p["address"]):
            _t(d, (x, y + 76 + 38 * i), line, 26)
    _t(d, (w // 2 - 190, h - 110), number, 40)
    _footer(d, w, h)
    return img


def render_aadhaar_letter(p, masked=True, full_number=None):
    img = Image.new("RGB", (850, 1100), CARD)
    d = ImageDraw.Draw(img)
    w, h = img.size
    _header(d, w, "GOVERNMENT OF INDIA", "Unique Identification Authority of India", (150, 72, 40))
    _t(d, (60, 130), "e-Aadhaar letter", 28)
    _t(d, (60, 190), "To", 24, MUTED)
    _t(d, (60, 222), p["name"], 26)
    _t(d, (60, 256), f"S/O {p['father_name']},", 24)
    for i, line in enumerate(p["address"]):
        _t(d, (60, 290 + 34 * i), line, 24)
    _t(d, (60, 450), "Aadhaar no. issued: 01/02/2020", 22, MUTED)
    d.line((60, 520, w - 60, 520), fill=MUTED, width=2)
    _photo_box(d, 60, 560, 150, 180)
    _t(d, (240, 570), p["name"], 26)
    _t(d, (240, 612), f"DOB: {p['dob']}", 26)
    _t(d, (240, 652), p["gender"], 26)
    number = full_number if (not masked and full_number) else f"XXXX XXXX {p['aadhaar_last4']}"
    _t(d, (200, 800), number, 44)
    _t(d, (60, h - 60), SPECIMEN, 20, MUTED)
    return img


# -------------------------------------------------------------- Passport --

def _mrz_check(s):
    vals = {**{str(i): i for i in range(10)}, "<": 0,
            **{chr(c): c - 55 for c in range(ord("A"), ord("Z") + 1)}}
    return str(sum(vals[ch] * (7, 3, 1)[i % 3] for i, ch in enumerate(s)) % 10)


def _yymmdd(dmy):
    dd, mm, yyyy = dmy.split("/")
    return yyyy[2:] + mm + dd


def mrz_lines(p):
    surname, *given = p["name"].split()[::-1][:1] + p["name"].split()[:-1]
    l1 = f"P<IND{surname}<<{'<'.join(given)}".ljust(44, "<")[:44]
    num = p["passport"].ljust(9, "<")
    dob, exp = _yymmdd(p["dob"]), _yymmdd(p["passport_expiry"])
    sex = p["gender"][0]
    personal = "<" * 14
    body = num + _mrz_check(num) + "IND" + dob + _mrz_check(dob) + sex + exp + _mrz_check(exp) + personal + _mrz_check(personal)
    composite = num + _mrz_check(num) + dob + _mrz_check(dob) + exp + _mrz_check(exp) + personal + _mrz_check(personal)
    return l1, body + _mrz_check(composite)


def render_passport_data(p, expiry_override=None):
    q = {**p, **({"passport_expiry": expiry_override} if expiry_override else {})}
    img, d = _card((1100, 760))
    w, h = img.size
    _header(d, w, "REPUBLIC OF INDIA", "PASSPORT", (40, 60, 110))
    _photo_box(d, 30, 120, 190, 240)
    surname, given = q["name"].split()[-1], " ".join(q["name"].split()[:-1])
    x = 250
    cells = [((x, 112), "Type", "P"), ((x + 140, 112), "Country Code", "IND"),
             ((x + 380, 112), "Passport No.", q["passport"]),
             ((x, 186), "Surname", surname), ((x, 256), "Given Name(s)", given),
             ((x, 326), "Nationality", "INDIAN"), ((x + 260, 326), "Sex", q["gender"][0]),
             ((x + 400, 326), "Date of Birth", q["dob"]),
             ((x, 396), "Place of Birth", "BENGALURU"),
             ((x, 466), "Date of Issue", q["passport_issue"]),
             ((x + 300, 466), "Date of Expiry", q["passport_expiry"])]
    for (cx, cy), label, value in cells:
        _t(d, (cx, cy), label, 20, MUTED)
        _t(d, (cx, cy + 24), value, 28)
    l1, l2 = mrz_lines(q)
    d.rectangle((0, h - 150, w, h), fill=(246, 246, 242))
    _t(d, (30, h - 136), l1, 30)
    _t(d, (30, h - 90), l2, 30)
    _t(d, (w - 420, 70), SPECIMEN, 16, (230, 230, 235))
    return img


def render_passport_address(p):
    img, d = _card((1100, 760))
    w, h = img.size
    _t(d, (30, 30), "REPUBLIC OF INDIA - PASSPORT (last page)", 26, MUTED)
    rows = [("Name of Father / Legal Guardian", p["father_name"]),
            ("Name of Mother", "SAMPLE MOTHER NAME"),
            ("Address", None)]
    y = 100
    for label, value in rows:
        _t(d, (30, y), label, 22, MUTED)
        if value:
            _t(d, (30, y + 28), value, 28)
            y += 86
        else:
            for i, line in enumerate(p["address"]):
                _t(d, (30, y + 30 + 38 * i), line, 28)
            y += 40 + 38 * len(p["address"]) + 20
    _t(d, (30, y + 10), "Old Passport No. with Date and Place of Issue", 20, MUTED)
    _t(d, (30, y + 38), "NIL", 26)
    _t(d, (30, y + 100), "File No.", 20, MUTED)
    _t(d, (30, y + 128), "BN1000000000023", 26)
    _t(d, (30, h - 40), SPECIMEN, 18, MUTED)
    return img


# ------------------------------------------------------- Driving licence --

def render_driving_licence(p, dob_override=None):
    img, d = _card()
    w, h = img.size
    _header(d, w, "INDIAN UNION DRIVING LICENCE", "Issued by Transport Department, Karnataka", (30, 110, 90))
    _photo_box(d, 28, 120, 160, 200)
    dl = p["dl"]
    x = 215
    _t(d, (x, 112), "DL No.", 20, MUTED)
    _t(d, (x, 136), f"{dl[:4]} {dl[4:]}", 32)
    rows = [((x, 190), "Name", p["name"]),
            ((x, 254), "S/D/W of", p["father_name"]),
            ((x, 318), "Date of Birth", dob_override or p["dob"]),
            ((x + 300, 318), "Valid Till", p["dl_valid"]),
            ((x + 560, 318), "Issue Date", p["dl_issue"])]
    for (cx, cy), label, value in rows:
        _t(d, (cx, cy), label, 20, MUTED)
        _t(d, (cx, cy + 24), value, 26)
    _t(d, (28, 400), "Address:", 20, MUTED)
    for i, line in enumerate(p["address"]):
        _t(d, (28, 426 + 32 * i), line, 24)
    _t(d, (w - 300, 540), "Class: LMV, MCWG", 20)
    _footer(d, w, h)
    return img


# --------------------------------------------------------------- Voter ID --

def render_voter_id(p, version="new"):
    img, d = _card((638, 1012))           # EPIC cards are portrait
    w, h = img.size
    d.rectangle((0, 0, w, 110), fill=(90, 60, 130))
    _t(d, (24, 14), "ELECTION COMMISSION OF INDIA", 26, (250, 250, 250))
    _t(d, (24, 54), "Elector Photo Identity Card", 24, (235, 235, 240))
    _t(d, (24, 140), p["epic"], 38)
    _photo_box(d, 24, 200, 160, 200)
    y = 430
    rows = [("Elector's Name", p["name"]), ("Father's Name", p["father_name"])]
    if version == "new":
        rows += [("Gender", p["gender"]), ("Date of Birth", p["dob"])]
    else:
        age = 2024 - int(p["dob"][-4:])
        rows += [("Sex", p["gender"][0]), ("Age as on 01.01.2024", str(age))]
    for label, value in rows:
        _t(d, (24, y), f"{label}:", 20, MUTED)
        _t(d, (24, y + 26), value, 26)
        y += 76
    _t(d, (24, y), "Address:", 20, MUTED)
    for i, line in enumerate(p["address"]):
        _t(d, (24, y + 28 + 30 * i), line, 22)
    _t(d, (24, h - 40), SPECIMEN, 16, MUTED)
    return img


# ---------------------------------------------------------------- Form 60 --

def render_form60(p):
    img = Image.new("RGB", (850, 1100), CARD)
    d = ImageDraw.Draw(img)
    w, h = img.size
    _t(d, (300, 40), "FORM NO. 60", 34)
    _t(d, (60, 92), "[See second proviso to rule 114B]", 20, MUTED)
    _t(d, (60, 122), "Form for declaration to be filed by an individual who does", 20, MUTED)
    _t(d, (60, 148), "not have a permanent account number (PAN)", 20, MUTED)
    rows = [("First Name / Surname", p["name"]), ("Date of Birth", p["dob"]),
            ("Father's Name", p["father_name"])]
    y = 210
    for label, value in rows:
        _t(d, (60, y), f"{label}:", 22, MUTED)
        _t(d, (60, y + 30), value, 28)
        y += 86
    _t(d, (60, y), "Address:", 22, MUTED)
    for i, line in enumerate(p["address"]):
        _t(d, (60, y + 32 + 36 * i), line, 26)
    y += 32 + 36 * len(p["address"]) + 40
    _t(d, (60, y), "Transaction: Opening an account with a bank", 22)
    _t(d, (60, y + 60), "Verification: I hereby declare that the above is true.", 20)
    _t(d, (60, y + 130), "Signature of declarant: ________________", 22)
    _t(d, (60, h - 60), SPECIMEN, 20, MUTED)
    return img


# ----------------------------------------------------------------- helpers --

def crop_card(img, keep=0.62, side="bottom"):
    """Keep only part of the card (the rest is physically missing)."""
    w, h = img.size
    box = {"bottom": (0, 0, w, int(h * keep)), "right": (0, 0, int(w * keep), h)}[side]
    return img.crop(box)


def photo(card, seed, canvas=(1600, 1200), scale=0.72, angle=-2.0, **kw):
    import numpy as np
    rng = np.random.default_rng(seed)
    return S.photograph(card, rng, canvas=canvas, scale=scale, angle=angle, **kw)


def today():
    return date.today()
