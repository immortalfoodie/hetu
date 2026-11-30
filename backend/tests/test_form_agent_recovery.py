"""Tests for the Form Agent's Observe -> Reason -> Act -> Verify self-healing loop."""
import asyncio
import json

from app import config
from app.agents import form_agent, report as report_mod, verifier
from app.security.consent import ConsentLedger
from app.security.pii import find_pii
from app.security.vault import PIIVault, Provenance
from app.sessions import FormRun, Session


def test_observe_reason_act_verify_self_healing_wizard_form(server, monkeypatch):
    """Real Playwright run against /sandbox/wizard_test.html:
      - #stateSel has 'MP' instead of 'Madhya Pradesh' -> option recovery
      - #pan is hidden inside #step2 AND renamed to #pan_renamed -> blocks trap button, clicks safe Next, heals selector
      - Verifier 4-way check PASSES against effective_spec, and BLOCKS if tampered afterwards
      - Zero raw PII in agent trace
    """
    local_bm = form_agent.BrowserManager()
    monkeypatch.setattr(form_agent, "BROWSERS", local_bm)

    async def run_flow():
        sess = Session(sid="wiz-test")
        sess.consent = ConsentLedger()
        sess.consent.grant("form_udyam")
        sess.vault = PIIVault(sess.consent)
        prov = Provenance("Typed by you", "manual", 1.0, True, "ok", True, "now")
        sess.vault.put("name", "Sita Devi", prov)
        sess.vault.put("state", "Madhya Pradesh", prov)
        sess.vault.put("pan", "ABCPD1234F", prov)

        stale_spec = {
            "title_en": "Wizard Recovery Test",
            "title_hi": "विज़ार्ड परीक्षण",
            "purpose": "form_udyam",
            "url": config.BASE_URL + "/sandbox/wizard_test.html",
            "fields": [
                {"field": "name", "selector": "#legalName", "kind": "text", "label_en": "Name of applicant", "label_hi": "नाम", "required": True},
                {"field": "state", "selector": "#stateSel", "kind": "select", "label_en": "State", "label_hi": "राज्य", "required": True},
                {"field": "pan", "selector": "#pan", "kind": "text", "label_en": "PAN", "label_hi": "पैन", "required": True},
            ],
            "otp_selector": "#otp",
            "submit_selector": "#submitBtn",
            "ack_selector": "#ackNumber",
        }
        sess.forms["wizard"] = FormRun("wizard")
        try:
            rec = await form_agent.fill_form(sess, "wizard", slow_ms=0, spec=stale_spec)
            run = sess.forms["wizard"]
            assert run.status == "filled", run.error
            assert rec.detail["recoveries"], rec.detail
            kinds = {r["kind"] for r in rec.detail["recoveries"]}
            assert "option_matched" in kinds and "selector_healed" in kinds

            # Trace must show blocked trap button, safe step click, recovery, and ZERO raw PII
            actions = [(t["action"], t["outcome"]) for t in run.trace]
            assert ("click", "BLOCKED") in actions
            assert ("click", "ok") in actions
            assert any(t["outcome"] == "RECOVERED" for t in run.trace)
            trace_json = json.dumps(run.trace)
            assert "ABCPD1234F" not in trace_json and "Sita Devi" not in trace_json
            assert find_pii(trace_json) == []

            # Build report & verify with effective_spec -> PASS
            used_spec = run.effective_spec
            run.report = report_mod.build_report(sess, "wizard", used_spec)
            ver, vrec = await verifier.verify(sess, "wizard", "after_fill", used_spec)
            assert ver["passed"] is True, ver["problems"]
            assert vrec.is_complete()

            # Tamper healed #stateSel from MP -> MH -> Verifier MUST block
            await run.page.select_option("#stateSel", label="MH")
            ver2, _ = await verifier.verify(sess, "wizard", "pre_submit", used_spec)
            assert ver2["passed"] is False
            assert any(p["field"] == "state" for p in ver2["problems"])
        finally:
            if sess.forms["wizard"].context is not None:
                await sess.forms["wizard"].context.close()
            await local_bm.shutdown()

    asyncio.run(run_flow())
