"""Offline decoder for the Aadhaar Secure QR code (no API needed).

Format (per UIDAI's published Secure QR specification):
  QR text = a large base-10 integer  ->  big-endian bytes  ->  gzip-compressed payload.
  Payload = fields separated by byte 0xFF, then a JPEG2000 photo, then a 256-byte RSA-SHA256 signature.
  V2 payloads start with a "V2" field. Field order:
    [V2], email_mobile_flag, reference_id, name, dob, gender, care_of, district, landmark, house,
    location, pincode, post_office, state, street, sub_district, vtc, [last4_mobile (V2)]
  reference_id = last 4 digits of Aadhaar + timestamp. The full Aadhaar number is NOT in the QR.

Signature verification needs UIDAI's public certificate (download from UIDAI, set HETU_UIDAI_CERT).
Without it we report the data as "decoded, signature not checked" with lower confidence — never as verified.

Legacy (pre-2019) Aadhaar QR codes contain plain XML including the full UID; we parse those too but
mark them unsigned and treat the UID as a full Aadhaar number (held only in the vault).
"""
import gzip
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from . import config

FIELDS = ["email_mobile_flag", "reference_id", "name", "dob", "gender", "care_of", "district",
          "landmark", "house", "location", "pincode", "post_office", "state", "street",
          "sub_district", "vtc"]
GENDER = {"M": "Male", "F": "Female", "T": "Transgender"}


class QRDecodeError(ValueError):
    pass


# Certificate expiry is deliberately not enforced: a QR printed years ago was signed while its certificate was valid,
# so we check the RSA signature against every bundled UIDAI certificate (source: uidai.gov.in → Data and Downloads).
def _cert_files() -> list[Path]:
    """HETU_UIDAI_CERT may be one certificate file or a folder of them (UIDAI has rotated certificates over time)."""
    p = Path(config.UIDAI_CERT_PATH)
    if p.is_dir():
        return sorted(f for f in p.iterdir() if f.suffix.lower() in (".cer", ".crt", ".pem"))
    return [p] if p.is_file() else []


def _verify_signature(signed: bytes, signature: bytes) -> str:
    files = _cert_files()
    if not files:
        return "not_checked"
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    for f in files:
        try:
            raw = f.read_bytes()
            cert = x509.load_pem_x509_certificate(raw) if b"BEGIN" in raw else x509.load_der_x509_certificate(raw)
            cert.public_key().verify(signature, signed, padding.PKCS1v15(), hashes.SHA256())
            return "valid"
        except Exception:
            continue
    return "invalid"


def _decode_secure(text: str) -> dict:
    n = int(text)
    raw = n.to_bytes((n.bit_length() + 7) // 8, "big")
    try:
        data = gzip.decompress(raw)
    except Exception as exc:
        raise QRDecodeError("QR number did not decompress — not an Aadhaar Secure QR") from exc
    if len(data) < 300:
        raise QRDecodeError("Payload too short")
    signed, signature = data[:-256], data[-256:]
    parts = data.split(b"\xff")
    version = parts[0].decode("ascii", "ignore") if re.fullmatch(rb"V\d{1,2}", parts[0]) else ""
    is_v2 = bool(version)            # V2 and later (V3, V4, V5…) all carry a version marker before the same field order
    if is_v2:
        parts = parts[1:]
    if len(parts) < len(FIELDS):
        raise QRDecodeError("Unexpected field count")
    vals = {k: parts[i].decode("iso-8859-1", errors="replace").strip() for i, k in enumerate(FIELDS)}
    sig_status = _verify_signature(signed, signature)
    address = ", ".join(x for x in (vals["house"], vals["street"], vals["landmark"], vals["location"],
                                    vals["vtc"], vals["sub_district"]) if x)
    return {
        "format": f"secure_qr_{version.lower()}" if version else "secure_qr",
        "signature": sig_status,
        "aadhaar_last4": vals["reference_id"][:4] if vals["reference_id"][:4].isdigit() else None,
        "aadhaar_full": None,
        "name": vals["name"], "dob": vals["dob"].replace("-", "/"),
        "gender": GENDER.get(vals["gender"].upper()[:1], vals["gender"]),
        "address_line": address, "district": vals["district"], "state": vals["state"],
        "pincode": vals["pincode"],
    }


def _decode_legacy_xml(text: str) -> dict:
    try:
        root = ET.fromstring(text.strip())
    except ET.ParseError as exc:
        raise QRDecodeError("Not valid Aadhaar XML") from exc
    a = root.attrib
    uid = re.sub(r"\D", "", a.get("uid", ""))
    address = ", ".join(x for x in (a.get("house"), a.get("street"), a.get("lm"), a.get("loc"),
                                    a.get("vtc"), a.get("subdist")) if x)
    return {
        "format": "legacy_xml", "signature": "unsigned",
        "aadhaar_last4": uid[-4:] if uid else None, "aadhaar_full": uid or None,
        "name": a.get("name", ""), "dob": (a.get("dob") or a.get("yob") or "").replace("-", "/"),
        "gender": GENDER.get((a.get("gender") or "").upper()[:1], a.get("gender", "")),
        "address_line": address, "district": a.get("dist", ""), "state": a.get("state", ""),
        "pincode": a.get("pc", ""),
    }


def decode(text: str) -> dict:
    t = (text or "").strip()
    if t.isdigit() and len(t) > 100:
        return _decode_secure(t)
    if t.startswith("<"):
        return _decode_legacy_xml(t)
    raise QRDecodeError("Unrecognized QR content — scan the large QR code on the Aadhaar card / e-Aadhaar")


def confidence_for(result: dict) -> float:
    return {"valid": 1.0, "not_checked": 0.9, "unsigned": 0.8, "invalid": 0.0}.get(result["signature"], 0.5)


def source_label(result: dict) -> str:
    return {"valid": "Aadhaar Secure QR (UIDAI signature verified)",
            "not_checked": "Aadhaar Secure QR (decoded; signature not checked — UIDAI certificate not configured)",
            "unsigned": "Aadhaar QR (old unsigned format)",
            "invalid": "Aadhaar QR (SIGNATURE INVALID)"}[result["signature"]]
