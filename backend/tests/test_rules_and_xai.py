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


def _int_to_decimal(n: int) -> str:
    parts = []
    while n:
        n, rem = divmod(n, 10**9)
        parts.append(f"{rem:09d}")
    return "".join(reversed(parts)).lstrip("0") or "0"


def test_secure_qr_exceeding_4300_digits_decodes_and_verifies(tmp_path, monkeypatch):
    import datetime
    import hashlib
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.x509.oid import NameOID
    from app import config

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test-4300")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(2).not_valid_before(now).not_valid_after(now + datetime.timedelta(days=1)).sign(key, hashes.SHA256()))
    (tmp_path / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    monkeypatch.setattr(config, "UIDAI_CERT_PATH", str(tmp_path))

    long_street = "Long Street " + ("A" * 240) + " <script>"
    fields = ["V2", "3", "12342025010112345678", "Sita Devi", "15-08-1990", "F", "W/O Ram", "Indore",
              "Near Temple", "12", "Vijay Nagar", "452010", "Vijay Nagar", "MAHARASHTRA", long_street, "Indore", "Indore", "9876"]
    photo = b"".join(hashlib.sha256(f"p-{i}".encode()).digest() for i in range(55))[:1750]
    signed = b"\xff".join(f.encode("iso-8859-1") for f in fields) + b"\xff" + photo
    payload = signed + key.sign(signed, padding.PKCS1v15(), hashes.SHA256())
    qr = _int_to_decimal(int.from_bytes(gzip.compress(payload), "big"))
    assert len(qr) > 4500

    r = aadhaar_qr.decode(qr)
    assert r["signature"] == "valid"
    assert r["name"] == "Sita Devi"
    assert r["state"] == "Maharashtra"
    assert len(r["address_line"]) <= 200 and "<" not in r["address_line"]


def test_secure_qr_state_aliases_and_legacy_xml_ampersand():
    fields = ["3", "12342025010112345678", "Sita Devi", "15-08-1990", "F", "", "New Delhi", "",
              "12", "Connaught Place", "110001", "Connaught Place", "NCT OF DELHI", "Block A", "New Delhi", "Delhi"]
    payload = b"\xff".join(f.encode("iso-8859-1") for f in fields) + b"\xff" + b"\x00" * 64 + b"S" * 256
    qr = _int_to_decimal(int.from_bytes(gzip.compress(payload), "big"))
    assert aadhaar_qr.decode(qr)["state"] == "Delhi"

    xml = '<?xml version="1.0"?><PrintLetterBarcodeData uid="234567890124" name="Sita & Ram" gender="F" yob="1990" loc="Sector 4 & 5" pc="751001" state="Orissa" dist="Khordha"/>'
    rx = aadhaar_qr.decode(xml)
    assert rx["name"] == "Sita & Ram" and rx["state"] == "Odisha"


def test_copyright_required_fields_unique_and_qr_intake(server):
    from app.forms.specs import required_vault_fields
    from test_e2e import Client

    req = required_vault_fields("copyright")
    assert len(req) == len(set(req)) and req.count("name") == 1

    c = Client()
    c.call("POST", "/api/session")
    assert c.call("POST", "/api/consent", {"purpose": "form_copyright"})[0] == 200

    import hashlib
    fields = ["V2", "3", "12342025010112345678", "Sita Devi", "15-08-1990", "F", "W/O Ram", "Indore",
              "Near Temple", "12", "Vijay Nagar", "452010", "Vijay Nagar", "MAHARASHTRA", "Main Road", "Indore", "Indore", "9876"]
    photo = b"".join(hashlib.sha256(f"c-{i}".encode()).digest() for i in range(55))[:1750]
    payload = b"\xff".join(f.encode("iso-8859-1") for f in fields) + b"\xff" + photo + b"S" * 256
    qr = _int_to_decimal(int.from_bytes(gzip.compress(payload), "big"))
    assert len(qr) > 4500

    st, res = c.call("POST", "/api/vault/aadhaar-qr", {"qr_text": qr})
    assert st == 200 and res["ok"] is True
    for k in ("name", "address_line", "district", "state", "pincode"):
        assert k in res["stored"], res
    assert "please type it" not in res["decision"]["explanation_en"]
    c.call("POST", "/api/delete-all")


def test_digilocker_qr_detected_with_clear_guidance(server):
    from test_e2e import Client

    dl_qr = '["5005","1","Y","' + ("A" * 460) + '"]'
    assert aadhaar_qr.is_digilocker_qr(dl_qr) is True
    assert aadhaar_qr.is_digilocker_qr("https://verify.digilocker.gov.in/verify/abc") is True

    c = Client()
    c.call("POST", "/api/session")
    st, res = c.call("POST", "/api/vault/aadhaar-qr", {"qr_text": dl_qr})
    assert st == 200 and res["ok"] is False and res["reason"] == "digilocker_qr"
    assert "DigiLocker" in res["note"]
    c.call("POST", "/api/delete-all")
