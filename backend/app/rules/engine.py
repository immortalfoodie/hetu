"""Deterministic decision engine. Rules decide; every decision returns a DecisionRecord.

- identify_venture   : free text -> venture (keyword rules; the LLM may only *suggest*, user confirms)
- assess_readiness   : questionnaire answers -> stage 0..4 with met/unmet prerequisites + counterfactual
- build_roadmap      : venture + stage -> tasks, each tagged auto / approve / offline with a reason
- check_schemes      : profile -> per-scheme criteria met / not met / unknown, with sources
"""
from ..i18n import mr, mr_join
from ..xai.decision import DecisionRecord
from .catalog import SRC, STAGES, VENTURES


def _src(keys):
    return [SRC[k] for k in keys if k and k in SRC]


# ------------------------------------------------------------------ venture identification
def _kw_hit(word: str, text: str) -> bool:
    """Whole-word match for Latin keywords ("art" must not match "start"); substring for Devanagari."""
    import re
    if word.isascii():
        return re.search(r"(?<![a-z])" + re.escape(word) + r"(?![a-z])", text) is not None
    return word in text


def identify_venture(text: str) -> tuple[str | None, DecisionRecord]:
    t = (text or "").lower()
    scores = {}
    for vid, v in VENTURES.items():
        hits = [k for k in v["keywords"] if _kw_hit(k.lower(), t)]
        if hits:
            scores[vid] = hits
    if not scores:
        rec = DecisionRecord(
            agent="intake", decision="venture = unknown", inputs_used=["goal_text (redacted)"],
            rule_or_method="keyword_rules_v1: no venture keywords matched",
            explanation_en="I could not tell which business you mean. Please pick one.",
            explanation_hi="मैं समझ नहीं पाया कि आप कौन सा व्यवसाय चाहते हैं। कृपया एक चुनें।",
            explanation_mr="तुम्हाला कोणता व्यवसाय म्हणायचा आहे ते समजले नाही. कृपया एक निवडा.",
            confidence=0.0, user_can_override=True)
        return None, rec
    best = max(scores, key=lambda k: len(scores[k]))
    v = VENTURES[best]
    rec = DecisionRecord(
        agent="intake", decision=f"venture = {best}", inputs_used=[f"matched words: {', '.join(scores[best])}"],
        rule_or_method=f"keyword_rules_v1: most keyword matches -> {best}",
        explanation_en=f"You mentioned {', '.join(scores[best])}, so I think you want to start a {v['en']}. Please confirm.",
        explanation_hi=f"आपने {', '.join(scores[best])} कहा, इसलिए लगता है आप {v['hi']} शुरू करना चाहते हैं। कृपया पुष्टि करें।",
        explanation_mr=f"तुम्ही {', '.join(scores[best])} असे म्हणालात, म्हणून तुम्हाला {mr(v['en'])} सुरू करायचा आहे असे वाटते. कृपया पुष्टी करा.",
        confidence=0.9 if len(scores) == 1 else 0.7, user_can_override=True,
        detail={"alternatives": [k for k in scores if k != best]})
    return best, rec


# ------------------------------------------------------------------ readiness
def assess_readiness(venture_id: str, answers: dict, v: dict | None = None) -> tuple[int, DecisionRecord]:
    v = v or VENTURES[venture_id]
    prereqs = v["stage_prereqs"]
    q_ids = [q["id"] for q in v["questions"]]
    missing = [q for q in q_ids if q not in answers]

    def check(stage):
        met, unmet = [], []
        for qid, allowed, en, hi in prereqs[stage]:
            (met if answers.get(qid) in allowed else unmet).append({"q": qid, "en": en, "hi": hi})
        return met, unmet

    stage = 0
    if not check(4)[1]:
        stage = 4
    else:
        for s in (1, 2, 3):
            if check(s)[1]:
                break
            stage = s

    met, _ = check(stage) if stage else ([], [])
    # Stage 3 -> 4 happens by registering and operating, so there is no questionnaire counterfactual past 3.
    nxt = stage + 1 if stage < 3 else None
    _, unmet_next = check(nxt) if nxt else ([], [])

    s_en, s_hi = STAGES[stage]["en"], STAGES[stage]["hi"]
    why_en = "; ".join(m["en"] for m in met) or "You are just starting to explore this idea"
    why_hi = "; ".join(m["hi"] for m in met) or "आप अभी इस विचार को समझना शुरू कर रहे हैं"
    forms_en = ("Forms are unlocked: you are ready to register." if stage >= 3 else
                "Forms stay locked for now — filing registrations this early would waste time and money.")
    forms_hi = ("फ़ॉर्म खुल गए हैं: आप पंजीकरण के लिए तैयार हैं।" if stage >= 3 else
                "अभी फ़ॉर्म बंद रहेंगे — इतनी जल्दी पंजीकरण करना समय और पैसे की बर्बादी होगी।")
    cf_en = cf_hi = None
    if unmet_next:
        cf_en = f"To reach '{STAGES[nxt]['en']}': " + "; ".join(u["en"] for u in unmet_next)
        cf_hi = f"'{STAGES[nxt]['hi']}' तक पहुँचने के लिए: " + "; ".join(u["hi"] for u in unmet_next)
    why_mr = mr_join([m["en"] for m in met]) if met else "तुम्ही ही कल्पना नुकतीच समजून घ्यायला सुरुवात करत आहात"
    forms_mr = ("फॉर्म उघडले आहेत: तुम्ही नोंदणीसाठी तयार आहात." if stage >= 3 else
                "सध्या फॉर्म बंद राहतील — इतक्या लवकर नोंदणी केल्यास वेळ आणि पैसा वाया जाईल.")
    cf_mr = (f"'{mr(STAGES[nxt]['en'])}' पर्यंत पोहोचण्यासाठी: " + mr_join([u["en"] for u in unmet_next])) if unmet_next else None
    conf = round(1.0 - 0.1 * len(missing), 2)
    rec = DecisionRecord(
        agent="readiness_assessor", decision=f"stage = {stage} ({s_en})",
        inputs_used=[f"{k}: {answers[k]}" for k in q_ids if k in answers],
        rule_or_method=f"readiness_rules_v1[{venture_id}]: highest stage whose prerequisites are all met",
        explanation_en=f"Stage {stage} – {s_en}. Because: {why_en}. {forms_en}",
        explanation_hi=f"चरण {stage} – {s_hi}। कारण: {why_hi}। {forms_hi}",
        counterfactual_en=cf_en, counterfactual_hi=cf_hi, confidence=max(conf, 0.3),
        explanation_mr=f"टप्पा {stage} – {mr(s_en)}. कारण: {why_mr}. {forms_mr}", counterfactual_mr=cf_mr,
        user_can_override=False,
        detail={"met": met, "unmet_next": unmet_next, "missing_answers": missing, "stage_name_en": s_en,
                "stage_name_hi": s_hi})
    return stage, rec


# ------------------------------------------------------------------ task tagging
TAG_RULES = [
    ("physical", "offline", "You need to do this in person (visiting, buying, building or meeting). Hetu guides and reminds you.",
     "यह आपको खुद जाकर करना होगा (जाना, खरीदना, बनाना या मिलना)। हेतु मार्गदर्शन देगा और याद दिलाएगा।"),
    ("personal", "offline", "Only you can do this part (your own creative work, signature or consent from others). Hetu guides and reminds you.",
     "यह हिस्सा केवल आप कर सकते हैं (आपका अपना रचनात्मक काम, हस्ताक्षर या दूसरों की सहमति)। हेतु मार्गदर्शन देगा और याद दिलाएगा।"),
    ("payment", "approve", "Involves a payment — only you can authorise money leaving your account.",
     "इसमें भुगतान है — आपके खाते से पैसा केवल आपकी अनुमति से जा सकता है।"),
    ("auth", "approve", "Needs your OTP / KYC / final submit. Hetu prepares everything, you approve the last step.",
     "इसमें आपका OTP / KYC / अंतिम सबमिट चाहिए। हेतु सब तैयार करेगा, आख़िरी कदम आप उठाएँगे।"),
    ("commitment", "approve", "A business commitment (deal, order) — Hetu helps compare, you decide.",
     "यह एक व्यावसायिक फ़ैसला है (सौदा, ऑर्डर) — हेतु तुलना में मदद करेगा, फ़ैसला आपका।"),
    ("digital", "auto", "Fully digital and needs no authorisation — Hetu does it for you.",
     "पूरी तरह डिजिटल और किसी अनुमति की ज़रूरत नहीं — हेतु आपके लिए करेगा।"),
]


def tag_task(task: dict) -> tuple[str, str, str, str]:
    for attr, tag, en, hi in TAG_RULES:
        if task.get(attr):
            return tag, en, hi, attr
    return "approve", "Unclassified — defaulting to asking you first.", "अवर्गीकृत — पहले आपसे पूछा जाएगा।", "default"


def build_roadmap(venture_id: str, stage: int, v: dict | None = None) -> tuple[list[dict], DecisionRecord]:
    v = v or VENTURES[venture_id]
    src = v.get("src", SRC)
    tasks = []
    counts = {"auto": 0, "approve": 0, "offline": 0}
    for t in v["tasks"]:
        tag, en, hi, attr = tag_task(t)
        if t.get("reg") == "not_needed":   # shown with its reason, but it is not work to do
            tasks.append({"id": t["id"], "stage": t["stage"], "title_en": t["en"], "title_hi": t["hi"], "tag": tag, "status": "notneeded",
                          "reg": "not_needed", "reg_why_en": t.get("reg_why_en"), "reg_why_hi": t.get("reg_why_hi"),
                          "reg_cf_en": t.get("reg_cf_en"), "reg_cf_hi": t.get("reg_cf_hi"), "reg_rule": t.get("reg_rule"),
                          "reg_sources": t.get("reg_sources") or [], "form_id": None, "generator": None, "locked": False,
                          "tag_reason_en": en, "tag_reason_hi": hi, "tag_rule": f"task_tag_rules_v1: attribute '{attr}' -> {tag}", "sources": []})
            continue
        counts[tag] += 1
        # "earlier" = belongs to a stage you have passed; shown so you can confirm it was done.
        status = "now" if t["stage"] == stage else ("later" if t["stage"] > stage else "earlier")
        locked = bool(t.get("form_id")) and stage < 3
        tasks.append({
            "id": t["id"], "stage": t["stage"], "title_en": t["en"], "title_hi": t["hi"], "tag": tag,
            "tag_reason_en": en, "tag_reason_hi": hi, "tag_rule": f"task_tag_rules_v1: attribute '{attr}' -> {tag}",
            "form_id": t.get("form_id"), "generator": t.get("generator"), "status": status,
            "locked": locked, "lock_reason_en": "Unlocks at stage 3 (Ready to register)." if locked else None,
            "lock_reason_hi": "चरण 3 (पंजीकरण के लिए तैयार) पर खुलेगा।" if locked else None,
            "lock_reason_mr": mr("Unlocks at stage 3 (Ready to register).") if locked else None,
            "sources": [src[k] for k in t.get("sources", []) if k in src],
            "kit": t.get("kit"), "reg": t.get("reg"), "reg_why_en": t.get("reg_why_en"), "reg_why_hi": t.get("reg_why_hi"),
            "reg_cf_en": t.get("reg_cf_en"), "reg_cf_hi": t.get("reg_cf_hi"), "reg_rule": t.get("reg_rule"),
            "reg_sources": t.get("reg_sources") or [],
        })
    total = sum(counts.values())
    pct = {k: round(100 * c / total) for k, c in counts.items()}
    rec = DecisionRecord(
        agent="task_classifier", decision=f"{venture_id}: auto={counts['auto']} approve={counts['approve']} offline={counts['offline']}",
        inputs_used=[f"venture: {venture_id}", f"stage: {stage}", f"tasks: {total}"],
        rule_or_method="task_tag_rules_v1: physical->offline; payment/auth/commitment->approve; digital->auto",
        explanation_en=(f"This is {'a mostly online' if v['nature']=='digital' else 'a part online, part hands-on'} plan: about {pct['auto']}% Hetu can do, {pct['approve']}% needs your approval, "
                        f"{pct['offline']}% you do yourself."),
        explanation_hi=(f"यह व्यवसाय {'डिजिटल' if v['nature']=='digital' else 'आधा ऑनलाइन, आधा ऑफ़लाइन'} है: लगभग {pct['auto']}% हेतु करेगा, "
                        f"{pct['approve']}% में आपकी अनुमति चाहिए, {pct['offline']}% आपको खुद करना है।"),
        explanation_mr=(f"ही {'बहुतेक ऑनलाइन' if v['nature']=='digital' else 'काही ऑनलाइन, काही प्रत्यक्ष'} योजना आहे: सुमारे {pct['auto']}% हेतु करू शकतो, "
                        f"{pct['approve']}% साठी तुमची मंजुरी लागते, {pct['offline']}% तुम्ही स्वतः करता."),
        confidence=1.0, detail={"counts": counts, "percent": pct, "nature": v["nature"]})
    return tasks, rec


# ------------------------------------------------------------------ schemes
LOAN_BANDS = ["<50k", "50k-5L", "5L-10L", "10L-20L", "20L+"]

SCHEMES = [
    {"id": "mudra", "en": "PM MUDRA Yojana (business loan without collateral)", "hi": "प्रधानमंत्री मुद्रा योजना (बिना गारंटी व्यवसाय लोन)",
     "source": "mudra", "benefit_en": "Loans up to ₹20 lakh in categories Shishu / Kishore / Tarun / Tarun Plus.",
     "benefit_hi": "शिशु / किशोर / तरुण / तरुण प्लस श्रेणियों में ₹20 लाख तक का लोन।",
     "criteria": [
         {"field": "_micro_enterprise", "op": "true", "value": True,
          "en": "Income-generating micro enterprise (incl. agri-allied like dairy)", "hi": "आय देने वाला सूक्ष्म उद्यम (डेयरी जैसे कृषि-संबद्ध सहित)"},
         {"field": "loan_band", "op": "in", "value": ["<50k", "50k-5L", "5L-10L", "10L-20L"],
          "en": "Loan need up to ₹20 lakh", "hi": "लोन की ज़रूरत ₹20 लाख तक"},
     ], "note_en": "Bank decides final approval; Tarun Plus (₹10–20 lakh) is for borrowers who repaid an earlier Tarun loan.",
     "note_hi": "अंतिम मंज़ूरी बैंक देता है; तरुण प्लस (₹10–20 लाख) उनके लिए है जिन्होंने पहले तरुण लोन चुकाया है।"},
    {"id": "standup", "en": "Stand-Up India", "hi": "स्टैंड-अप इंडिया", "source": "standup",
     "benefit_en": "Bank loans from ₹10 lakh to ₹1 crore for a new enterprise.", "benefit_hi": "नए उद्यम के लिए ₹10 लाख से ₹1 करोड़ तक बैंक लोन।",
     "criteria": [
         {"field": "_sc_st_or_woman", "op": "true", "value": True, "en": "SC/ST and/or woman entrepreneur", "hi": "SC/ST और/या महिला उद्यमी"},
         {"field": "existing_business", "op": "eq", "value": False, "en": "New (greenfield) enterprise", "hi": "नया (ग्रीनफ़ील्ड) उद्यम"},
         {"field": "loan_band", "op": "in", "value": ["10L-20L", "20L+"], "en": "Loan need ₹10 lakh or more", "hi": "लोन की ज़रूरत ₹10 लाख या अधिक"},
     ], "note_en": "Age 18+. Covers manufacturing, services, trading and agri-allied activities.",
     "note_hi": "आयु 18+। विनिर्माण, सेवा, व्यापार और कृषि-संबद्ध गतिविधियाँ शामिल।"},
    {"id": "pmegp", "en": "PMEGP (subsidy for new micro enterprises)", "hi": "PMEGP (नए सूक्ष्म उद्यमों के लिए सब्सिडी)", "source": "pmegp",
     "benefit_en": "Margin-money subsidy of roughly 15–35% of project cost (higher for special categories and rural areas).",
     "benefit_hi": "परियोजना लागत का लगभग 15–35% मार्जिन मनी सब्सिडी (विशेष श्रेणी और ग्रामीण क्षेत्रों में अधिक)।",
     "criteria": [
         {"field": "existing_business", "op": "eq", "value": False, "en": "Only for new projects", "hi": "केवल नई परियोजनाओं के लिए"},
         {"field": "_pmegp_activity", "op": "true", "value": True, "en": "Manufacturing or service activity (pure trading/reselling is generally not covered)",
          "hi": "विनिर्माण या सेवा गतिविधि (केवल खरीद-बिक्री आमतौर पर शामिल नहीं)"},
     ], "note_en": "Larger projects need minimum education (8th pass). Check the negative list on the KVIC portal.",
     "note_hi": "बड़ी परियोजनाओं के लिए न्यूनतम शिक्षा (8वीं पास) ज़रूरी। KVIC पोर्टल पर नकारात्मक सूची देखें।"},
    {"id": "pmfme", "en": "PMFME (micro food processing support)", "hi": "PMFME (सूक्ष्म खाद्य प्रसंस्करण सहायता)", "source": "pmfme",
     "benefit_en": "Credit-linked capital subsidy for micro food processing units.", "benefit_hi": "सूक्ष्म खाद्य प्रसंस्करण इकाइयों के लिए ऋण-आधारित पूँजी सब्सिडी।",
     "criteria": [
         {"field": "_food_processing", "op": "true", "value": True, "en": "Food processing activity (e.g. sweets, pickles, paneer, ghee)",
          "hi": "खाद्य प्रसंस्करण गतिविधि (जैसे मिठाई, अचार, पनीर, घी)"},
     ], "note_en": "Preference for 'One District One Product' items in your district.", "note_hi": "आपके ज़िले के 'एक ज़िला एक उत्पाद' को प्राथमिकता।"},
    {"id": "kcc_ah", "en": "Kisan Credit Card for Animal Husbandry", "hi": "पशुपालन के लिए किसान क्रेडिट कार्ड", "source": "dahd",
     "benefit_en": "Short-term working-capital credit for feed, vet care and upkeep of animals.", "benefit_hi": "चारा, इलाज और पशुओं की देखभाल के लिए अल्पकालिक कार्यशील पूँजी ऋण।",
     "criteria": [
         {"field": "_animal_husbandry", "op": "true", "value": True, "en": "Dairy / animal husbandry activity", "hi": "डेयरी / पशुपालन गतिविधि"},
         {"field": "stage", "op": "gte", "value": 2, "en": "You are setting up or running the dairy", "hi": "आप डेयरी शुरू कर रहे हैं या चला रहे हैं"},
     ], "note_en": "Apply at your bank branch.", "note_hi": "अपनी बैंक शाखा में आवेदन करें।"},
]


def _derive(profile: dict) -> dict:
    p = dict(profile)
    cat, gender = p.get("social_category"), p.get("gender")
    if cat is None and gender is None:
        p["_sc_st_or_woman"] = None
    else:
        p["_sc_st_or_woman"] = (cat in ("SC", "ST")) or (gender == "Female")
    v = p.get("venture")
    sector, category = p.get("sector"), p.get("category")   # set for profile-based ("custom") ventures
    p["_micro_enterprise"] = None if v == "creator" else True
    if v == "custom":
        p["_pmegp_activity"] = {"manufacturing": True, "service": True, "food": True, "retail": False}.get(sector)
        p["_food_processing"] = None if sector == "food" else False
        p["_animal_husbandry"] = sector == "agri"
    else:
        p["_pmegp_activity"] = {"food": True, "dairy": None, "ecommerce": None, "kirana": False,
                                "tailoring": True, "salon": True, "repair": True, "coaching": True}.get(v)
        p["_food_processing"] = {"food": True, "dairy": None, "ecommerce": False, "kirana": False,
                                 "tailoring": False, "salon": False, "repair": False, "coaching": False}.get(v)
        p["_animal_husbandry"] = {"dairy": True}.get(v, False if v else None)
    return p


def _eval(c, p):
    val = p.get(c["field"])
    if val is None:
        return "unknown"
    op = c["op"]
    ok = (val in c["value"]) if op == "in" else (val == c["value"]) if op == "eq" else (
        bool(val) is True) if op == "true" else (val >= c["value"]) if op == "gte" else False
    return "met" if ok else "not_met"


def check_schemes(profile: dict) -> tuple[list[dict], DecisionRecord]:
    p = _derive(profile)
    results = []
    for s in SCHEMES:
        crit = [{"en": c["en"], "hi": c["hi"], "result": _eval(c, p)} for c in s["criteria"]]
        if any(c["result"] == "not_met" for c in crit):
            status = "not_eligible"
        elif any(c["result"] == "unknown" for c in crit):
            status = "maybe"
        else:
            status = "likely"
        unmet = [c for c in crit if c["result"] != "met"]
        results.append({
            "id": s["id"], "name_en": s["en"], "name_hi": s["hi"], "status": status,
            "benefit_en": s["benefit_en"], "benefit_hi": s["benefit_hi"], "criteria": crit,
            "note_en": s["note_en"], "note_hi": s["note_hi"], "source": SRC[s["source"]],
            "counterfactual_en": ("Would change if: " + "; ".join(c["en"] for c in unmet)) if unmet else None,
            "counterfactual_hi": ("बदल सकता है अगर: " + "; ".join(c["hi"] for c in unmet)) if unmet else None,
            "counterfactual_mr": ("बदलू शकते जर: " + mr_join([c["en"] for c in unmet])) if unmet else None,
        })
    likely = [r["id"] for r in results if r["status"] == "likely"]
    rec = DecisionRecord(
        agent="scheme_checker", decision=f"likely eligible: {', '.join(likely) or 'none'}",
        inputs_used=[f"{k}: {'provided' if profile.get(k) is not None else 'not provided'}" for k in
                     ("venture", "stage", "loan_band", "social_category", "gender", "existing_business")],
        rule_or_method="scheme_rules_v1: every criterion must be met; unknown -> 'maybe'; any unmet -> 'not eligible'",
        explanation_en="Each scheme shows which conditions you meet, don't meet, or that we don't know yet. "
                       "These are simplified rules — the bank or agency makes the final decision.",
        explanation_hi="हर योजना में दिखाया है कि कौन सी शर्तें पूरी हैं, कौन सी नहीं, और किनका अभी पता नहीं। "
                       "ये सरल नियम हैं — अंतिम फ़ैसला बैंक या एजेंसी करती है।",
        explanation_mr="प्रत्येक योजनेत दाखवले आहे की कोणत्या अटी पूर्ण होतात, कोणत्या नाही, आणि कोणत्या अजून माहीत नाहीत. "
                       "हे सोपे नियम आहेत — अंतिम निर्णय बँक किंवा संस्था घेते.",
        confidence=0.8, sources=[SRC[s["source"]] for s in SCHEMES], user_can_override=False)
    return results, rec


def insights(venture_id: str, v: dict | None = None) -> list[dict]:
    v = v or VENTURES[venture_id]
    src = v.get("src", SRC)
    out = []
    for i in v["insights"]:
        out.append({"en": i["en"], "hi": i["hi"], "source": src.get(i["source"]) if i["source"] else None,
                    "uncited": i["source"] is None})
    return out
