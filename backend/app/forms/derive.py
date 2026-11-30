"""Fields Hetu fills itself from what it already knows — so the user types only what only they know.

Every derived value:
  - comes from an inspectable rule over the business profile, the registration rules, the plan or the vault;
  - is stored in the vault with provenance method "derived", the rule text, and a confidence;
  - below the confidence threshold it is shown as "please confirm" (XAI principle: never guess silently).
Codes are from official classifications (NIC 2008, GST HSN/SAC, FSSAI kinds of business / food categories);
5-digit NIC codes are given only where the mapping is unambiguous — otherwise the 4-digit class.
"""
from ..rules import composer

# business category -> (NIC 2008 code + description, Udyam major activity, GST nature of business, HSN/SAC + description)
CODES = {
    "books": ("47610 - Retail sale of books, newspapers and stationery in specialised stores", "Trading", "Retail Business", "4901 - Printed books, brochures and similar printed matter"),
    "stationery": ("47610 - Retail sale of books, newspapers and stationery in specialised stores", "Trading", "Retail Business", "4820 - Registers, notebooks, diaries and similar stationery"),
    "clothing": ("47711 - Retail sale of readymade garments, hosiery and clothing accessories", "Trading", "Retail Business", "6204 - Women's suits, dresses, skirts and trousers (not knitted)"),
    "grocery": ("47110 - Retail sale in non-specialised stores with food, beverages or tobacco predominating", "Trading", "Retail Business", "1006 - Rice (add your other top items: pulses 0713, spices 0910, edible oil 1508)"),
    "electronics": ("4741 - Retail sale of computers, peripherals, software and telecommunication equipment", "Trading", "Retail Business", "8517 - Telephone sets, including mobile phones"),
    "pharmacy": ("47721 - Retail sale of pharmaceutical and medical goods", "Trading", "Retail Business", "3004 - Medicaments in measured doses or packed for retail sale"),
    "general_retail": ("47190 - Other retail sale in non-specialised stores", "Trading", "Retail Business", "Choose the HSN of your top-selling item"),
    "food_outlet": ("56103 - Cafeterias, fast-food restaurants and other food preparation in market stalls", "Services", "Supplier of services", "9963 - Accommodation, food and beverage services (SAC 996331 for restaurants)"),
    "repair": ("95120 - Repair of communication equipment", "Services", "Supplier of services", "9987 - Maintenance, repair and installation services"),
    "tailoring": ("1410 - Manufacture of wearing apparel, except fur apparel", "Manufacturing", "Supplier of services", "9988 - Manufacturing services on physical inputs owned by others"),
    "salon": ("96020 - Hairdressing and other beauty treatment", "Services", "Supplier of services", "9997 - Other services (SAC 999721 hairdressing and barbers' services)"),
    "coaching": ("8549 - Other education not elsewhere classified (coaching and tuition)", "Services", "Supplier of services", "9992 - Education services"),
    "handmade": ("3290 - Other manufacturing not elsewhere classified", "Manufacturing", "Factory / Manufacturing", "3406 - Candles, tapers and the like (use 3401 for soap)"),
    "poultry": ("0146 - Raising of poultry", "Manufacturing", "Factory / Manufacturing", "0105 - Live poultry (eggs: 0407)"),
    "dairy": ("0141 - Raising of cattle and buffaloes", "Manufacturing", "Factory / Manufacturing", "0401 - Milk and cream, not concentrated"),
}
CURATED = {"dairy": "dairy", "food": "food_outlet", "ecommerce": "general_retail", "creator": None,
           "kirana": "grocery", "tailoring": "tailoring", "salon": "salon", "repair": "repair", "coaching": "coaching"}
# FSSAI kind of business (FoSCoS wording, eligibility list updated 01.04.2026) and food category
FSSAI = {
    "food_outlet": ("Petty Retailer of snacks/tea shops", "16 - Prepared foods"),
    "grocery": ("Retailer", "100 - Standardised Food Product (as sold, multiple categories)"),
    "dairy": ("Dairy units (Petty Milkman / Milk Vendor)", "01 - Dairy products and analogues"),
    "poultry": ("Retailer", "10 - Eggs and egg products"),
}
UDYAM_ORG = {"Proprietorship": "Proprietary", "Partnership": "Partnership Firm", "Registered Partnership": "Partnership Firm",
             "LLP": "Limited Liability Partnership", "Private Limited Company": "Private Limited Company", "One Person Company": "Private Limited Company"}
GST_CONST = {"Proprietorship": "Proprietorship", "Partnership": "Partnership", "Registered Partnership": "Partnership",
             "LLP": "Limited Liability Partnership", "Private Limited Company": "Private Limited Company", "One Person Company": "Private Limited Company"}

CHOICES = {
    "org_type": ["Proprietary", "Hindu Undivided Family", "Partnership Firm", "Co-Operative", "Private Limited Company", "Public Limited Company",
                 "Self Help Group", "Limited Liability Partnership", "Society", "Trust", "Others"],
    "constitution": ["Proprietorship", "Partnership", "Hindu Undivided Family", "Private Limited Company", "Public Limited Company",
                     "Society/Club/Trust/Association of Persons", "Limited Liability Partnership", "Others"],
    "major_activity": ["Manufacturing", "Services", "Trading"],
    "has_gstin": ["Yes", "No", "Exempted"],
    "itr_filed": ["Yes", "No"],
    "prev_registration": ["Not having", "EM-II", "Previous UAM"],
    "gst_reason": ["Crossing the threshold", "Inter-State supply", "Taxable person supplying through e-Commerce portal", "Voluntary Basis", "Others"],
    "composition": ["Yes", "No"],
    "premises_nature": ["Own", "Leased", "Rented", "Consent", "Shared", "Others"],
    "business_nature": ["Factory / Manufacturing", "Wholesale Business", "Retail Business", "Warehouse/Depot", "Supplier of services",
                        "Office/Sale Office", "Works Contract", "Export", "Import", "Others"],
    "fssai_type": ["Registration (Form A)", "State Licence (Form B)", "Central Licence (Form B)"],
    "fssai_years": ["1", "2", "3", "4", "5"],
}


def _category(venture, profile):
    if profile:
        return profile.get("category")
    return CURATED.get(venture)


def derive(form_id: str, venture: str, profile: dict | None, regs: list[dict], plan: dict | None, kit_mid: dict | None,
           answers: dict, vault_get) -> list[tuple]:
    """Returns (field, value, confidence, rule_en) for every field Hetu can work out for this form."""
    cat = _category(venture, profile)
    out = []
    add = lambda f, v, c, r: out.append((f, str(v), c, r)) if v not in (None, "") else None  # noqa: E731
    reg = {r["id"]: r for r in regs}
    entity = vault_get("entity_type")
    code = CODES.get(cat or "")
    if code:
        add("nic_code", code[0], 0.8, f"NIC 2008 code for a {((profile or {}).get('label') or cat).lower()} (Hetu's mapping — confirm it matches your main activity)")
        add("major_activity", code[1], 0.9, "Udyam major activity for this kind of business (retail and wholesale trade are 'Trading')")
        add("business_nature", code[2], 0.9, "GST REG-01 item 16(d): nature of activity at the premises, from your business type")
        add("hsn_code", code[3], 0.75, "Main goods/services code from your business type — add your other top items on the portal")
        if not vault_get("activity"):
            add("activity", code[0].split(" - ", 1)[1], 0.85, "Main activity described as in the NIC code")
    if (profile or {}).get("state") and not vault_get("state"):
        add("state", profile["state"], 0.95, "The state you gave in your business profile")
    add("org_type", UDYAM_ORG.get(entity, "Proprietary"), 0.9 if entity else 0.8,
        "From your type of business entity" if entity else "No company or firm mentioned → single-owner Proprietary concern")
    add("constitution", GST_CONST.get(entity, "Proprietorship"), 0.9 if entity else 0.8,
        "From your type of business entity" if entity else "No company or firm mentioned → Proprietorship")
    g = reg.get("gst")
    if g:
        add("has_gstin", "Exempted" if g["status"] == "not_needed" else "No", 0.85,
            "GST registration not needed for your supplies (registration rules)" if g["status"] == "not_needed" else "New business: GSTIN not obtained yet")
        rule = g.get("rule", "")
        reason = "Taxable person supplying through e-Commerce portal" if "s24" in rule else "Crossing the threshold" if g["status"] == "required" else "Voluntary Basis"
        add("gst_reason", reason, 0.85, f"From the GST registration rule that applies to you ({rule.split(':')[0]})")
    else:
        add("has_gstin", "No", 0.7, "New business: GSTIN not obtained yet")
    online = (profile or {}).get("channel") in ("online", "both") or venture == "ecommerce"
    small = (profile or {}).get("turnover", "lt20") != "gt40"
    add("composition", "No", 0.6 if (small and not online) else 0.85,
        "E-commerce sellers of goods cannot opt for composition" if online else
        "Composition (flat low tax, no input credit) may suit a small shop — default No; decide with your CA")
    add("prev_registration", "Not having", 0.85, "New business: no earlier EM-II or UAM registration")
    add("itr_filed", "No", 0.5, "A new business has usually not filed a return yet — confirm for your PAN")
    loc = answers.get("location")
    add("premises_nature", "Rented" if loc in ("ready", "identified") else "Own", 0.6,
        "You said a rented place is finalised/shortlisted" if loc in ("ready", "identified") else "No rented place mentioned — assumed own premises")
    if vault_get("district") and not vault_get("dic"):
        add("dic", f"{vault_get('district')} DIC", 0.75, "District Industries Centre of the district in your address")
    if not vault_get("turnover"):
        if plan and plan.get("revenue"):
            add("turnover", round(plan["revenue"] * 12), 0.7, "Expected yearly sales = monthly sales from your business plan × 12")
        elif profile:
            add("turnover", {"lt20": 1500000, "20-40": 3000000, "gt40": 6000000}[profile.get("turnover", "lt20")], 0.55,
                "Middle of the yearly sales band you chose")
    if not vault_get("investment") and kit_mid:
        inv = sum(v for k, v in kit_mid.items() if k in ("equipment", "fitout", "tech"))
        add("investment", inv, 0.65, "Plant, machinery and equipment = fit-out + equipment + billing tech from your starter kit (excludes stock)")
    if form_id == "fssai" or cat in FSSAI:
        kind, fcat = FSSAI.get(cat or "", ("Retailer", "Choose from the FSSAI food categories list"))
        add("fssai_kind", kind, 0.8, "FoSCoS kind of business that matches your business type (FSSAI eligibility list, 01.04.2026)")
        add("food_category", fcat, 0.7, "FSSAI food category for your main products")
        to = vault_get("turnover") or next((v for f, v, _c, _r in out if f == "turnover"), None)
        t = int(to) if to and str(to).isdigit() else 0
        if (profile or {}).get("channel") == "online" and cat == "food_outlet":
            add("fssai_type", "Central Licence (Form B)", 0.75, "FSSAI: an online-only (e-commerce) food business needs a Central Licence whatever the turnover")
        elif online and cat == "food_outlet":
            add("fssai_type", "Registration (Form A)" if t <= 15000000 else "State Licence (Form B)", 0.6,
                "Shop with delivery: listing on delivery apps keeps your kind of business; if you sell through your OWN e-commerce site, a Central Licence may apply — confirm")
        else:
            add("fssai_type", "Registration (Form A)" if t <= 15000000 else "State Licence (Form B)", 0.85,
                "FSSAI: turnover up to ₹1.5 crore → basic registration (₹100/year); above → State licence")
        add("fssai_products", {"food_outlet": "Freshly prepared snacks, meals and beverages", "grocery": "Packaged food, staples and beverages (retail)",
                                "dairy": "Raw milk", "poultry": "Eggs and live poultry"}.get(cat or "", "Food products sold (describe your top items)"),
            0.7, "Main food products for your business type — edit to list your actual items")
        add("fssai_years", "1", 0.8, "One year (₹100). You can choose up to 5 years on the portal")
    return out
