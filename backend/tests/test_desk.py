"""Filing Desk, filing router, generic form filler and compliance calendar."""
from datetime import date

from app.agents import generic_form
from app.rules import filings
from test_e2e import Client, wait_form

STARTUP = {"enterprise_name": "Narmada Robotics", "entity_type": "Private Limited Company", "registration_no": "U72900MP2025PTC012345",
           "start_date": "2025-04-01", "pan": "AAKCN1234F", "activity": "Agricultural robotics", "employees": "7",
           "address_line": "21 Tech Park, Vijay Nagar", "state": "Madhya Pradesh", "district": "Indore", "pincode": "452010",
           "name": "Asha Verma", "email": "asha@narmada.example", "mobile": "9988776655"}


def test_router_classifies_by_legal_rules():
    m, r = filings.route("I need to register my trademark")
    assert m[0]["id"] == "trademark" and m[0]["class"] == "handoff" and r.is_complete()
    m, _ = filings.route("file my gst return for october")
    assert m[0]["id"] == "gst_return" and m[0]["action"] == "guide"
    m, _ = filings.route("startup india dpiit recognition")
    assert m[0]["action"] == "fill_generic"
    m, r = filings.route("file GST on behalf of my friend")
    assert m == [] and "only helps you file for yourself" in r.explanation_en
    m, r = filings.route("forge a backdated invoice")
    assert m == []


def test_label_matching_is_conservative():
    assert generic_form.match_label("Name of the startup") == "enterprise_name"
    assert generic_form.match_label("PAN of the startup") == "pan"
    assert generic_form.match_label("Name of authorised representative") == "name"
    assert generic_form.match_label("Website (optional)") is None
    assert generic_form.match_label("Favourite colour") is None


def test_calendar_dates_and_explanation():
    rows, rec = filings.calendar(["gst_monthly", "itr", "fssai_renewal"], date(2026, 11, 25), date(2027, 3, 31))
    titles = {(r["date"], r["title"]) for r in rows}
    assert ("2026-12-11", "GSTR-1") in titles and ("2026-12-20", "GSTR-3B") in titles
    assert ("2027-07-31", "ITR") in titles and ("2027-03-01", "FSSAI renewal") in titles
    assert all(r["date"] >= "2026-11-25" for r in rows) and rec.is_complete()


def test_generic_form_flow_requires_user_declarations(server):
    c = Client(); c.call("POST", "/api/session")
    assert c.call("POST", "/api/generic/discover", {"filing_id": "dpiit"})[0] == 403        # desk not opened
    c.call("POST", "/api/desk/start")
    st, d = c.call("POST", "/api/generic/discover", {"filing_id": "dpiit"})
    assert st == 200 and len(d["declarations"]) == 1
    assert not any("trap" in r["selector"] for r in d["rows"])                               # hidden honeypot skipped
    assert all(r["field"] != "aadhaar" for r in d["rows"])
    # client cannot inject its own selectors: unknown selectors are ignored, unknown fields rejected
    st, _ = c.call("POST", "/api/generic/confirm", {"mapping": {"#startupName": "password"}})
    assert st == 400
    mapping = {r["selector"]: (r["field"] or "skip") for r in d["rows"]}
    mapping["#evil-injected"] = "name"
    st, conf = c.call("POST", "/api/generic/confirm", {"mapping": mapping})
    assert st == 200 and conf["purpose"] == "form_generic" and "website" not in " ".join(conf["required"])
    c.call("POST", "/api/consent", {"purpose": "form_generic"})
    for k, v in STARTUP.items():
        st, r = c.call("POST", "/api/vault/field", {"field": k, "value": v, "method": "manual", "source": "Typed by you"})
        assert st == 200 and r["ok"], (k, r)
    assert c.call("POST", "/api/forms/generic/fill")[0] == 200
    r = wait_form(c, "generic")
    assert r["status"] == "verified", r.get("error") or r.get("verification")
    assert r["declarations"] and r["ack"] is None
    st, e = c.call("POST", "/api/forms/generic/submit", {"otp": "123456", "confirmation": "SUBMIT"})
    assert st == 400 and "declarations" in str(e)                                             # never ticked implicitly
    st, done = c.call("POST", "/api/forms/generic/submit", {"otp": "123456", "confirmation": "SUBMIT", "accept_declarations": True})
    assert st == 200 and done["ack"].startswith("DIPP-SB-")
    assert "pan" in done["receipt"]["deleted_fields"]
    _, dec = c.call("GET", "/api/decisions")
    assert any(x["agent"] == "generic_form_mapper" for x in dec["decisions"])
    assert any("declarations accepted by user" in " ".join(x["inputs_used"]) for x in dec["decisions"])


def test_calendar_api(server):
    c = Client(); c.call("POST", "/api/session")
    st, r = c.call("POST", "/api/calendar", {"items": ["gst_qrmp", "tds", "bogus"], "fssai_expiry": None})
    assert st == 200 and r["events"] and all(e["rule"] in ("gst_qrmp", "tds") for e in r["events"])
