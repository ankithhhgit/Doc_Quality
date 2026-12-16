"""Generate the labelled KYC evaluation set.

    python -m dataset.kyc_generate

Writes dataset/kyc/images/*.jpg and dataset/kyc/labels.json:
  documents:    expected type, version, document status and field values
  applications: which documents form one application, expected application
                status and which identity fields should be flagged as mismatches

All people, numbers and cards are fictional (see kyc_synth.py). Seeds differ
from the ones used while developing the extractor.
"""
import json
from pathlib import Path

import numpy as np

from . import kyc_synth as K
from . import synth as S

ROOT = Path(__file__).resolve().parent / "kyc"
IMAGES = ROOT / "images"
LABELS = ROOT / "labels.json"

A, R = K.PEOPLE["ananya"], K.PEOPLE["rohan"]


def verhoeff_complete(base11: str) -> str:
    from app.kyc.validators import verhoeff_ok
    return next(base11 + str(d) for d in range(10) if verhoeff_ok(base11 + str(d)))


UNMASKED = verhoeff_complete("98765432101")


def iso(dmy):
    d, m, y = dmy.split("/")
    return f"{y}-{m}-{d}"


def truth(p, *names, **extra):
    """Expected normalised values. Identifiers are compared via fingerprint."""
    base = {
        "name": p["name"], "father_name": p["father_name"], "dob": iso(p["dob"]),
        "address": ", ".join(p["address"]).upper(), "pan_number": p["pan"],
        "dl_number": p["dl"], "epic_number": p["epic"], "passport_number": p["passport"],
        "aadhaar_number": "XXXXXXXX" + p["aadhaar_last4"],
        "expiry_date": iso(p["passport_expiry"]), "valid_till": iso(p["dl_valid"]),
        "surname": p["name"].split()[-1], "given_names": " ".join(p["name"].split()[:-1]),
    }
    return {n: base[n] for n in names} | extra


def documents():
    """(file, image, expected_type, expected_status, fields_truth, description)"""
    ph = K.photo
    land = S.landscape(np.random.default_rng(7001))
    inv = S.photograph(S.render_page("invoice"), np.random.default_rng(7002))
    yield ("pan_clear.jpg", ph(K.render_pan(A), 7101), "PAN", "DOCUMENT_COMPLETE",
           truth(A, "pan_number", "name", "father_name", "dob"), "Complete, clear PAN card.")
    yield ("pan_clear_second_photo.jpg", ph(K.render_pan(A), 7102, angle=3), "PAN", "DOCUMENT_COMPLETE",
           truth(A, "pan_number", "name", "dob"), "Another photo of the same PAN card (duplicate scenario).")
    yield ("pan_other_number.jpg", ph(K.render_pan(A, pan_override="ABCPE9876K"), 7108), "PAN", "DOCUMENT_COMPLETE",
           truth(A, "name", "dob", pan_number="ABCPE9876K"), "Same name and DOB, different (fictional) PAN number.")
    yield ("pan_partial_number.jpg", ph(K.render_pan(A, pan_visible=6), 7103), "PAN", "EXTRACTION_INCOMPLETE",
           truth(A, "name", "dob"), "Sharp photo; only the first 6 PAN characters are on the card (rest torn off).")
    yield ("pan_number_missing.jpg", ph(K.render_pan(A, pan_override=""), 7104), "PAN", "EXTRACTION_INCOMPLETE",
           truth(A, "name", "dob"), "Sharp photo; PAN number area blank/covered.")
    yield ("pan_bottom_cut.jpg", ph(K.crop_card(K.render_pan(A), 0.42), 7105), "PAN", "EXTRACTION_INCOMPLETE",
           truth(A, "pan_number"), "Card physically cut: name and date of birth missing.")
    yield ("pan_blurry.jpg", S.gaussian_blur(ph(K.render_pan(A), 7106), 3.5), "PAN", "QUALITY_FAILED",
           {}, "Out-of-focus PAN card.")
    yield ("pan_rohan.jpg", ph(K.render_pan(R), 7107, angle=1.5), "PAN", "DOCUMENT_COMPLETE",
           truth(R, "pan_number", "name", "father_name", "dob"), "Clear PAN card, second person.")
    yield ("dl_ananya.jpg", ph(K.render_driving_licence(A), 7201), "DRIVING_LICENCE", "DOCUMENT_COMPLETE",
           truth(A, "dl_number", "name", "dob", "valid_till", "address"), "Clear driving licence.")
    yield ("dl_ananya_dob_2004.jpg", ph(K.render_driving_licence(A, dob_override="12/05/2004"), 7202),
           "DRIVING_LICENCE", "DOCUMENT_COMPLETE", truth(A, "dl_number", "name", dob="2004-05-12"),
           "Driving licence whose DOB (2004) conflicts with the PAN (2005).")
    yield ("dl_rohan.jpg", ph(K.render_driving_licence(R), 7203, angle=2), "DRIVING_LICENCE", "DOCUMENT_COMPLETE",
           truth(R, "dl_number", "name", "dob", "address"), "Clear driving licence, second person.")
    yield ("dl_address_cut.jpg", ph(K.crop_card(K.render_driving_licence(A), 0.60), 7204), "DRIVING_LICENCE",
           "DOCUMENT_COMPLETE", truth(A, "dl_number", "name", "dob"),
           "Licence with the address part cut off: complete as a licence, but cannot prove address.")
    yield ("passport_data_ananya.jpg", ph(K.render_passport_data(A), 7301), "PASSPORT", "DOCUMENT_COMPLETE",
           truth(A, "passport_number", "surname", "given_names", "dob", "expiry_date"), "Passport data page.")
    yield ("passport_address_ananya.jpg", ph(K.render_passport_address(A), 7302), "PASSPORT", "DOCUMENT_COMPLETE",
           truth(A, "address", "father_name"), "Passport last page with the address.")
    yield ("passport_data_rohan_expired.jpg", ph(K.render_passport_data(R), 7303), "PASSPORT", "DOCUMENT_COMPLETE",
           truth(R, "passport_number", "dob", "expiry_date"), "Readable passport that expired on 04/03/2026.")
    yield ("passport_address_rohan.jpg", ph(K.render_passport_address(R), 7304), "PASSPORT", "DOCUMENT_COMPLETE",
           truth(R, "address"), "Passport last page, second person.")
    yield ("aadhaar_front_ananya.jpg", ph(K.render_aadhaar(A, "front"), 7401), "AADHAAR", "DOCUMENT_COMPLETE",
           truth(A, "aadhaar_number", "name", "dob"), "Masked Aadhaar card, front.")
    yield ("aadhaar_back_ananya.jpg", ph(K.render_aadhaar(A, "back"), 7402), "AADHAAR", "DOCUMENT_COMPLETE",
           truth(A, "aadhaar_number", "address"), "Masked Aadhaar card, back (address).")
    yield ("aadhaar_letter_rohan.jpg", ph(K.render_aadhaar_letter(R), 7403, canvas=(1200, 1600), scale=0.8),
           "AADHAAR", "DOCUMENT_COMPLETE", truth(R, "aadhaar_number", "name", "dob", "address"), "Masked e-Aadhaar letter.")
    yield ("aadhaar_unmasked_rohan.jpg", ph(K.render_aadhaar(R, "front", masked=False, full_number=f"{UNMASKED[:4]} {UNMASKED[4:8]} {UNMASKED[8:]}"), 7404),
           "AADHAAR", "DOCUMENT_COMPLETE", truth(R, "name", "dob", aadhaar_number=UNMASKED),
           "Aadhaar front with the full number visible: readable, but must be redacted (policy).")
    yield ("voter_new_rohan.jpg", ph(K.render_voter_id(R, "new"), 7501, canvas=(1200, 1600)), "VOTER_ID",
           "DOCUMENT_COMPLETE", truth(R, "epic_number", "name", "dob", "address"), "Voter ID, date-of-birth version.")
    yield ("voter_old_ananya.jpg", ph(K.render_voter_id(A, "old"), 7502, canvas=(1200, 1600)), "VOTER_ID",
           "DOCUMENT_COMPLETE", truth(A, "epic_number", "name", "address"), "Voter ID, older age-as-on version.")
    yield ("form60_rohan.jpg", ph(K.render_form60(R), 7601, canvas=(1200, 1600), scale=0.8), "FORM_60",
           "DOCUMENT_COMPLETE", truth(R, "name", "dob", "address"), "Form 60 (no PAN).")
    yield ("unrelated_landscape.jpg", land, None, "DOCUMENT_UNIDENTIFIED", {}, "Landscape photo, not a document.")
    yield ("unsupported_invoice.jpg", inv, None, "DOCUMENT_UNIDENTIFIED", {}, "A real document, but not a KYC type.")


APPLICATIONS = [
    ("pan_dl", ["pan_clear.jpg", "dl_ananya.jpg"], "READY_FOR_VERIFICATION", [], "PAN + driving licence, consistent."),
    ("pan_dl_dob_conflict", ["pan_clear.jpg", "dl_ananya_dob_2004.jpg"], "NEEDS_REVIEW", ["dob"], "DOB 2005 vs 2004."),
    ("pan_passport", ["pan_clear.jpg", "passport_data_ananya.jpg", "passport_address_ananya.jpg"], "READY_FOR_VERIFICATION", [], "PAN + passport (both pages)."),
    ("pan_passport_no_address_page", ["pan_clear.jpg", "passport_data_ananya.jpg"], "ACTION_REQUIRED", [], "Passport data page alone has no address."),
    ("form60_dl", ["form60_rohan.jpg", "dl_rohan.jpg"], "READY_FOR_VERIFICATION", [], "Form 60 instead of PAN."),
    ("partial_pan_dl", ["pan_partial_number.jpg", "dl_ananya.jpg"], "ACTION_REQUIRED", [], "PAN number cut off."),
    # Label corrected: a second photo of the SAME PAN is harmless (shown as a note
    # and ignored). Blocking it would make the user do work for no benefit.
    ("duplicate_pan", ["pan_clear.jpg", "pan_clear_second_photo.jpg", "dl_ananya.jpg"], "READY_FOR_VERIFICATION", [], "Second photo of the same PAN: a note, ignored."),
    ("two_different_pans", ["pan_clear.jpg", "pan_other_number.jpg", "dl_ananya.jpg"], "NEEDS_REVIEW", [], "Two different PAN numbers for one applicant: identity conflict."),
    ("blurry_pan_only", ["pan_blurry.jpg"], "ACTION_REQUIRED", [], "Blurry PAN."),
    ("pan_and_unrelated", ["pan_clear.jpg", "unrelated_landscape.jpg"], "ACTION_REQUIRED", [], "Unrelated image uploaded."),
    ("expired_passport", ["pan_rohan.jpg", "passport_data_rohan_expired.jpg", "passport_address_rohan.jpg"], "VALIDATION_FAILED", [], "Only OVD is an expired passport."),
    ("pan_aadhaar_card", ["pan_clear.jpg", "aadhaar_front_ananya.jpg", "aadhaar_back_ananya.jpg"], "READY_FOR_VERIFICATION", [], "PAN + masked Aadhaar (front and back)."),
    ("pan_aadhaar_letter", ["pan_rohan.jpg", "aadhaar_letter_rohan.jpg"], "READY_FOR_VERIFICATION", [], "PAN + e-Aadhaar letter."),
    ("unmasked_aadhaar", ["pan_rohan.jpg", "aadhaar_unmasked_rohan.jpg"], "VALIDATION_FAILED", [], "Aadhaar not redacted."),
    ("pan_voter", ["pan_rohan.jpg", "voter_new_rohan.jpg"], "READY_FOR_VERIFICATION", [], "PAN + voter ID."),
    ("pan_dl_address_cut", ["pan_clear.jpg", "dl_address_cut.jpg"], "ACTION_REQUIRED", [], "Licence without address."),
    ("pan_only", ["pan_clear.jpg"], "INCOMPLETE", [], "No OVD yet."),
    ("different_people", ["pan_clear.jpg", "dl_rohan.jpg"], "NEEDS_REVIEW", ["name", "dob", "father_name"], "PAN and licence of different people."),
]


def main():
    IMAGES.mkdir(parents=True, exist_ok=True)
    for old in IMAGES.glob("*.jpg"):
        old.unlink()
    docs = []
    for file, img, dtype, status, fields, desc in documents():
        img.save(IMAGES / file, "JPEG", quality=90)
        docs.append({"file": file, "expected_type": dtype, "expected_status": status,
                     "fields": fields, "description": desc})
    apps = [{"id": i, "documents": d, "expected_status": s, "expected_mismatches": m, "description": desc}
            for i, d, s, m, desc in APPLICATIONS]
    LABELS.write_text(json.dumps({
        "note": "Synthetic, fictional data. Field values are ground truth for extraction accuracy; "
                "identifiers are compared by keyed fingerprint so the evaluator never prints them.",
        "workflow": "individual_bank_account", "documents": docs, "applications": apps}, indent=2))
    print(f"wrote {len(docs)} documents and {len(apps)} applications to {ROOT}")


if __name__ == "__main__":
    main()
