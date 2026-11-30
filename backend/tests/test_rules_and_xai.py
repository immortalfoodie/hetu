import gzip

import pytest

from app import aadhaar_qr
from app.rules import engine
from app.rules.catalog import VENTURES
from app.validators import (validate_aadhaar, validate_dob, validate_ifsc, validate_mobile, validate_pan,
                            verhoeff_digit, verhoeff_valid)

READY = {
    "dairy": {"research": "done", "capital": "arranged", "land": "ready", "animals": "purchased", "buyer": "agreement", "operating": "no"},
    "ecommerce": {"product": "clear", "research": "done", "supply": "ready", "capital": "arranged", "bank_pan": "both", "operating": "no"},
    "food": {"research": "done", "capital": "partial", "premises": "ready", "trial": "some", "operating": "no"},
}


# ---------------------------------------------------------------- readiness (rules decide)
def test_idea_stage_keeps_forms_locked():
    stage, rec = engine.assess_readiness("dairy", {"research": "none", "capital": "none", "land": "none",
                                                   "animals": "none", "buyer": "none", "operating": "no"})
    assert stage == 0
    assert "locked" in rec.explanation_en.lower()
    assert rec.counterfactual_en  # tells the user what would move them forward
    tasks, _ = engine.build_roadmap("dairy", stage)
    assert all(t["locked"] for t in tasks if t["form_id"])


@pytest.mark.parametrize("venture", list(READY))
def test_ready_users_reach_stage_3(venture):
    stage, rec = engine.assess_readiness(venture, READY[venture])
    assert stage == 3
    assert rec.is_complete()
    tasks, _ = engine.build_roadmap(venture, stage)
    assert any(t["form_id"] and not t["locked"] for t in tasks)


def test_operating_business_is_stage_4():
    stage, _ = engine.assess_readiness("dairy", {**READY["dairy"], "operating": "yes"})
    assert stage == 4


def test_stage_is_deterministic():
    a = engine.assess_readiness("food", READY["food"])[0]
    b = engine.assess_readiness("food", dict(reversed(list(READY["food"].items()))))[0]
    assert a == b


# ---------------------------------------------------------------- task tags: digital vs offline
def test_dairy_is_hybrid_ecommerce_is_digital():
    _, d = engine.build_roadmap("dairy", 1)
    _, e = engine.build_roadmap("ecommerce", 1)
    assert d.detail["counts"]["offline"] > 0
    assert e.detail["counts"]["offline"] == 0
    assert e.detail["counts"]["auto"] > 0


def test_every_task_has_a_reason():
    for vid in VENTURES:
        tasks, _ = engine.build_roadmap(vid, 2)
        for t in tasks:
            assert t["tag"] in ("auto", "approve", "offline")
            assert t["tag_reason_en"] and t["tag_reason_hi"] and t["tag_rule"]


def test_forms_always_need_user_approval():
    for vid in VENTURES:
        tasks, _ = engine.build_roadmap(vid, 3)
        assert all(t["tag"] == "approve" for t in tasks if t["form_id"])


# ---------------------------------------------------------------- schemes
def test_scheme_rules_explain_each_criterion():
    res, rec = engine.check_schemes({"venture": "dairy", "stage": 3, "loan_band": "50k-5L", "existing_business": False,
                                     "social_category": "General", "gender": "Female"})
    by = {r["id"]: r for r in res}
    assert by["mudra"]["status"] == "likely"
    assert by["standup"]["status"] == "not_eligible"          # loan below ₹10 lakh
    assert by["standup"]["counterfactual_en"]
    assert by["kcc_ah"]["status"] == "likely"
    assert rec.is_complete()


def test_scheme_unknowns_are_maybe_not_guessed():
    res, _ = engine.check_schemes({"venture": "ecommerce", "stage": 1})
    assert {r["id"]: r["status"] for r in res}["mudra"] == "maybe"


def test_intake_keyword_rules():
    v, rec = engine.identify_venture("mujhe doodh ka business karna hai, 5 bhains")
    assert v == "dairy" and rec.user_can_override
    v, _ = engine.identify_venture("मुझे ऑनलाइन दुकान खोलनी है")
    assert v == "ecommerce"
    v, rec = engine.identify_venture("something unrelated")
    assert v is None and rec.confidence == 0.0


# ---------------------------------------------------------------- validators
def test_verhoeff():
    base = "49876543210"
    full = base + verhoeff_digit(base)
    assert verhoeff_valid(full)
    bad = full[:-1] + str((int(full[-1]) + 1) % 10)
    assert not verhoeff_valid(bad)
    assert validate_aadhaar(full)[0] and not validate_aadhaar(bad)[0]
    assert not validate_aadhaar("123456789012")[0]   # cannot start with 1


def test_other_validators():
    assert validate_pan("abcpk1234f") == (True, "ABCPK1234F", validate_pan("ABCPK1234F")[2])
    assert not validate_pan("ABC1234567")[0]
    assert validate_mobile("+91 98765 43210")[1] == "9876543210"
    assert not validate_mobile("5876543210")[0]
    assert validate_ifsc("SBIN0001234")[0] and not validate_ifsc("SBIN1001234")[0]
    assert not validate_dob("01/01/2020")[0]        # under 18


# ---------------------------------------------------------------- Aadhaar Secure QR (synthetic sample)
def _synthetic_secure_qr(v2=True):
    fields = ["3", "12342025010112345678", "Sita Devi", "15-08-1990", "F", "W/O Ram", "Indore", "Near Temple",
              "12", "Vijay Nagar", "452010", "Vijay Nagar", "Madhya Pradesh", "Main Road", "Indore", "Indore"]
    if v2:
        fields = ["V2"] + fields + ["9876"]
    payload = b"\xff".join(f.encode("iso-8859-1") for f in fields) + b"\xff" + b"\x00" * 64 + b"S" * 256
    raw = gzip.compress(payload)
    return str(int.from_bytes(raw, "big"))


@pytest.mark.parametrize("v2", [True, False])
def test_secure_qr_decodes_without_full_aadhaar(v2):
    r = aadhaar_qr.decode(_synthetic_secure_qr(v2))
    assert r["name"] == "Sita Devi" and r["gender"] == "Female" and r["pincode"] == "452010"
    assert r["aadhaar_last4"] == "1234" and r["aadhaar_full"] is None
    assert r["signature"] == "not_checked"          # no UIDAI cert configured -> never claims "verified"
    assert aadhaar_qr.confidence_for(r) < 1.0


def test_legacy_xml_qr():
    xml = '<?xml version="1.0"?><PrintLetterBarcodeData uid="234567890124" name="Sita Devi" gender="F" yob="1990" pc="452010" state="Madhya Pradesh" dist="Indore"/>'
    r = aadhaar_qr.decode(xml)
    assert r["signature"] == "unsigned" and r["aadhaar_full"] == "234567890124"


def test_garbage_qr_rejected():
    with pytest.raises(aadhaar_qr.QRDecodeError):
        aadhaar_qr.decode("hello")


def test_secure_qr_signature_verified_against_any_configured_certificate(tmp_path, monkeypatch):
    import datetime
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.x509.oid import NameOID
    from app import config

    def make_cert(key):
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")])
        now = datetime.datetime.now(datetime.timezone.utc)
        return (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(1).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    signer, other = rsa.generate_private_key(public_exponent=65537, key_size=2048), rsa.generate_private_key(public_exponent=65537, key_size=2048)
    fields = ["V2", "3", "12342025010112345678", "Sita Devi", "15-08-1990", "F", "W/O Ram", "Indore", "", "12", "Vijay Nagar",
              "452010", "Vijay Nagar", "Madhya Pradesh", "Main Road", "Indore", "Indore", "9876"]
    signed = b"\xff".join(f.encode("iso-8859-1") for f in fields) + b"\xff" + b"\x00" * 64
    payload = signed + signer.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    qr = str(int.from_bytes(gzip.compress(payload), "big"))
    (tmp_path / "old.cer").write_bytes(make_cert(other).public_bytes(serialization.Encoding.DER))     # wrong key
    monkeypatch.setattr(config, "UIDAI_CERT_PATH", str(tmp_path))
    assert aadhaar_qr.decode(qr)["signature"] == "invalid"
    (tmp_path / "current.pem").write_bytes(make_cert(signer).public_bytes(serialization.Encoding.PEM))
    r = aadhaar_qr.decode(qr)
    assert r["signature"] == "valid" and aadhaar_qr.confidence_for(r) == 1.0 and r["name"] == "Sita Devi"
