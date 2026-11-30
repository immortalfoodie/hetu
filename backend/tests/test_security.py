import json
from contextvars import ContextVar

import pytest

from app import llm
from app.security import guards
from app.security.consent import ConsentLedger
from app.security.pii import PIILeakError, find_pii, redact
from app.security.vault import ConsentRequiredError, Provenance, PIIVault, VaultShreddedError, mask
from app.validators import verhoeff_digit
from app.xai.decision import AuditLog

AADHAAR = "23456789012" + verhoeff_digit("23456789012")
PROV = Provenance("test", "manual", 1.0, True, "", True, "now")


# ---------------------------------------------------------------- PII detection
def test_pii_detection_and_redaction():
    text = f"my aadhaar is {AADHAAR}, pan ABCPK1234F, call 9876543210, mail a.b@x.in, ifsc SBIN0001234"
    assert set(find_pii(text)) >= {"AADHAAR", "PAN", "PHONE", "EMAIL", "IFSC"}
    out = redact(text)
    assert find_pii(out) == []
    assert "ABCPK1234F" not in out and AADHAAR not in out


def test_redact_known_values_like_names():
    assert "Ramesh" not in redact("Ramesh Kumar wants a dairy", ["Ramesh Kumar"])


# ---------------------------------------------------------------- vault
def test_vault_requires_consent():
    v = PIIVault(ConsentLedger())
    with pytest.raises(ConsentRequiredError):
        v.put("pan", "ABCPK1234F", PROV)


def test_vault_encrypts_masks_and_shreds():
    c = ConsentLedger(); c.grant("form_udyam")
    v = PIIVault(c)
    tok = v.put("aadhaar", AADHAAR, PROV)
    assert tok == "{{AADHAAR}}"
    nonce, ct = v._data["aadhaar"]
    assert AADHAAR.encode() not in ct                      # stored encrypted
    assert v.masked("aadhaar") == "XXXX-XXXX-" + AADHAAR[-4:]
    assert v.get("aadhaar") == AADHAAR
    deleted = v.shred()
    assert "aadhaar" in deleted and v.shredded
    with pytest.raises(VaultShreddedError):
        v.put("pan", "ABCPK1234F", PROV)


def test_consent_withdrawal_deletes_uncovered_fields():
    c = ConsentLedger(); c.grant("form_udyam"); c.grant("form_gst")
    v = PIIVault(c)
    v.put("aadhaar", AADHAAR, PROV); v.put("pan", "ABCPK1234F", PROV)
    gone = v.delete_fields(c.withdraw("form_udyam"))
    assert "aadhaar" in gone          # only Udyam needed Aadhaar
    assert v.has("pan")               # GST still needs PAN


def test_masking():
    assert mask("pan", "ABCPK1234F") == "ABCXXXXXXF"
    assert mask("mobile", "9876543210") == "XXXXXX3210"
    assert mask("account_number", "123456789012") == "XXXX9012"


# ---------------------------------------------------------------- guards
@pytest.mark.parametrize("attrs", [
    {"tag": "BUTTON", "type": "submit"},
    {"tag": "BUTTON", "type": None, "in_form": True, "text": "Continue"},
    {"tag": "A", "text": "Proceed to Pay"},
    {"tag": "DIV", "id": "otpVerify"},
    {"tag": "BUTTON", "type": "button", "text": "जमा करें"},
    {"tag": "BUTTON", "type": "button", "data_final": "1"},
])
def test_click_guard_blocks_irreversible(attrs):
    with pytest.raises(guards.GuardViolation):
        guards.check_click_target(attrs)


def test_click_guard_allows_harmless():
    guards.check_click_target({"tag": "BUTTON", "type": "button", "text": "Add another owner"})


def test_fill_guard_blocks_otp_and_password():
    for a in ({"type": "password"}, {"id": "otp"}, {"autocomplete": "one-time-code"}, {"name": "captcha_text"}):
        with pytest.raises(guards.GuardViolation):
            guards.check_fill_target(a)


def test_domain_allowlist():
    assert guards.is_url_allowed("http://127.0.0.1:8765/sandbox/udyam.html")
    assert not guards.is_url_allowed("http://127.0.0.1:8765/api/vault")        # app API is not reachable by the agent
    assert not guards.is_url_allowed("https://evil.example.com/sandbox/x")
    assert not guards.is_url_allowed("https://udyam-registration.org/")         # lookalike
    assert not guards.is_url_allowed("javascript:alert(1)")


def test_action_allowlist_and_budget():
    with pytest.raises(guards.GuardViolation):
        guards.check_action("submit")
    b = guards.StepBudget(limit=2)
    b.spend(); b.spend()
    with pytest.raises(guards.GuardViolation):
        b.spend()


# ---------------------------------------------------------------- LLM boundary
def _capture_gemini(monkeypatch):
    """Replace the network call; capture exactly what would be sent to Gemini."""
    sent = []
    monkeypatch.setattr(llm.config, "LLM_MODE", "auto"); monkeypatch.setattr(llm.config, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(llm, "_disabled_reason", None); monkeypatch.setattr(llm, "_key_state", {})
    monkeypatch.setenv("GEMINI_API_KEYS", "stub-key")
    # The user has given cloud-AI consent (main.py sets this per request); auto-reverted by monkeypatch.
    monkeypatch.setattr(llm, "AI_ALLOWED", ContextVar("ai_allowed_test", default=True))

    def post(url, headers, body, timeout=30.0):
        sent.append(json.dumps(body))
        raise RuntimeError("stub")
    monkeypatch.setattr(llm, "_http_post", post)
    return sent


def test_llm_payload_never_contains_pii(monkeypatch):
    sent = _capture_gemini(monkeypatch)
    llm.structured_call("sys", f"I am Ramesh Kumar, aadhaar {AADHAAR}, pan ABCPK1234F, want dairy",
                        {"type": "object"}, known_values=["Ramesh Kumar"])
    assert sent, "stub should have been called"
    for payload in sent:
        assert find_pii(payload) == []
        assert "Ramesh" not in payload and "stub-key" not in payload


def test_llm_sends_nothing_without_cloud_ai_consent(monkeypatch):
    sent = _capture_gemini(monkeypatch)
    monkeypatch.setattr(llm, "AI_ALLOWED", ContextVar("ai_denied_test", default=False))
    assert llm.structured_call("sys", "want dairy", {"type": "object"}) is None
    assert sent == []


def test_llm_hard_blocks_if_redaction_fails(monkeypatch):
    sent = _capture_gemini(monkeypatch)
    monkeypatch.setattr(llm, "redact", lambda text, known: text)   # simulate a redaction bug
    with pytest.raises(PIILeakError):
        llm.structured_call("sys", f"aadhaar {AADHAAR}", {"type": "object"})
    assert sent == []                                              # nothing left the server


# ---------------------------------------------------------------- audit log
def test_audit_log_rejects_pii_and_detects_tampering(tmp_path):
    log = AuditLog(tmp_path / "a.jsonl")
    log.append("s_ref", "decision", {"decision": "stage = 3"})
    log.append("s_ref", "decision", {"decision": "stage = 4"})
    with pytest.raises(PIILeakError):
        log.append("s_ref", "decision", {"oops": "ABCPK1234F"})
    assert log.verify_chain() == (True, 2)
    lines = (tmp_path / "a.jsonl").read_text(encoding="utf-8").splitlines()
    lines[0] = lines[0].replace("stage = 3", "stage = 0")
    (tmp_path / "a.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    assert log.verify_chain()[0] is False


def test_log_redaction_keeps_uvicorn_access_format(caplog):
    import logging
    from app.security.pii import RedactingFilter
    rec = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 1, '%s - "%s %s HTTP/%s" %d',
                            ("127.0.0.1:5000", "GET", "/x?pan=ABCPK1234F", "1.1", 200), None)
    RedactingFilter().filter(rec)
    msg = rec.getMessage()                                   # must not raise (it did before the fix)
    assert "ABCPK1234F" not in msg and "[PAN]" in msg and msg.endswith(" 200")


def test_audit_chain_survives_two_writers(tmp_path):
    a, b = AuditLog(tmp_path / "a.jsonl"), AuditLog(tmp_path / "a.jsonl")   # two processes, same file
    for i in range(3):
        a.append("s_one", "decision", {"n": f"a{i}"})
        b.append("s_two", "decision", {"n": f"b{i}"})
    assert a.verify_chain() == (True, 6)
