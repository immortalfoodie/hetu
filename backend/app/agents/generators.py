"""Fully-digital ('auto') tasks that Hetu completes for the user. Deterministic templates — explainable."""
import re
import urllib.request

from .. import config
from . import policy_doc, tools
from ..xai.decision import DecisionRecord

# (english, hindi, sample ₹) — sample amounts are illustrative for a small starter setup, NOT price quotes.
# "Emergency reserve" samples are 0 because the total already adds a 10% buffer.
BUDGET_HEADS = {
    "dairy": [("Animals (purchase + transport)", "पशु (खरीद + ढुलाई)", 140000), ("Shed construction", "शेड निर्माण", 50000),
              ("Chaff cutter, cans, milking equipment", "चारा कटर, कैन, दुहने का सामान", 25000),
              ("Fodder & feed for first 3 months", "पहले 3 महीने का चारा व दाना", 36000),
              ("Vet care, vaccination, insurance", "इलाज, टीकाकरण, बीमा", 8000), ("Labour (if any)", "मज़दूरी (यदि हो)", 0),
              ("Emergency reserve (10%)", "आपात निधि (10%)", 0)],
    "ecommerce": [("First stock / samples", "पहला माल / सैंपल", 25000), ("Packaging material", "पैकिंग सामग्री", 3000),
                  ("Product photos", "उत्पाद फ़ोटो", 2000), ("Website / store subscription", "वेबसाइट / स्टोर सदस्यता", 3000),
                  ("Shipping (first 100 orders)", "शिपिंग (पहले 100 ऑर्डर)", 6000), ("Ads & promotion", "विज्ञापन व प्रचार", 5000),
                  ("Platform commissions & returns buffer", "प्लेटफ़ॉर्म कमीशन व वापसी बफ़र", 4000)],
    "food": [("Kitchen equipment", "रसोई उपकरण", 30000), ("Raw material for first month", "पहले महीने का कच्चा माल", 15000),
             ("Packaging", "पैकिंग", 4000), ("Gas / electricity", "गैस / बिजली", 3000),
             ("FSSAI fee & hygiene setup", "FSSAI शुल्क व स्वच्छता", 2100),
             ("Delivery", "डिलीवरी", 3000), ("Emergency reserve (10%)", "आपात निधि (10%)", 0)],
    "kirana": [("Racks, counter & weighing scale", "रैक, काउंटर और तराजू", 45000), ("Opening grocery & FMCG stock", "शुरुआती राशन व FMCG माल", 150000),
               ("Fridge / deep freezer", "फ़्रिज / डीप फ़्रीज़र", 22000), ("UPI QR, billing & licences", "UPI QR, बिलिंग व लाइसेंस", 10000),
               ("Signboard & opening setup", "साइनबोर्ड व उद्घाटन तैयारी", 8000)],
    "tailoring": [("Sewing & interlock machines", "सिलाई व इंटरलॉक मशीन", 32000), ("Cutting table, steam iron & tools", "कटिंग टेबल, स्टीम प्रेस व औज़ार", 12000),
                  ("Fabric, lining, threads & accessories", "कपड़ा, अस्तर, धागे व सामग्री", 15000), ("Mirror, seating & setup", "आईना, बैठने की जगह व तैयारी", 10000)],
    "salon": [("Salon chairs, mirrors & shampoo unit", "सैलून कुर्सी, आईना व शैंपू यूनिट", 55000), ("Dryer, trimmer, steriliser & tools", "ड्रायर, ट्रिमर, स्टेरिलाइज़र व औज़ार", 18000),
              ("Opening beauty & hair products", "शुरुआती ब्यूटी व हेयर उत्पाद", 25000), ("Interiors, towels & signboard", "साज-सज्जा, तौलिए व साइनबोर्ड", 25000)],
    "repair": [("Soldering station, separator & tools", "सोल्डरिंग स्टेशन, सेपरेटर व औज़ार", 28000), ("Fast-moving spare parts & accessories", "ज़रूरी स्पेयर पार्ट्स व एक्सेसरीज़", 35000),
               ("Repair counter, lighting & chair", "रिपेयर काउंटर, रोशनी व कुर्सी", 18000), ("Job cards, signboard & licences", "जॉब कार्ड, साइनबोर्ड व लाइसेंस", 6000)],
    "coaching": [("Whiteboard, benches & chairs", "व्हाइटबोर्ड, बेंच और कुर्सियाँ", 25000), ("Printed notes, books & test sheets", "प्रिंटेड नोट्स, किताबें व टेस्ट पेपर", 8000),
                 ("Lighting, fan & drinking water setup", "रोशनी, पंखा व पीने के पानी की व्यवस्था", 8000), ("Pamphlets & signboard", "पैम्फ़लेट और साइनबोर्ड", 5000)],
}
BUDGET_SAMPLE_BASIS = {
    "dairy": "2 milch animals, small shed, home-scale milking",
    "ecommerce": "home-based seller, ~100 orders in the first months",
    "food": "home / small cloud kitchen, FSSAI basic registration",
    "kirana": "neighbourhood kirana store (~200–300 sq ft)",
    "tailoring": "home or small shop boutique with 2 machines",
    "salon": "2-chair neighbourhood beauty parlour / salon",
    "repair": "small market mobile & electronics repair counter",
    "coaching": "1-room tuition centre with 2–3 batches",
}


def budget(venture: str, ctx: dict | None = None, **_):
    """Business plan calculator: returns labelled sample inputs; the maths runs in /api/tools/plan (plan_v1)."""
    prof = (ctx or {}).get("profile")
    curated = [{"en": e, "hi": h, "sample": amt} for e, h, amt in BUDGET_HEADS.get(venture, [])]
    tpl = tools.plan_template(venture, curated, prof)
    from . import starter
    kit = starter.kit_items(venture, prof)
    if kit:   # one-time costs come straight from the starter kit (middle of each section's range)
        tot = starter.kit_totals(kit)
        tpl["heads"] = [{"en": sec["en"] + " (from starter kit)", "hi": sec["hi"] + " (स्टार्टर किट से)", "sample": sec["mid"]} for sec in tot["sections"]]
    rec = DecisionRecord(agent="generator", decision="business plan template prepared with sample numbers",
                         inputs_used=[f"venture: {venture}"] + ([f"category: {prof['category']}", f"channel: {prof['channel']}"] if prof else []),
                         rule_or_method=f"plan_template_v1 (curated cost heads + illustrative samples; basis: {tpl['basis']})",
                         explanation_en="Hetu filled sample numbers for a small starter business. Replace them with your real prices — "
                                        "Hetu then calculates profit, break-even, a 12-month cash flow and how much money you need.",
                         explanation_hi="हेतु ने छोटे शुरुआती व्यवसाय के लिए नमूना संख्याएँ भरी हैं। इन्हें अपने असली दामों से बदलें — "
                                        "फिर हेतु मुनाफ़ा, ब्रेक-ईवन, 12 महीने का नकदी प्रवाह और ज़रूरी पैसा निकालेगा।",
                         confidence=0.4)
    return {"kind": "plan", **tpl}, rec


def domain(venture: str, name: str = "", **_):
    base = re.sub(r"[^a-z0-9-]", "", (name or "").lower().replace(" ", ""))[:40]
    if not base:
        return {"kind": "domain", "error": "Enter a store name first."}, None
    results = []
    for tld in ("in", "com"):
        d = f"{base}.{tld}"
        status = "unknown"
        if config.ONLINE_LOOKUPS:
            try:
                req = urllib.request.Request(f"https://rdap.org/domain/{d}", headers={"User-Agent": config.USER_AGENT})
                urllib.request.urlopen(req, timeout=6)
                status = "taken"
            except Exception as exc:
                status = "probably_available" if "404" in str(exc) else "unknown"
        results.append({"domain": d, "status": status})
    rec = DecisionRecord(agent="generator", decision="domain availability checked", inputs_used=["store name"],
                         rule_or_method="RDAP lookup (registry public records): found -> taken, 404 -> probably available",
                         explanation_en="'Probably available' means no registry record was found; confirm when buying.",
                         explanation_hi="'शायद उपलब्ध' मतलब कोई रिकॉर्ड नहीं मिला; ख़रीदते समय पुष्टि करें।",
                         confidence=0.8, sources=[{"title": "RDAP (public domain registration data)", "url": "https://rdap.org"}])
    return {"kind": "domain", "results": results}, rec


def policies(venture: str, name: str = "", **_):
    store = (name or "[Your store name]").strip()[:60]
    doc = policy_doc.build(store)
    rec = DecisionRecord(agent="generator", decision="detailed store policy drafted", inputs_used=["store name"],
                         rule_or_method="policy_template_v2: each section mapped to the Indian law it satisfies "
                                        "(Consumer Protection Act 2019, E-Commerce Rules 2020, DPDP Act 2023, Legal Metrology, CGST)",
                         explanation_en="Draft only, not legal advice. Hetu left [placeholders] for details only you know "
                                        "(legal name, address, grievance officer). Fill them and get it reviewed before publishing.",
                         explanation_hi="यह केवल ड्राफ़्ट है, कानूनी सलाह नहीं। जो जानकारी सिर्फ़ आप जानते हैं (कानूनी नाम, पता, शिकायत अधिकारी) "
                                        "उसके लिए [खाली जगह] छोड़ी है। भरें और प्रकाशित करने से पहले जाँच करवाएँ।",
                         confidence=0.7, sources=policy_doc.SOURCES)
    return {"kind": "policies", "store": store, "doc": doc}, rec


def niche(venture: str, ctx: dict | None = None, **_):
    prof = (ctx or {}).get("profile")
    qs = ["Where do you buy this today, and why there?", "What annoys you about it?", "How much do you spend on it in a month?",
          "If a new place offered it nearby, what would make you switch?", "Would you pay a small advance or pre-order today?"]
    rec = DecisionRecord(agent="generator", decision="demand-test script prepared", inputs_used=[f"venture: {venture}"],
                         rule_or_method="demand_script_v1; scoring by demand_rules_v1 after you enter results",
                         explanation_en="Ask at least 20 possible customers these questions, then enter how many were interested and how many paid or pre-ordered.",
                         explanation_hi="कम से कम 20 संभावित ग्राहकों से ये सवाल पूछें, फिर लिखें कितने इच्छुक थे और कितनों ने भुगतान या प्री-ऑर्डर किया।")
    return {"kind": "demand", "questions": qs, "label": (prof or {}).get("label")}, rec


CURATED_PROFILE = {"ecommerce": {"channel": "online", "sector": "retail", "category": "general_retail"},
                   "food": {"channel": "both", "sector": "food", "category": "food_outlet"},
                   "dairy": {"channel": "shop", "sector": "agri", "category": "dairy"},
                   "kirana": {"channel": "shop", "sector": "retail", "category": "grocery"},
                   "tailoring": {"channel": "shop", "sector": "manufacturing", "category": "tailoring"},
                   "salon": {"channel": "shop", "sector": "service", "category": "salon"},
                   "repair": {"channel": "shop", "sector": "service", "category": "repair"},
                   "coaching": {"channel": "shop", "sector": "service", "category": "coaching"}}


def _profile(venture, ctx):
    return (ctx or {}).get("profile") or CURATED_PROFILE.get(venture)


def platform(venture: str, ctx: dict | None = None, **_):
    rows, rec = tools.rank_channels(_profile(venture, ctx) or CURATED_PROFILE["ecommerce"])
    return {"kind": "platforms", "options": rows}, rec


def research_kit(venture: str, ctx: dict | None = None, **_):
    prof = (ctx or {}).get("profile")
    out = tools.research_kit(prof, (ctx or {}).get("venture_en", venture))
    rec = DecisionRecord(agent="generator", decision="competitor research kit prepared", inputs_used=["category", "city (if given)"],
                         rule_or_method="research_kit_v1 (curated visit sheet + customer questions; map link opens Google Maps)",
                         explanation_en="Take this sheet when you visit. Fill the table for each competitor — the gaps you find are your chance.",
                         explanation_hi="जाते समय यह शीट साथ रखें। हर प्रतिस्पर्धी के लिए तालिका भरें — जो कमी मिले वही आपका मौका है।")
    return {"kind": "research", **out}, rec


def location_kit(venture: str, ctx: dict | None = None, **_):
    out = tools.location_kit((ctx or {}).get("profile"))
    rec = DecisionRecord(agent="generator", decision="shop location and rent agreement checklist prepared", inputs_used=["category", "city (if given)"],
                         rule_or_method="location_kit_v1 (curated checklist; rent rule of thumb 10–15% of sales — uncited)",
                         explanation_en="Check every point before paying a deposit. The licences you need later depend on this agreement.",
                         explanation_hi="जमा राशि देने से पहले हर बिंदु जाँचें। आगे के लाइसेंस इसी अनुबंध पर निर्भर हैं।",
                         sources=[{"title": "Registration Act, 1908 — section 17 (leases of a year or more)", "url": "https://www.indiacode.nic.in"}])
    return {"kind": "location", **out}, rec


def suppliers(venture: str, ctx: dict | None = None, name: str = "", **_):
    from ..rules.composer import CATEGORIES
    prof = (ctx or {}).get("profile")
    c = CATEGORIES.get((prof or {}).get("category") or "")
    who = c["suppliers_en"] if c else "suppliers in your area"
    city = (prof or {}).get("city")
    terms = (c["map_terms"][:-1] or c["map_terms"]) if c else ["wholesalers"]
    maps = [{"label": f"{m.title()} near {city or 'you'}", "url": tools.maps_link(m, city)} for m in terms]
    store = (name or "[Your shop name]").strip()[:60]
    kind = ((prof or {}).get("label") or (ctx or {}).get("venture_en") or venture).lower()
    msg = (f"Namaste, I am opening {store}, a {kind} in {city or '[your area]'}. "
           "Please share: 1) your price list / trade discount, 2) minimum order, 3) credit period, 4) delivery time to my area, "
           "5) whether you take back unsold or damaged items. I plan to place my first order in [month]. Thank you.")
    rec = DecisionRecord(agent="generator", decision="supplier enquiry and comparison prepared", inputs_used=["category", "city (if given)"],
                         rule_or_method="supplier_kit_v1; quotes compared by quotes_v1 once you enter them",
                         explanation_en=f"Send this to 3–5 {who}. Enter their replies below and Hetu compares them.",
                         explanation_hi="यह संदेश 3–5 सप्लायरों को भेजें। उनके जवाब नीचे लिखें, हेतु तुलना करेगा।", user_can_override=True)
    return {"kind": "suppliers", "who": who, "maps": maps, "message": msg}, rec


def kit(venture: str, ctx: dict | None = None, key: str = "", **_):
    out = tools.kit(key, (ctx or {}).get("profile"))
    if not out:
        return {"kind": "kit", "error": "Unknown kit"}, None
    rec = DecisionRecord(agent="generator", decision=f"application kit prepared: {key}", inputs_used=["state (if given)", "city (if given)"],
                         rule_or_method="registration_kit_v1 (curated documents and steps; portals differ by state — search link provided)",
                         explanation_en="Collect these documents first, then apply. Use only official .gov.in portals; never pay agents who promise 'instant' licences.",
                         explanation_hi="पहले ये दस्तावेज़ जुटाएँ, फिर आवेदन करें। केवल सरकारी .gov.in पोर्टल इस्तेमाल करें; 'तुरंत लाइसेंस' का वादा करने वाले एजेंटों को पैसे न दें।",
                         confidence=0.7, sources=[out["source"]] if out.get("source") else [])
    return {"kind": "kit", "key": key, **out}, rec


def launch_kit(venture: str, ctx: dict | None = None, **_):
    rec = DecisionRecord(agent="generator", decision="launch kit opened", inputs_used=[f"venture: {venture}"],
                         rule_or_method="launch_kit_v1: you give a shop name and highlights; Hetu writes the copy",
                         explanation_en="Hetu writes your Google listing, WhatsApp messages, Instagram bio and an opening flyer.",
                         explanation_hi="हेतु आपकी Google लिस्टिंग, व्हाट्सऐप संदेश, इंस्टाग्राम बायो और उद्घाटन पर्चा लिखेगा।")
    return {"kind": "launch"}, rec


def ledger(venture: str, **_):
    rec = DecisionRecord(agent="generator", decision="records book opened", inputs_used=["none"],
                         rule_or_method="ledger_v1: entries are stored encrypted on this device only; totals are simple sums",
                         explanation_en="Your sales and expenses stay on this phone. Hetu adds them up and shows profit by day and month.",
                         explanation_hi="आपकी बिक्री और खर्च इसी फ़ोन पर रहते हैं। हेतु जोड़कर दिन और महीने का मुनाफ़ा दिखाता है।")
    return {"kind": "ledger"}, rec


def copyright_basics(venture: str, **_):
    items = ["Copyright protects original literary, dramatic, musical and artistic works, software, films and sound recordings.",
             "It protects how an idea is expressed, not the idea itself.",
             "Copyright exists from creation. Registration gives an official record that is strong evidence in a dispute.",
             "One application covers one work. The applicant signs it and pays the fee on the Copyright Office portal.",
             "If the applicant is not the only author, a no objection letter from the author is attached.",
             "Names, slogans and logos used to sell goods are usually protected as trademarks, which follow different rules."]
    rec = DecisionRecord(agent="generator", decision="copyright basics explained", inputs_used=[f"venture: {venture}"],
                         rule_or_method="copyright_basics_v1 (curated from the Copyright Office and Copyright Rules, 2013)",
                         explanation_en="Plain summary to read before filing. This is general information, not legal advice.",
                         explanation_hi="दाखिल करने से पहले पढ़ने के लिए सरल सारांश। यह सामान्य जानकारी है, कानूनी सलाह नहीं।",
                         confidence=0.9, sources=[{"title": "Copyright Office, Govt. of India", "url": "https://copyright.gov.in"},
                                                  {"title": "Copyright Rules, 2013 — Rule 70", "url": "https://indiankanoon.org/doc/140435564/"}])
    return {"kind": "checklist", "items": items}, rec


GENERATORS = {"budget": budget, "domain": domain, "policies": policies, "niche": niche, "platform": platform,
              "copyright_basics": copyright_basics, "research_kit": research_kit, "location_kit": location_kit, "suppliers": suppliers,
              "kit": kit, "launch_kit": launch_kit, "ledger": ledger}
