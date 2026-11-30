"""Filing catalog + router for businesses that already exist (the Filing Desk).

Every filing is classified by explicit, inspectable rules (XAI principle P3):
  self_file   – the applicant files it themselves (OTP / EVC / DSC). Hetu may prepare and fill; the user submits.
  handoff     – reserved for licensed professionals (advocate, registered agent, CA, CS). Hetu prepares a dossier only.
  not_allowed – Hetu will not do this at all.
An action says how Hetu helps: fill_spec (known form), fill_generic (any allowlisted form), guide (checklist), handoff.
Legal notes are simplified summaries with sources; they are not legal advice.
"""
from ..xai.decision import DecisionRecord

SOURCES = {
    "udyam": {"title": "Udyam Registration portal", "url": "https://udyamregistration.gov.in"},
    "gst": {"title": "GST portal", "url": "https://www.gst.gov.in"},
    "fssai": {"title": "FSSAI FoSCoS portal", "url": "https://foscos.fssai.gov.in"},
    "copyright": {"title": "Copyright Office — Rule 70, Copyright Rules 2013", "url": "https://indiankanoon.org/doc/140435564/"},
    "startup": {"title": "Startup India (DPIIT recognition)", "url": "https://www.startupindia.gov.in"},
    "incometax": {"title": "Income Tax e-filing portal", "url": "https://www.incometax.gov.in"},
    "dgft": {"title": "DGFT (Importer Exporter Code)", "url": "https://www.dgft.gov.in"},
    "gem": {"title": "Government e-Marketplace (GeM)", "url": "https://gem.gov.in"},
    "tm145": {"title": "Trade Marks Act, section 145 (agents)", "url": "https://www.iplaw.in/section-145-agents/"},
    "patent": {"title": "Patents Act — patent agents (sections 127, 129)", "url": "https://thelegalbridge.in/notes/patent-agents/"},
    "mca": {"title": "Ministry of Corporate Affairs (MCA21)", "url": "https://www.mca.gov.in"},
}

FILINGS = [
    # ---------------- self-file, Hetu fills a known form
    {"id": "udyam", "en": "Udyam (MSME) registration", "hi": "उद्यम (MSME) पंजीकरण", "class": "self_file", "action": "fill_spec", "form_id": "udyam",
     "keywords": ["udyam", "msme", "udyog aadhaar", "उद्यम"], "source": "udyam",
     "basis_en": "Self-registration by the enterprise owner using their own Aadhaar OTP.", "basis_hi": "मालिक अपने आधार OTP से स्वयं पंजीकरण करता है।"},
    {"id": "gst_reg", "en": "GST registration", "hi": "GST पंजीकरण", "class": "self_file", "action": "fill_spec", "form_id": "gst",
     "keywords": ["gst registration", "gstin", "new gst", "जीएसटी पंजीकरण"], "source": "gst",
     "basis_en": "The applicant submits REG-01 and verifies it with OTP (EVC) or DSC.", "basis_hi": "आवेदक REG-01 जमा करके OTP (EVC) या DSC से सत्यापित करता है।"},
    {"id": "fssai", "en": "FSSAI food registration", "hi": "FSSAI खाद्य पंजीकरण", "class": "self_file", "action": "fill_spec", "form_id": "fssai",
     "keywords": ["fssai", "food licence", "food license", "food registration"], "source": "fssai",
     "basis_en": "The food business operator applies on FoSCoS themselves.", "basis_hi": "खाद्य व्यवसायी स्वयं FoSCoS पर आवेदन करता है।"},
    {"id": "copyright", "en": "Copyright registration (Form XIV)", "hi": "कॉपीराइट पंजीकरण (फ़ॉर्म XIV)", "class": "self_file", "action": "fill_spec", "form_id": "copyright",
     "keywords": ["copyright", "कॉपीराइट"], "source": "copyright",
     "basis_en": "Rule 70(3): the application is signed by the applicant.", "basis_hi": "नियम 70(3): आवेदन पर आवेदक हस्ताक्षर करता है।"},
    # ---------------- self-file, Hetu fills via the generic form filler
    {"id": "dpiit", "en": "Startup India (DPIIT) recognition", "hi": "स्टार्टअप इंडिया (DPIIT) मान्यता", "class": "self_file", "action": "fill_generic",
     "url_path": "/sandbox/dpiit.html", "keywords": ["dpiit", "startup india", "startup recognition", "स्टार्टअप"], "source": "startup",
     "basis_en": "The startup applies for recognition itself through its authorised representative.", "basis_hi": "स्टार्टअप अपने अधिकृत प्रतिनिधि के माध्यम से स्वयं आवेदन करता है।"},
    # ---------------- self-file, guided (no form automation yet)
    {"id": "gst_return", "en": "GST returns (GSTR-1, GSTR-3B)", "hi": "GST रिटर्न (GSTR-1, GSTR-3B)", "class": "self_file", "action": "guide",
     "keywords": ["gst return", "gstr", "3b", "gstr-1", "रिटर्न"], "source": "gst", "caution": True,
     "basis_en": "The taxpayer files and verifies with EVC or DSC. Mistakes carry penalties, so Hetu guides and reminds instead of filling.",
     "basis_hi": "करदाता EVC या DSC से रिटर्न भरता है। गलती पर जुर्माना लगता है, इसलिए हेतु भरने के बजाय मार्गदर्शन करता है।",
     "steps_en": ["Download your sales and purchase registers", "Reconcile purchases with GSTR-2B", "File GSTR-1 (outward supplies)", "File GSTR-3B and pay tax", "Verify with EVC or DSC"],
     "steps_hi": ["बिक्री और ख़रीद रजिस्टर डाउनलोड करें", "ख़रीद को GSTR-2B से मिलाएँ", "GSTR-1 (बिक्री) भरें", "GSTR-3B भरें और कर चुकाएँ", "EVC या DSC से सत्यापित करें"]},
    {"id": "itr", "en": "Income tax return", "hi": "आयकर रिटर्न", "class": "self_file", "action": "guide",
     "keywords": ["income tax", "itr", "tax return", "आयकर"], "source": "incometax", "caution": True,
     "basis_en": "Taxpayers file and e-verify their own return. Hetu guides; complex cases should use a CA.",
     "basis_hi": "करदाता स्वयं रिटर्न भरकर ई-सत्यापन करते हैं। हेतु मार्गदर्शन करता है; जटिल मामलों में CA की मदद लें।",
     "steps_en": ["Collect Form 16 / 26AS / AIS", "Choose the right ITR form", "Check pre-filled data on the portal", "Pay any balance tax", "File and e-verify within 30 days"],
     "steps_hi": ["फ़ॉर्म 16 / 26AS / AIS इकट्ठा करें", "सही ITR फ़ॉर्म चुनें", "पोर्टल पर पहले से भरा डेटा जाँचें", "बचा कर चुकाएँ", "30 दिन में फ़ाइल और ई-सत्यापन करें"]},
    {"id": "iec", "en": "Importer Exporter Code (IEC)", "hi": "आयातक निर्यातक कोड (IEC)", "class": "self_file", "action": "guide",
     "keywords": ["iec", "import export", "export code", "निर्यात"], "source": "dgft",
     "basis_en": "The business applies on the DGFT portal itself.", "basis_hi": "व्यवसाय स्वयं DGFT पोर्टल पर आवेदन करता है।",
     "steps_en": ["Keep PAN, bank details and address proof ready", "Register on the DGFT portal", "Fill the IEC application", "Pay the fee and sign with Aadhaar OTP or DSC"],
     "steps_hi": ["PAN, बैंक विवरण और पते का प्रमाण तैयार रखें", "DGFT पोर्टल पर पंजीकरण करें", "IEC आवेदन भरें", "शुल्क चुकाएँ और आधार OTP या DSC से हस्ताक्षर करें"]},
    {"id": "gem", "en": "GeM seller registration", "hi": "GeM विक्रेता पंजीकरण", "class": "self_file", "action": "guide",
     "keywords": ["gem", "government e-marketplace", "sell to government"], "source": "gem",
     "basis_en": "Sellers register on GeM themselves.", "basis_hi": "विक्रेता स्वयं GeM पर पंजीकरण करते हैं।",
     "steps_en": ["Keep PAN, Udyam and GST details ready", "Create a seller account", "Complete the business profile", "List products or services"],
     "steps_hi": ["PAN, उद्यम और GST विवरण तैयार रखें", "विक्रेता खाता बनाएँ", "व्यवसाय प्रोफ़ाइल पूरी करें", "उत्पाद या सेवाएँ सूचीबद्ध करें"]},
    # ---------------- reserved for licensed professionals
    {"id": "trademark", "en": "Trademark filing", "hi": "ट्रेडमार्क फ़ाइलिंग", "class": "handoff", "action": "handoff", "pro_en": "Trademark agent or advocate", "pro_hi": "ट्रेडमार्क एजेंट या वकील",
     "keywords": ["trademark", "brand name", "logo registration", "ट्रेडमार्क"], "source": "tm145",
     "basis_en": "Acting before the Registrar for someone else is limited to advocates and registered trademark agents. Class selection and search are professional judgment.",
     "basis_hi": "किसी और के लिए रजिस्ट्रार के सामने काम करना वकीलों और पंजीकृत ट्रेडमार्क एजेंटों तक सीमित है। वर्ग चुनना और खोज पेशेवर निर्णय है।",
     "docs_en": ["Brand name and logo file", "Goods or services you sell", "Date you first used the brand", "Applicant identity and address proof"],
     "docs_hi": ["ब्रांड नाम और लोगो फ़ाइल", "आप कौन सा सामान या सेवाएँ बेचते हैं", "ब्रांड पहली बार इस्तेमाल करने की तारीख़", "आवेदक की पहचान और पते का प्रमाण"]},
    {"id": "patent", "en": "Patent filing", "hi": "पेटेंट फ़ाइलिंग", "class": "handoff", "action": "handoff", "pro_en": "Registered patent agent", "pro_hi": "पंजीकृत पेटेंट एजेंट",
     "keywords": ["patent", "invention", "पेटेंट"], "source": "patent",
     "basis_en": "Practising as a patent agent requires registration, and drafting claims is specialist work.",
     "basis_hi": "पेटेंट एजेंट के रूप में काम करने के लिए पंजीकरण ज़रूरी है, और दावे लिखना विशेषज्ञ काम है।",
     "docs_en": ["Description of the invention", "Drawings or diagrams", "Inventor details", "Any earlier public disclosure dates"],
     "docs_hi": ["आविष्कार का विवरण", "चित्र या आरेख", "आविष्कारक का विवरण", "पहले सार्वजनिक खुलासे की तारीख़ें"]},
    {"id": "incorporation", "en": "Company or LLP incorporation", "hi": "कंपनी या LLP निगमन", "class": "handoff", "action": "handoff", "pro_en": "Company Secretary or Chartered Accountant", "pro_hi": "कंपनी सचिव या चार्टर्ड अकाउंटेंट",
     "keywords": ["incorporate", "private limited", "pvt ltd", "llp", "company registration", "spice"], "source": "mca",
     "basis_en": "Incorporation needs digital signatures of directors and certification by a practising professional on MCA forms.",
     "basis_hi": "निगमन के लिए निदेशकों के डिजिटल हस्ताक्षर और MCA फ़ॉर्म पर प्रैक्टिसिंग पेशेवर का प्रमाणन ज़रूरी है।",
     "docs_en": ["Proposed names", "Director PAN, Aadhaar and address proof", "Registered office proof and NOC", "Capital and shareholding plan"],
     "docs_hi": ["प्रस्तावित नाम", "निदेशकों का PAN, आधार और पते का प्रमाण", "पंजीकृत कार्यालय का प्रमाण और NOC", "पूँजी और शेयरधारिता योजना"]},
    {"id": "roc_annual", "en": "Company annual filings (AOC-4, MGT-7)", "hi": "कंपनी वार्षिक फ़ाइलिंग (AOC-4, MGT-7)", "class": "handoff", "action": "handoff", "pro_en": "Company Secretary or Chartered Accountant", "pro_hi": "कंपनी सचिव या चार्टर्ड अकाउंटेंट",
     "keywords": ["aoc-4", "mgt-7", "annual return", "roc", "annual filing"], "source": "mca",
     "basis_en": "Filed with director DSCs and, for many companies, professional certification; financial statements must be audited.",
     "basis_hi": "निदेशक DSC से और कई कंपनियों के लिए पेशेवर प्रमाणन के साथ भरा जाता है; वित्तीय विवरण ऑडिट होने चाहिए।",
     "docs_en": ["Audited financial statements", "Board and AGM details", "Shareholding as at year end", "Director details"],
     "docs_hi": ["ऑडिट किए गए वित्तीय विवरण", "बोर्ड और AGM विवरण", "वर्ष के अंत में शेयरधारिता", "निदेशक विवरण"]},
    {"id": "audit", "en": "Statutory audit or CA certificate", "hi": "वैधानिक ऑडिट या CA प्रमाणपत्र", "class": "handoff", "action": "handoff", "pro_en": "Chartered Accountant", "pro_hi": "चार्टर्ड अकाउंटेंट",
     "keywords": ["audit", "ca certificate", "auditor", "ऑडिट"], "source": "mca",
     "basis_en": "Only a practising Chartered Accountant can sign an audit report or certificate.",
     "basis_hi": "केवल प्रैक्टिसिंग चार्टर्ड अकाउंटेंट ही ऑडिट रिपोर्ट या प्रमाणपत्र पर हस्ताक्षर कर सकता है।",
     "docs_en": ["Books of accounts", "Bank statements", "Invoices and bills", "Previous year filings"],
     "docs_hi": ["लेखा पुस्तकें", "बैंक स्टेटमेंट", "बिल और चालान", "पिछले वर्ष की फ़ाइलिंग"]},
]

NOT_ALLOWED = [
    (["someone else", "my friend's", "on behalf of", "दूसरे के", "किसी और"],
     "Hetu only helps you file for yourself or your own business, with your own OTP or signature.",
     "हेतु केवल आपके अपने या आपके व्यवसाय के लिए, आपके अपने OTP या हस्ताक्षर से, फ़ाइल करने में मदद करता है।"),
    (["fake", "backdate", "forge", "bypass", "without otp", "नकली"],
     "Hetu will not help create false records or bypass verification.",
     "हेतु झूठे रिकॉर्ड बनाने या सत्यापन से बचने में मदद नहीं करेगा।"),
]

CLASS_LABEL = {
    "self_file": ("You can file this yourself", "आप इसे स्वयं फ़ाइल कर सकते हैं"),
    "handoff": ("Needs a licensed professional", "लाइसेंसधारी पेशेवर ज़रूरी"),
    "not_allowed": ("Hetu will not do this", "हेतु यह नहीं करेगा"),
}


def public_filing(f: dict) -> dict:
    out = {k: v for k, v in f.items() if k != "keywords"}
    out["source"] = SOURCES[f["source"]]
    out["class_en"], out["class_hi"] = CLASS_LABEL[f["class"]]
    return out


def route(text: str) -> tuple[list[dict], DecisionRecord]:
    """Map a free-text request to filings. Deterministic keyword rules; ambiguous -> show options."""
    t = (text or "").lower()
    for words, en, hi in NOT_ALLOWED:
        if any(w in t for w in words):
            rec = DecisionRecord(agent="filing_router", decision="request declined", inputs_used=["request text (redacted)"],
                                 rule_or_method="filing_rules_v1: not_allowed patterns", explanation_en=en, explanation_hi=hi,
                                 explanation_mr=None, confidence=0.9, user_can_override=False)
            return [], rec
    hits = []
    for f in FILINGS:
        score = sum(1 for k in f["keywords"] if k in t)
        if score:
            hits.append((score, f))
    hits.sort(key=lambda x: -x[0])
    matched = [public_filing(f) for _, f in hits[:3]]
    if not matched:
        rec = DecisionRecord(agent="filing_router", decision="no matching filing", inputs_used=["request text (redacted)"],
                             rule_or_method="filing_rules_v1: keyword match", explanation_en="I could not match this to a filing I know. Pick one from the list, or use 'Fill any form'.",
                             explanation_hi="मैं इसे किसी जानी-पहचानी फ़ाइलिंग से नहीं मिला पाया। सूची से चुनें, या 'कोई भी फ़ॉर्म भरें' इस्तेमाल करें।",
                             explanation_mr="हे कोणत्याही ओळखीच्या फाइलिंगशी जुळवता आले नाही. यादीतून निवडा, किंवा 'कोणताही फॉर्म भरा' वापरा.",
                             confidence=0.0, user_can_override=True)
        return [], rec
    top = matched[0]
    rec = DecisionRecord(
        agent="filing_router", decision=f"filing = {top['id']} ({top['class']})", inputs_used=["request text (redacted)", f"matches: {len(matched)}"],
        rule_or_method="filing_rules_v1: keyword match -> filing; class from the filing's legal basis",
        explanation_en=f"This looks like {top['en']}. {top['class_en']}: {top['basis_en']}",
        explanation_hi=f"यह {top['hi']} लगता है। {top['class_hi']}: {top['basis_hi']}",
        confidence=0.85 if len(matched) == 1 else 0.6, sources=[top["source"]], user_can_override=True)
    return matched, rec


# ---------------------------------------------------------------- compliance calendar (typical statutory dates)
CAL_RULES = {
    "gst_monthly": {"en": "GST: GSTR-1 (11th) and GSTR-3B (20th) every month", "hi": "GST: हर महीने GSTR-1 (11 तारीख़) और GSTR-3B (20 तारीख़)", "source": "gst"},
    "gst_qrmp": {"en": "GST QRMP: GSTR-3B by the 22nd or 24th after each quarter (depends on state)", "hi": "GST QRMP: हर तिमाही के बाद 22 या 24 तारीख़ तक GSTR-3B (राज्य पर निर्भर)", "source": "gst"},
    "itr": {"en": "Income tax return (no audit): 31 July", "hi": "आयकर रिटर्न (बिना ऑडिट): 31 जुलाई", "source": "incometax"},
    "advance_tax": {"en": "Advance tax: 15 June, 15 September, 15 December, 15 March", "hi": "अग्रिम कर: 15 जून, 15 सितंबर, 15 दिसंबर, 15 मार्च", "source": "incometax"},
    "tds": {"en": "TDS returns: 31 July, 31 October, 31 January, 31 May", "hi": "TDS रिटर्न: 31 जुलाई, 31 अक्टूबर, 31 जनवरी, 31 मई", "source": "incometax"},
    "fssai_renewal": {"en": "FSSAI renewal: reminder 30 days before your expiry date", "hi": "FSSAI नवीनीकरण: समाप्ति से 30 दिन पहले याद", "source": "fssai"},
}


def calendar(items: list[str], today, fssai_expiry=None, months: int = 12) -> tuple[list[dict], DecisionRecord]:
    from datetime import date, timedelta

    def add_months(d, n):
        y, m = divmod(d.month - 1 + n, 12)
        return date(d.year + y, m + 1, 1)

    events = []
    start = date(today.year, today.month, 1)
    for i in range(months + 1):
        mo = add_months(start, i)
        if "gst_monthly" in items:
            events.append((date(mo.year, mo.month, 11), "GSTR-1", "gst_monthly"))
            events.append((date(mo.year, mo.month, 20), "GSTR-3B", "gst_monthly"))
        if "gst_qrmp" in items and mo.month in (1, 4, 7, 10):
            events.append((date(mo.year, mo.month, 22), "GSTR-3B (QRMP)", "gst_qrmp"))
        if "itr" in items and mo.month == 7:
            events.append((date(mo.year, 7, 31), "ITR", "itr"))
        if "advance_tax" in items and mo.month in (6, 9, 12, 3):
            events.append((date(mo.year, mo.month, 15), "Advance tax", "advance_tax"))
        if "tds" in items and mo.month in (7, 10, 1, 5):
            day = 31
            events.append((date(mo.year, mo.month, day), "TDS return", "tds"))
    if "fssai_renewal" in items and fssai_expiry:
        events.append((fssai_expiry - timedelta(days=30), "FSSAI renewal", "fssai_renewal"))
    horizon = add_months(start, months + 1)
    out = sorted({(d, title, rule) for d, title, rule in events if today <= d < horizon})
    rows = [{"date": d.isoformat(), "title": title, "rule": rule, "rule_en": CAL_RULES[rule]["en"], "rule_hi": CAL_RULES[rule]["hi"],
             "source": SOURCES[CAL_RULES[rule]["source"]]} for d, title, rule in out]
    rec = DecisionRecord(
        agent="compliance_calendar", decision=f"{len(rows)} deadlines in the next {months} months", inputs_used=[f"obligations: {', '.join(items) or 'none'}"],
        rule_or_method="calendar_rules_v1: typical statutory due dates",
        explanation_en="These are the usual due dates. The government often extends them, so check the portal before filing.",
        explanation_hi="ये सामान्य नियत तारीख़ें हैं। सरकार अक्सर इन्हें बढ़ाती है, इसलिए फ़ाइल करने से पहले पोर्टल देखें।",
        explanation_mr="या नेहमीच्या देय तारखा आहेत. सरकार अनेकदा त्या वाढवते, म्हणून भरण्यापूर्वी पोर्टल तपासा.",
        confidence=0.8, sources=list({CAL_RULES[r]["source"]: SOURCES[CAL_RULES[r]["source"]] for r in items if r in CAL_RULES}.values()))
    return rows, rec
