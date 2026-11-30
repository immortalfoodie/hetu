"""Tests for Grounded Regulatory RAG (English/Hindi/Marathi) and Guarded Tool-Calling Copilot."""
import json
from contextvars import ContextVar

from app import config, llm
from app.agents import advisor, copilot
from app.rules import composer, regulatory_corpus
from app.security.consent import PURPOSES
from app.security.pii import find_pii
from app.security.vault import Provenance
from app.sessions import Session
from test_e2e import AADHAAR, Client


# ---------------------------------------------------------------- Hybrid RAG (BM25 + char-ngram cosine)
def test_hybrid_rag_retrieves_clauses_across_en_hi_mr():
    en_hits = regulatory_corpus.retrieve("books bookstore stationery notebooks GST exempt")
    assert en_hits and en_hits[0]["id"] == "cgst_s23_exempt"
    assert en_hits[0]["source"]["url"].startswith("https://")

    hi_hits = regulatory_corpus.retrieve("डेयरी के लिए बिना गारंटी मुद्रा लोन और केसीसी")
    hi_ids = {h["id"] for h in hi_hits[:3]}
    assert "mudra_loan" in hi_ids and "kcc_dairy" in hi_ids

    mr_hits = regulatory_corpus.retrieve("20 कामगार असतील तर EPF आणि व्यवसाय कर लागू होतो का")
    mr_ids = {h["id"] for h in mr_hits[:4]}
    assert "epf_20_staff" in mr_ids


def test_advisor_offline_uses_regulatory_rag_for_marathi_and_hindi():
    mr_res = advisor.answer_question("dairy", "डेअरीसाठी मुद्रा कर्ज आणि FSSAI नियम काय आहेत?", "mr", [])
    assert mr_res["grounded"] is True and mr_res["clauses"]
    assert mr_res["decision"].is_complete()
    assert any(ord(ch) >= 0x0900 for ch in mr_res["answer"])  # Devanagari localized response

    hi_res = advisor.answer_question("dairy", "डेयरी में FSSAI पंजीकरण कब ज़रूरी है?", "hi", [])
    assert hi_res["grounded"] is True and hi_res["clauses"]
    assert any(ord(ch) >= 0x0900 for ch in hi_res["answer"])


# ---------------------------------------------------------------- Guarded Copilot (Deterministic + LLM Tool Calling)
def _custom_bookstore_session() -> Session:
    s = Session(sid="test-sid")
    prof = composer.clean_profile({"category": "books", "channel": "shop", "state": "Maharashtra", "staff": "0", "turnover": "lt20"})
    v, _, _ = composer.compose(prof)
    s.venture, s.profile, s.custom, s.stage = "custom", prof, v, 1
    return s


def test_copilot_offline_multi_tool_what_if_plan_and_gst():
    s = _custom_bookstore_session()
    q = "If my rent is ₹12k instead of ₹15k and I also sell notebooks in my bookstore, do I suddenly need GST and what's my new break-even?"
    res = copilot.ask_copilot(s, q, "en", [])
    assert res["grounded"] is True
    assert "simulate_plan" in res["tools_used"] and "check_registrations" in res["tools_used"]
    by_tool = {x["tool"]: x for x in res["tool_summaries"]}
    # Rent dropped from ₹15k to ₹12k -> fixed costs should reflect ₹12,000 rent
    assert "baseline was" in by_tool["simulate_plan"]["summary_en"]
    # Adding notebooks (extras_taxable=True) flips books from exempt/not_needed -> optional/required under threshold
    assert "taxable_extras=True" in by_tool["check_registrations"]["summary_en"]
    assert "optional" in by_tool["check_registrations"]["summary_en"]
    assert res["decision"].is_complete() and res["decision"].agent == "copilot_orchestrator"


def test_copilot_llm_tool_calling_and_redaction(monkeypatch):
    s = _custom_bookstore_session()
    s.consent.grant("form_udyam")
    s.vault.put("aadhaar", AADHAAR, Provenance("test", "manual", 1.0, True, "ok", True, "now"))
    s.vault.put("pan", "ABCPD1234F", Provenance("test", "manual", 1.0, True, "ok", True, "now"))
    s.vault.put("name", "Ramesh Kulkarni", Provenance("test", "manual", 1.0, True, "ok", True, "now"))

    sent_payloads = []
    monkeypatch.setattr(llm.config, "LLM_MODE", "auto")
    monkeypatch.setattr(llm.config, "LLM_PROVIDER", "auto")
    monkeypatch.setattr(llm, "_disabled_reason", None)
    monkeypatch.setattr(llm, "_key_state", {})
    monkeypatch.setenv("GEMINI_API_KEYS", "stub-key")
    monkeypatch.setattr(llm, "AI_ALLOWED", ContextVar("ai_copilot_test", default=True))

    call_n = {"n": 0}

    def fake_post(url, headers, body, timeout=30.0):
        sent_payloads.append(json.dumps(body))
        call_n["n"] += 1
        if call_n["n"] == 1:
            reply = {"calls": [
                {"tool": "simulate_plan", "args": {"rent": 12000}},
                {"tool": "check_registrations", "args": {"extras_taxable": True}},
            ]}
        else:
            reply = {"answer": "At ₹12,000 rent your break-even improves, and selling notebooks makes supplies taxable (voluntary GST under ₹40 lakh)."}
        return {"candidates": [{"content": {"parts": [{"text": json.dumps(reply)}]}}]}

    monkeypatch.setattr(llm, "_http_post", fake_post)
    q = f"I am Ramesh Kulkarni, PAN ABCPD1234F, Aadhaar {AADHAAR}. What if rent is ₹12k and I sell notebooks?"
    res = copilot.ask_copilot(s, q, "en", s.vault.known_values())
    assert len(sent_payloads) == 2
    for payload in sent_payloads:
        assert find_pii(payload) == []
        assert "Ramesh" not in payload and "ABCPD1234F" not in payload and AADHAAR not in payload
    assert res["tools_used"] == ["simulate_plan", "check_registrations"]
    assert "₹12,000" in res["answer"]
    assert res["decision"].detail["planner"] == "llm_tool_planner"


def test_copilot_http_endpoint_redacts_history_and_clears_on_delete(server):
    c = Client()
    c.call("POST", "/api/session")
    c.call("POST", "/api/profile", {"category": "books", "channel": "shop", "state": "Maharashtra", "staff": "0", "turnover": "lt20"})
    st, r = c.call("POST", "/api/copilot", {"question": "My PAN is ABCPD1234F, what if rent is 12000 and I sell notebooks?"})
    assert st == 200
    assert "simulate_plan" in r["tools_used"] and "check_registrations" in r["tools_used"]
    assert "ABCPD1234F" not in json.dumps(r)
    _, decs = c.call("GET", "/api/decisions")
    assert any(d["agent"] == "copilot_orchestrator" for d in decs["decisions"])
    assert c.call("POST", "/api/delete-all")[0] == 200
    assert c.call("POST", "/api/copilot", {"question": "hello"})[0] == 401
