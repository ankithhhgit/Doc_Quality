"""KYC layer, unit level: validators, normalisers, masking, registry.

All identifiers here are synthetic: format-valid strings made up for tests.
"""
import json
import logging
from datetime import date, timedelta

import pytest

from app.kyc import masking, normalise as N, validators as V
from app.kyc.registry import CONFIG, SchemaError, _schema, schemas, workflows


# ---------------------------------------------------------------- PAN --

def test_pan_valid_individual():
    c = V.pan_structure("ABCPE1234F")
    assert c.ok and c.facts["holder_type"] == "P" and c.facts["holder_type_name"] == "individual"
    assert "not verified" in c.message.lower()          # never claims authenticity


def test_pan_company_holder_type_is_a_fact_not_a_failure():
    c = V.pan_structure("ABCCE1234F")
    assert c.ok and c.facts["holder_type"] == "C"


@pytest.mark.parametrize("bad", ["ABCPE1234", "ABCP31234F", "1BCPE1234F", "ABCXE1234F"])
def test_pan_invalid(bad):
    assert not V.pan_structure(bad).ok


# ------------------------------------------------------------ Aadhaar --

def _verhoeff_complete(base11):
    return next(base11 + str(d) for d in range(10) if V.verhoeff_ok(base11 + str(d)))


def test_aadhaar_masked_is_accepted_and_flagged_masked():
    c = V.aadhaar_number("XXXXXXXX4821")
    assert c.ok and c.facts["masked"] is True


def test_aadhaar_unmasked_valid_checksum_is_flagged_unmasked():
    num = _verhoeff_complete("98765432101")
    c = V.aadhaar_number(num)
    assert c.ok and c.facts["masked"] is False


def test_aadhaar_unmasked_bad_checksum_fails():
    num = _verhoeff_complete("98765432101")
    wrong = num[:-1] + str((int(num[-1]) + 1) % 10)
    assert not V.aadhaar_number(wrong).ok


@pytest.mark.parametrize("bad", ["123456789012", "XXXX4821", "XXXXXXXX48A1"])
def test_aadhaar_invalid(bad):
    assert not V.aadhaar_number(bad).ok      # starts with 1 / too short / letter


# ------------------------------------------------- passport, DL, EPIC --

def test_passport_number_format():
    assert V.passport_number("Z1234567").ok
    assert not V.passport_number("21234567").ok
    assert not V.passport_number("Z123456").ok


def test_dl_number_format_state_and_year():
    ok = V.dl_number("KA0120230012345")
    assert ok.ok and ok.facts == {"state": "KA", "rto": "01", "year": 2023}
    assert not V.dl_number("XX0120230012345").ok            # not a state code
    assert not V.dl_number("KA0118900012345").ok            # implausible year
    assert not V.dl_number("KA012023001234").ok             # too short


def test_epic_format():
    assert V.epic_number("XYZ1234567").ok
    assert not V.epic_number("XY12345678").ok


# -------------------------------------------------------------- dates --

def test_dob_rules():
    assert V.date_of_birth("2005-05-12").ok
    assert not V.date_of_birth((date.today() + timedelta(days=1)).isoformat()).ok
    assert not V.date_of_birth("1890-01-01").ok


def test_expiry_is_a_fact_so_the_workflow_decides():
    past = V.expiry_date("2020-01-01")
    future = V.expiry_date("2040-01-01")
    assert past.ok and past.facts["expired"] is True
    assert future.ok and future.facts["expired"] is False


def test_voter_age_and_address_pin():
    assert V.voter_age("19").ok and not V.voter_age("1").ok
    assert V.address_pin("12 ROAD, BENGALURU 560038").facts["pin"] == "560038"
    missing = V.address_pin("12 ROAD, BENGALURU")
    assert not missing.ok and missing.status == "unreadable"   # cut-off address -> re-upload


# -------------------------------------------------------- normalisers --

@pytest.mark.parametrize("raw,iso", [("12/05/2005", "2005-05-12"), ("12-05-2005", "2005-05-12"),
                                     ("DOB: 12.05.2005", "2005-05-12"), ("l2/O5/2OO5", "2005-05-12")])
def test_date_normaliser(raw, iso):
    assert N.date_(raw)[0] == iso


def test_date_normaliser_rejects_impossible_date():
    v, notes = N.date_("31/02/2005")
    assert v is None and "not a real calendar date" in notes[0]


def test_name_normaliser():
    assert N.name("Smt. ananya  rao-sample,")[0] == "ANANYA RAO-SAMPLE"
    assert N.name("ANANYA 2RAO")[0] is None                    # digits -> not a name


def test_address_normaliser_drops_relation_prefix():
    v, _ = N.address("S/O Vikram Rao, Flat 4B,\n12 Example Road, Bengaluru 560038")
    assert v == "FLAT 4B, 12 EXAMPLE ROAD, BENGALURU 560038"


def test_template_coerces_only_where_format_forces_it():
    assert N.apply_template("KAO120230012345", "LLDDDDDDDDDDDDD")[0] == "KA0120230012345"
    fixed, fixes = N.apply_template("21234567", "LDDDDDDD")
    assert fixed == "Z1234567" and len(fixes) == 1
    assert N.apply_template("A3CDE1234F", "LLLLLDDDDL")[0] is None   # '3' cannot be a letter: no guess


# ------------------------------------------------------------ masking --

def test_mask_functions():
    assert masking.mask_pan("ABCPE1234F") == "XXXXX1234X"
    assert masking.mask_aadhaar("9876 5432 1012") == "XXXX XXXX 1012"
    assert masking.mask_aadhaar("XXXXXXXX4821") == "XXXX XXXX 4821"
    assert masking.mask_last4("Z1234567") == "****4567"


def test_mask_text_covers_pan_aadhaar_and_account_numbers():
    s = masking.mask_text("pan ABCPE1234F aadhaar 9876 5432 1012 account 001234567890123")
    assert "ABCPE1234F" not in s and "9876 5432" not in s and "001234567890123" not in s
    assert "XXXXX1234X" in s and "XXXX XXXX 1012" in s and s.endswith("0123")


def test_log_filter_masks_records(caplog):
    masking.install_log_masking()
    log = logging.getLogger("pqg")
    with caplog.at_level(logging.INFO, logger="pqg"):
        log.info("processing %s", "ABCPE1234F")
    assert "ABCPE1234F" not in caplog.text and "XXXXX1234X" in caplog.text


def test_fingerprint_is_stable_keyed_and_type_scoped():
    a = masking.fingerprint("PAN", "ABCPE1234F")
    assert a == masking.fingerprint("PAN", "ABCPE1234F")
    assert a != masking.fingerprint("PAN", "ABCPE1234G")
    assert a != masking.fingerprint("PASSPORT", "ABCPE1234F")
    assert "ABCPE" not in a and len(a) == 32


# ----------------------------------------------------------- registry --

def test_registry_loads_supported_types_and_workflow():
    assert set(schemas()) == {"PAN", "AADHAAR", "PASSPORT", "DRIVING_LICENCE", "VOTER_ID", "FORM_60"}
    wf = workflows()["individual_bank_account"]
    assert wf["requirements"][0]["any_of"] == ["PAN", "FORM_60"]


def test_registry_rejects_unknown_validator_and_field():
    raw = json.loads((CONFIG / "documents" / "pan.json").read_text())
    bad = json.loads(json.dumps(raw))
    bad["fields"]["name"]["validators"] = ["does_not_exist"]
    with pytest.raises(SchemaError):
        _schema(bad)
    bad = json.loads(json.dumps(raw))
    bad["versions"][0]["required"].append("no_such_field")
    with pytest.raises(SchemaError):
        _schema(bad)
