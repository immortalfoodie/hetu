"""Profile-based ventures (composer) and the working tools: rules decide, every decision is explained."""
from app import llm
from app.agents import tools
from app.rules import composer, engine


def _regs(**kw):
    p = composer.clean_profile({"category": "books", "channel": "shop", **kw})
    regs, rec = composer.registrations(p)
    assert rec.is_complete()
    return {r["id"]: r for r in regs}


def test_bookstore_is_not_routed_to_copyright():
    prof, rec = composer.extract_profile("I want to start a bookstore in Pune, Maharashtra")
    assert prof["category"] == "books" and prof["state"] == "Maharashtra" and prof["channel"] == "shop"
    venture, _ = engine.identify_venture("I want to start a bookstore")
    assert venture != "creator"
    assert engine.identify_venture("start a clothing store")[0] != "creator"   # "art" must not match inside "start"


def test_books_only_needs_no_gst_but_taxable_extras_change_it():
    r = _regs(turnover="gt40")
    assert r["gst"]["status"] == "not_needed" and r["gst"]["cf_en"]
    assert _regs(turnover="gt40", extras_taxable=True)["gst"]["status"] == "required"
    assert r["shop_est"]["status"] == "required"


def test_online_taxable_goods_need_gst_and_policies():
    p = composer.clean_profile({"category": "clothing", "channel": "online"})
    r = {x["id"]: x for x in composer.registrations(p)[0]}
    assert r["gst"]["status"] == "required" and "shop_est" not in r and r["policies"]["status"] == "required"


def test_headcount_and_state_rules():
    r = _regs(staff="20+", state="Maharashtra")
    assert {"epf", "esi", "prof_tax"} <= set(r)
    r = _regs(staff="0", state="Delhi")
    assert not {"epf", "esi", "prof_tax"} & set(r)


def test_clean_profile_rejects_unknown_values():
    p = composer.clean_profile({"category": "<script>", "channel": "x", "state": "Atlantis", "city": "Pune<b>1234", "label": "a" * 99})
    assert p["category"] == "general_retail" and p["channel"] == "shop" and p["state"] is None
    assert p["city"] == "Puneb" and not any(ch.isdigit() or ch in "<>" for ch in p["city"]) and len(p["label"]) <= 40


def test_composed_roadmap_tags_and_not_needed_group():
    v, _, _ = composer.compose(composer.clean_profile({"category": "books", "channel": "shop"}))
    tasks, rec = engine.build_roadmap("custom", 3, v)
    by = {t["id"]: t for t in tasks}
    assert by["r_gst"]["status"] == "notneeded" and by["r_gst"]["reg_why_en"]
    assert by["r_udyam"]["form_id"] == "udyam" and by["r_shop_est"]["generator"] == "kit"
    assert all(t["tag"] in ("auto", "approve", "offline") for t in tasks) and rec.is_complete()


def test_plan_maths_and_counterfactual():
    out, rec = tools.compute_plan({"one_time": [100000], "monthly": {"rent": 10000}, "avg_sale": 100, "sales_per_day": 10, "days": 25,
                                   "margin": 20, "own_funds": 0, "loan": 0, "rate": 0, "tenure": 0})
    assert out["revenue"] == 25000 and out["net"] == 5000 - 10000 and out["verdict"] == "not_viable"
    assert out["breakeven_per_day"] == 20.0 and rec.counterfactual_en and rec.is_complete()
    out, _ = tools.compute_plan({"one_time": [10000], "monthly": {"rent": 1000}, "avg_sale": 100, "sales_per_day": 10, "days": 25,
                                 "margin": 40, "own_funds": 20000, "loan": 0, "rate": 0, "tenure": 0})
    assert out["verdict"] == "viable" and out["funding_gap"] == 0 and out["setup"] == 11000


def test_demand_rules():
    assert tools.demand(5, 5, 5)[0]["verdict"] == "too_few"
    assert tools.demand(20, 10, 2)[0]["verdict"] == "strong"
    assert tools.demand(20, 6, 0)[0]["verdict"] == "promising"
    assert tools.demand(20, 2, 0)[0]["verdict"] == "weak"


def test_quotes_weighting():
    out, rec = tools.compare_quotes([{"name": "A", "price": 100, "credit_days": 30, "delivery_days": 2, "returns": True},
                                     {"name": "B", "price": 200, "credit_days": 0, "delivery_days": 9, "returns": False}])
    assert out["rows"][0]["name"] == "A" and out["rows"][0]["score"] == 100 and rec.is_complete()


def test_launch_kit_sends_no_pii_to_llm(monkeypatch):
    sent = []
    monkeypatch.setattr(llm, "provider", lambda: "gemini")
    monkeypatch.setattr(llm, "_gemini_call", lambda s, u, schema: sent.append(s + u) or None)
    out, rec = tools.launch_kit({"label": "Bookstore", "city": "Pune", "channel": "shop"}, "Bookstore", "Asha Books",
                                "call 9876543210, PAN ABCDE1234F", ["9876543210"])
    assert sent and "9876543210" not in sent[0] and "ABCDE1234F" not in sent[0]
    assert out["ai"] is False and len(out["copy"]["launch_ideas"]) == 5   # template fallback when the LLM returns nothing


# ------------------------------------------------------------------ starter pack
from app.agents import starter, policy_doc  # noqa: E402


def test_starter_kit_totals_are_plain_sums_and_links_present():
    prof = composer.clean_profile({"category": "books", "channel": "shop", "city": "Pune"})
    out, rec = starter.starter_kit("custom", prof, [])
    items = out["items"]
    assert sum(i["qty"] * i["low"] for i in items) == out["totals"]["low"]
    assert sum(i["qty"] * i["high"] for i in items if i["must"]) == out["totals"]["must_high"]
    assert all(i["source"] == "Hetu estimate" for i in items) and rec.is_complete()
    assert any("indiamart.com" in l["url"] for l in items[0]["links"]) and "Pune" in items[0]["links"][0]["url"]


def test_online_only_kit_has_no_shop_fitout():
    prof = composer.clean_profile({"category": "clothing", "channel": "online"})
    assert not [i for i in starter.kit_items("custom", prof) if i["section"] == "fitout"]


def test_menu_prices_follow_food_cost_rule():
    out, rec = starter.menu(["maharashtrian"], "", False, [])
    d = out["sections"][0]["dishes"][0]
    assert d["price"] % 5 == 0 and d["price"] >= d["cost"] / 0.35 and d["price"] - d["cost"] / 0.35 < 5
    assert "35%" in rec.rule_or_method and out["ai"] is False


def test_menu_has_cuisine_staples_and_respects_veg_only():
    out, _ = starter.menu(["maharashtrian", "cafe"], "", True, [])
    names = {d["name"] for s in out["sections"] for d in s["dishes"]}
    assert {"Misal Pav", "Vada Pav", "Kanda Poha", "Puran Poli", "Cutting Chai", "Cold Coffee"} <= names
    assert all(d["veg"] for s in out["sections"] for d in s["dishes"])            # veg only
    assert sum(len(s["dishes"]) for s in out["sections"]) > 40                      # a full multi-page menu


def test_cuisine_suggestion_uses_business_words_then_state():
    from app.agents.menu_data import suggest
    assert suggest({"label": "Chai cafe", "state": "Maharashtra"})[:2] == ["cafe", "maharashtrian"]
    assert suggest({"label": "Tiffin service", "state": "Tamil Nadu"}) == ["south_indian"]


def test_book_catalogue_fits_budget():
    out, _ = starter.book_catalogue(200000, 30)
    spent = sum(r["titles"] * r["copies_per_title"] * r["cost_per_copy"] for r in out["rows"])
    assert spent <= 200000 + len(out["rows"]) and out["titles"] > 100 and out["shelves_needed"] >= 1


def test_shop_terms_protect_consumer_rights_and_food_service_charge():
    doc = policy_doc.build_shop_terms("Chai Katta", "food_outlet", "Food outlet")
    text = " ".join(p for s in doc["sections"] for p in s["paras"])
    assert "cannot be removed" in text and "do not add a service charge" in text
    assert any("FSSAI" in c["requirement"] for c in doc["checklist"])


def test_lens_money_and_timeline():
    prof = composer.clean_profile({"category": "books", "channel": "shop", "state": "Maharashtra"})
    regs = composer.registrations(prof)[0]
    out, rec = starter.lens("custom", prof, regs, None, [])
    kit = starter.kit_totals(starter.kit_items("custom", prof))
    assert out["money"]["need_low"] == kit["low"] + out["money"]["reserve"] and out["time"]["total_weeks"] > 0
    assert out["risks"] and rec.is_complete()


# ------------------------------------------------------------------ fields Hetu works out for the forms
from app.forms import derive as derive_mod  # noqa: E402
from app.validators import validate as _validate  # noqa: E402


def _derived(form, prof, vault=None):
    p = composer.clean_profile(prof)
    regs = composer.registrations(p)[0]
    vals = vault or {}
    return {f: (v, c) for f, v, c, _r in derive_mod.derive(form, "custom", p, regs, None, None, {"location": "ready"}, vals.get)}


def test_bookstore_udyam_and_gst_fields_are_derived_and_valid():
    d = _derived("udyam", {"category": "books", "channel": "shop", "state": "Maharashtra"})
    assert d["nic_code"][0].startswith("47610") and d["major_activity"][0] == "Trading"
    assert d["has_gstin"][0] == "Exempted" and d["org_type"][0] == "Proprietary" and d["state"][0] == "Maharashtra"
    assert d["hsn_code"][0].startswith("4901") and d["premises_nature"][0] == "Rented"
    for f, (v, _c) in d.items():
        assert _validate(f, v)[0], (f, v)


def test_low_confidence_values_need_confirmation():
    d = _derived("udyam", {"category": "books", "channel": "shop"})
    assert d["itr_filed"][1] < 0.85 and d["premises_nature"][1] < 0.85   # shown as "please confirm"


def test_fssai_limits_follow_2026_eligibility_list():
    small = _derived("fssai", {"category": "food_outlet", "channel": "shop", "turnover": "gt40"})
    assert small["fssai_type"][0] == "Registration (Form A)"          # ≤ ₹1.5 crore
    big = _derived("fssai", {"category": "food_outlet", "channel": "shop"}, {"turnover": "20000000"})
    assert big["fssai_type"][0] == "State Licence (Form B)"
    online = _derived("fssai", {"category": "food_outlet", "channel": "online"})
    assert online["fssai_type"][0] == "Central Licence (Form B)"


def test_derive_never_overrides_user_values():
    d = _derived("udyam", {"category": "books", "channel": "shop", "state": "Maharashtra"}, {"state": "Gujarat", "activity": "My own words"})
    assert "state" not in d and "activity" not in d
