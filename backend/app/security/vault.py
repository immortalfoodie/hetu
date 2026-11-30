"""PII vault.

- Lives in memory only. Nothing in the vault is ever written to disk.
- Every value is encrypted with AES-256-GCM under a per-session key.
- Deleting the key ("crypto-shredding") makes every value unrecoverable at once.
- Values can only be added for fields covered by an active consent.
- The LLM only ever sees tokens like {{PAN}}; real values are resolved locally by the form executor.
- Every value carries provenance (source, method, confidence) for the explainable review report.
"""
import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import datetime, timezone

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .consent import ConsentLedger

# Fields whose display must be masked.
SENSITIVE = {"aadhaar", "pan", "mobile", "email", "account_number", "dob"}


class ConsentRequiredError(PermissionError):
    pass


class VaultShreddedError(RuntimeError):
    pass


@dataclass
class Provenance:
    source: str          # e.g. "Aadhaar Secure QR", "PAN card photo", "Typed by you"
    method: str          # e.g. "qr_signature_verified", "ocr_on_device", "manual"
    confidence: float    # 0..1
    validated: bool      # passed the field's validator
    validation_note: str
    user_confirmed: bool
    added_at: str


def mask(field_name: str, value: str) -> str:
    v = (value or "").strip()
    if not v:
        return ""
    if field_name == "aadhaar":
        digits = "".join(c for c in v if c.isdigit())
        return f"XXXX-XXXX-{digits[-4:]}" if len(digits) >= 4 else "XXXX-XXXX-XXXX"
    if field_name == "pan":
        return v[:3] + "X" * (len(v) - 4) + v[-1:] if len(v) >= 6 else "XXXXX"
    if field_name == "mobile":
        return "XXXXXX" + v[-4:]
    if field_name == "email":
        name, _, dom = v.partition("@")
        return (name[:1] + "***@" + dom) if dom else "***"
    if field_name == "account_number":
        return "XXXX" + v[-4:]
    if field_name == "dob":
        return "XX/XX/" + v[-4:]
    return v


class PIIVault:
    def __init__(self, consent: ConsentLedger):
        self._key: bytes | None = AESGCM.generate_key(bit_length=256)
        self._mac_key: bytes | None = os.urandom(32)
        self._data: dict[str, tuple[bytes, bytes]] = {}
        self._prov: dict[str, Provenance] = {}
        self._consent = consent

    # ---- lifecycle -------------------------------------------------------
    @property
    def shredded(self) -> bool:
        return self._key is None

    def _aes(self) -> AESGCM:
        if self._key is None:
            raise VaultShreddedError("Vault has been crypto-shredded")
        return AESGCM(self._key)

    def shred(self) -> list[str]:
        """Destroy the key and all ciphertext. Returns the field names that were deleted."""
        deleted = sorted(self._data.keys())
        self._data.clear()
        self._prov.clear()
        self._key = None
        self._mac_key = None
        return deleted

    def delete_fields(self, fields: list[str]) -> list[str]:
        gone = []
        for f in fields:
            if f in self._data:
                del self._data[f]
                self._prov.pop(f, None)
                gone.append(f)
        return gone

    # ---- read / write ----------------------------------------------------
    def put(self, field_name: str, value: str, prov: Provenance) -> str:
        if not self._consent.allows(field_name):
            raise ConsentRequiredError(f"No active consent covers field '{field_name}'")
        nonce = os.urandom(12)
        ct = self._aes().encrypt(nonce, value.encode("utf-8"), field_name.encode())
        self._data[field_name] = (nonce, ct)
        self._prov[field_name] = prov
        return self.token(field_name)

    def get(self, field_name: str) -> str | None:
        """Decrypt a value. Only the form executor and verifier should call this."""
        item = self._data.get(field_name)
        if item is None:
            return None
        nonce, ct = item
        return self._aes().decrypt(nonce, ct, field_name.encode()).decode("utf-8")

    def has(self, field_name: str) -> bool:
        return field_name in self._data

    def fields(self) -> list[str]:
        return sorted(self._data.keys())

    def provenance(self, field_name: str) -> Provenance | None:
        return self._prov.get(field_name)

    def confirm(self, field_name: str) -> None:
        if field_name in self._prov:
            self._prov[field_name].user_confirmed = True

    # ---- safe views ------------------------------------------------------
    @staticmethod
    def token(field_name: str) -> str:
        return "{{" + field_name.upper() + "}}"

    def masked(self, field_name: str) -> str:
        v = self.get(field_name)
        return mask(field_name, v) if field_name in SENSITIVE else (v or "")

    def fingerprint(self, value: str) -> str:
        """Keyed hash of a normalized value, used to compare report/vault/DOM without exposing values."""
        if self._mac_key is None:
            raise VaultShreddedError("Vault has been crypto-shredded")
        norm = " ".join((value or "").split()).casefold()
        return hmac.new(self._mac_key, norm.encode(), hashlib.sha256).hexdigest()[:24]

    def known_values(self) -> list[str]:
        """All plaintext values, used only to redact them from outgoing text."""
        return [v for f in self._data if (v := self.get(f))]

    def public_view(self) -> list[dict]:
        out = []
        for f in self.fields():
            p = self._prov[f]
            out.append({"field": f, "display": self.masked(f), "source": p.source, "method": p.method,
                        "confidence": p.confidence, "validated": p.validated,
                        "validation_note": p.validation_note, "user_confirmed": p.user_confirmed,
                        "added_at": p.added_at})
        return out


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()
