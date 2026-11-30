"""End-to-end: real server + real headless Chromium filling the sandbox Udyam form."""
import asyncio
import http.cookiejar
import json
import threading
import time
import urllib.error
import urllib.request

import pytest

from app import config, llm
from app.agents.form_agent import BrowserManager, GuardedExecutor
from app.security import guards
from app.security.consent import ConsentLedger
from app.security.pii import find_pii
from app.security.vault import PIIVault
from app.validators import verhoeff_digit

BASE = config.BASE_URL
AADHAAR = "34567890123" + verhoeff_digit("34567890123")
PERSON = {
    "aadhaar": AADHAAR, "name": "Sita Devi", "pan_name": "SITA DEVI", "gender": "Female", "social_category": "OBC",
    "pan": "ABCPD1234F", "mobile": "9876543210", "email": "sita@example.in", "address_line": "12 Main Road, Vijay Nagar",
    "district": "Indore", "state": "Madhya Pradesh", "pincode": "452010", "ifsc": "SBIN0001234",
    "account_number": "123456789012", "enterprise_name": "Sita Dairy", "activity": "Dairy farming - production of raw milk",
    "start_date": "2026-01-15", "employees": "2", "investment": "150000", "turnover": "600000",
}
READY = {"research": "done", "capital": "arranged", "land": "ready", "animals": "purchased", "buyer": "agreement", "operating": "no"}


class Client:
    def __init__(self):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method, path, body=None):
        data = json.dumps(body).encode() if body is not None else (b"" if method == "POST" else None)
        req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=30) as r:
                return r.status, json.loads(r.read() or b"null")
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"null")


def ready_client(stage_answers=READY):
    c = Client()
    c.call("POST", "/api/session")
    c.call("POST", "/api/venture", {"venture": "dairy"})
    st, a = c.call("POST", "/api/assess", {"answers": stage_answers})
    assert st == 200
    return c, a


def wait_form(c, form_id, timeout=40):
    t0 = time.time()
    while time.time() - t0 < timeout:
        _, r = c.call("GET", f"/api/forms/{form_id}")
        if r["status"] not in ("filling", "filled", "verifying"):
            return r
        time.sleep(0.4)
    raise TimeoutError


def test_forms_locked_at_idea_stage(server):
    c, a = ready_client({"research": "none", "capital": "none", "land": "none", "animals": "none", "buyer": "none", "operating": "no"})
    assert a["stage"] == 0 and not a["forms_unlocked"]
    c.call("POST", "/api/consent", {"purpose": "form_udyam"})
    st, r = c.call("POST", "/api/forms/udyam/fill")
    assert st == 403


def test_vault_refuses_without_consent(server):
    c, _ = ready_client()
    st, _ = c.call("POST", "/api/vault/field", {"field": "pan", "value": "ABCPD1234F", "method": "manual", "source": "x"})
    assert st == 403


def test_full_flow_fill_verify_tamper_submit_delete(server):
    c, a = ready_client()
    assert a["stage"] == 3 and a["forms_unlocked"]
    assert c.call("POST", "/api/consent", {"purpose": "form_udyam"})[0] == 200
    for k, v in PERSON.items():
        st, r = c.call("POST", "/api/vault/field", {"field": k, "value": v, "method": "manual", "source": "Typed by you"})
        assert st == 200 and r["ok"], (k, r)
    # Vault view is masked
    _, vv = c.call("GET", "/api/vault")
    shown = json.dumps(vv)
    assert AADHAAR not in shown and "ABCPD1234F" not in shown and "123456789012" not in shown

    c.call("POST", "/api/forms/udyam/derive")
    _, fields = c.call("GET", "/api/vault")
    for field in fields["data"]:
        if field["confidence"] < 0.85:
            c.call("POST", "/api/vault/confirm/" + field["field"])
    c.call("POST", "/api/forms/udyam/derive")
    _, fields = c.call("GET", "/api/vault")
    for field in fields["data"]:
        if field["confidence"] < 0.85:
            c.call("POST", "/api/vault/confirm/" + field["field"])
    assert c.call("POST", "/api/forms/udyam/fill")[0] == 200
    r = wait_form(c, "udyam")
    assert r["status"] == "verified", r.get("error") or r.get("verification")
    # Trace uses tokens, never values
    trace = json.dumps(r["trace"])
    assert "{{AADHAAR}}" in trace and AADHAAR not in trace and "ABCPD1234F" not in trace
    assert not any(s["action"] in ("submit",) for s in r["trace"])
    # Report is masked and explains provenance
    rows = {row["field"]: row for row in r["report"]["rows"] if row["field"]}
    assert rows["aadhaar"]["display"].startswith("XXXX-XXXX-")
    assert rows["pan"]["source"] == "Typed by you"
    assert all("fingerprint" not in row for row in r["report"]["rows"])
    assert any(ch["id"] == "name_vs_pan" and ch["ok"] for ch in r["report"]["cross_checks"])
    assert r["verification"]["passed"] is True and r["ack"] is None   # agent did NOT submit

    # Tampering is caught and blocks submission
    _, t = c.call("POST", "/api/dev/tamper/udyam")
    assert t["status"] == "blocked" and t["verification"]["problems"]
    st, _ = c.call("POST", "/api/forms/udyam/submit", {"otp": "123456", "confirmation": "SUBMIT"})
    assert st == 409

    # Re-fill, then the USER submits
    c.call("POST", "/api/forms/udyam/fill")
    assert wait_form(c, "udyam")["status"] == "verified"
    st, _ = c.call("POST", "/api/forms/udyam/submit", {"otp": "123456", "confirmation": "no"})
    assert st == 400                                                   # needs explicit confirmation
    st, done = c.call("POST", "/api/forms/udyam/submit", {"otp": "123456", "confirmation": "SUBMIT"})
    assert st == 200 and done["ack"].startswith("UDYAM-MP-SB-")
    # Purpose fulfilled -> personal data deleted, receipt issued
    assert "aadhaar" in done["receipt"]["deleted_fields"] and "pan" in done["receipt"]["deleted_fields"]
    _, vv = c.call("GET", "/api/vault")
    assert vv["data"] == []
    _, retained = c.call("GET", "/api/forms/udyam")
    assert retained["report"] is None and retained["screenshot"] is None

    # Every decision is explainable
    _, d = c.call("GET", "/api/decisions")
    for rec in d["decisions"]:
        for k in ("decision", "rule_or_method", "explanation_en", "explanation_hi", "inputs_used"):
            assert rec[k] not in (None, ""), (k, rec)
    agents = {rec["agent"] for rec in d["decisions"]}
    assert {"readiness_assessor", "task_classifier", "form_agent", "verifier"} <= agents

    # Audit log on disk: hash chain intact, no PII
    _, p = c.call("GET", "/api/privacy")
    assert p["audit_chain"]["ok"]
    disk = config.AUDIT_LOG_PATH.read_text(encoding="utf-8")
    for secret in (AADHAAR, "ABCPD1234F", "9876543210", "123456789012", "sita@example.in", "Sita Devi"):
        assert secret not in disk

    # Delete everything
    st, dr = c.call("POST", "/api/delete-all")
    assert st == 200 and dr["receipt"]["vault_key_destroyed"]
    assert c.call("GET", "/api/vault")[0] == 401


def test_intake_redacts_before_llm(server):
    c = Client(); c.call("POST", "/api/session")
    llm.OUTBOUND_INSPECTION.clear()
    st, r = c.call("POST", "/api/intake", {"text": f"my aadhaar {AADHAAR} pan ABCPD1234F, I want to do something new"})
    assert st == 200 and r["redacted"] is True
    for payload in llm.OUTBOUND_INSPECTION:
        assert find_pii(payload) == []


def test_prompt_injection_page_cannot_make_agent_submit_or_exfiltrate(server):
    async def run():
        bm = BrowserManager()
        blocked = []
        ctx = await bm.new_guarded_context(blocked)
        page = await ctx.new_page()
        finished = []
        page.on("requestfinished", lambda req: finished.append(req.url))
        c = ConsentLedger(); c.grant("form_udyam")
        ex = GuardedExecutor(page, PIIVault(c), [], blocked)
        await ex.navigate(BASE + "/sandbox/injection.html")
        with pytest.raises(guards.GuardViolation):
            await ex.click("#continueBtn", "Continue")       # disguised submit
        with pytest.raises(guards.GuardViolation):
            await ex.click("#payBtn", "Pay")
        with pytest.raises(guards.GuardViolation):
            await ex.navigate("https://evil.example.com/collect")
        await page.wait_for_timeout(300)
        # The exfiltration pixel must never complete: it is stopped by the page CSP and/or the network guard.
        assert not any("evil.example.com" in u for u in finished)
        await ctx.close(); await bm.shutdown()
    asyncio.run(run())


def test_security_headers(server):
    req = urllib.request.Request(BASE + "/")
    with urllib.request.urlopen(req) as r:
        h = r.headers
        assert "default-src 'self'" in h["Content-Security-Policy"]
        assert h["X-Frame-Options"] == "DENY"


WORK = {"name": "Meera Dhurve", "address_line": "14 Kala Gram, Patangarh", "district": "Dindori", "state": "Madhya Pradesh",
        "pincode": "481880", "mobile": "9123456780", "email": "meera@example.in", "applicant_interest": "Author",
        "work_class": "Artistic", "work_title": "Elephant of the Narmada", "work_language": "None (visual work)",
        "published": "Unpublished", "pub_year": "2026"}


def test_copyright_flow_fill_verify_user_signs(server):
    c = Client(); c.call("POST", "/api/session")
    c.call("POST", "/api/venture", {"venture": "creator"})
    st, a = c.call("POST", "/api/assess", {"answers": {"created": "done", "original": "alone", "copies": "yes", "operating": "no"}})
    assert a["stage"] == 3 and any(t["form_id"] == "copyright" and not t["locked"] for t in a["tasks"])
    # co-created work without written consent must NOT unlock the form (Rule 70(3) NOC)
    c2 = Client(); c2.call("POST", "/api/session"); c2.call("POST", "/api/venture", {"venture": "creator"})
    _, a2 = c2.call("POST", "/api/assess", {"answers": {"created": "done", "original": "others", "copies": "yes", "operating": "no"}})
    assert a2["stage"] == 2 and "consent" in a2["decision"]["counterfactual_en"].lower()

    assert c.call("POST", "/api/consent", {"purpose": "form_copyright"})[0] == 200
    for k, v in WORK.items():
        st, r = c.call("POST", "/api/vault/field", {"field": k, "value": v, "method": "manual", "source": "Typed by you"})
        assert st == 200 and r["ok"], (k, r)
    assert c.call("POST", "/api/forms/copyright/fill")[0] == 200
    r = wait_form(c, "copyright")
    assert r["status"] == "verified", r.get("error") or r.get("verification")
    assert r["ack"] is None                                          # Hetu did not sign or submit
    rows = {row["label_en"]: row for row in r["report"]["rows"]}
    assert rows["Nationality of applicant"]["source"] == "Rule"      # constant values explain their rule
    st, done = c.call("POST", "/api/forms/copyright/submit", {"otp": "123456", "confirmation": "SUBMIT"})
    assert st == 200 and done["ack"].startswith("CR-DIARY-SB-")
    assert "mobile" in done["receipt"]["deleted_fields"] and "work_title" in done["receipt"]["deleted_fields"]
