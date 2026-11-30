"""Detailed online-store policy document (deterministic template, India).

Every section carries the law it is meant to satisfy so the user can see *why* a clause exists (XAI).
Anything only the user can know is left as a [placeholder] — Hetu never invents business or personal details.
This is a drafting aid, not legal advice; the document says so.
"""

SOURCES = [
    {"title": "Consumer Protection Act, 2019", "url": "https://consumeraffairs.nic.in"},
    {"title": "Consumer Protection (E-Commerce) Rules, 2020", "url": "https://consumeraffairs.nic.in"},
    {"title": "Digital Personal Data Protection Act, 2023 & DPDP Rules, 2025", "url": "https://www.meity.gov.in"},
    {"title": "Information Technology Act, 2000 (s.43A) & SPDI Rules, 2011", "url": "https://www.meity.gov.in"},
    {"title": "Legal Metrology (Packaged Commodities) Rules, 2011", "url": "https://consumeraffairs.nic.in"},
    {"title": "CGST Act, 2017 (tax invoice)", "url": "https://www.gst.gov.in"},
    {"title": "National Consumer Helpline", "url": "https://consumerhelpline.gov.in"},
    {"title": "e-Daakhil (online consumer complaints)", "url": "https://edaakhil.nic.in"},
]

# What the law expects an online seller to do. (requirement, law, how this document / the user meets it)
CHECKLIST = [
    ("Show your legal name, full address, customer-care contact and grievance officer on the website",
     "Consumer Protection (E-Commerce) Rules, 2020", "Section 1 and 10 — fill the [placeholders]"),
    ("Appoint a grievance officer; acknowledge complaints in 48 hours and resolve within one month",
     "Consumer Protection (E-Commerce) Rules, 2020", "Section 10"),
    ("Publish return, refund, exchange, warranty, delivery and payment terms before purchase",
     "Consumer Protection (E-Commerce) Rules, 2020", "Sections 2–7"),
    ("Do not refuse to take back defective, deficient, spurious or late goods, or to refund for them",
     "Consumer Protection (E-Commerce) Rules, 2020", "Section 3"),
    ("No cancellation charges unless you bear similar charges when you cancel",
     "Consumer Protection (E-Commerce) Rules, 2020", "Section 4"),
    ("Take explicit consent for purchases — no pre-ticked boxes; show total price with breakdown",
     "Consumer Protection (E-Commerce) Rules, 2020", "Section 7 — set up your checkout this way"),
    ("Show MRP, net quantity, manufacturer/packer, country of origin and consumer-care details for packaged goods",
     "Legal Metrology (Packaged Commodities) Rules, 2011", "Section 7 — add to every product page"),
    ("No fake reviews; do not misrepresent products",
     "Consumer Protection Act, 2019 & E-Commerce Rules, 2020", "Section 8"),
    ("Issue a GST tax invoice for each sale (if GST-registered)", "CGST Act, 2017", "Section 6"),
    ("Privacy notice: what data, why, user rights, how to complain; collect only what is needed; protect it",
     "DPDP Act, 2023 & DPDP Rules, 2025 (phased); IT Act s.43A", "Section 9"),
    ("Tell customers they can approach the National Consumer Helpline (1915) and the Consumer Commission",
     "Consumer Protection Act, 2019", "Section 10"),
]


def build(store: str, return_days: int = 7, refund_days: int = 7) -> dict:
    s = store
    sections = [
        ("1. About us and contact details", "Consumer Protection (E-Commerce) Rules, 2020", [
            f"This website is operated by [Legal business name] (\"{s}\", \"we\", \"us\"), a [Proprietorship / Partnership / LLP / "
            "Private Limited Company] registered in India.",
            "Registered address: [Full address with PIN code].",
            "Customer care: [Email] | [Phone] | [Working hours, e.g. Mon–Sat, 10am–6pm].",
            "GSTIN: [GSTIN, if registered]. Udyam registration: [Udyam number, if any].",
        ]),
        ("2. Shipping and delivery", "Consumer Protection (E-Commerce) Rules, 2020", [
            "We ship to [All of India / list of states or PIN codes].",
            "Orders are dispatched within [1–3] working days and usually delivered within [3–10] working days depending on location. "
            "The expected delivery date is shown at checkout.",
            "Shipping charges, if any, are shown at checkout before you pay.",
            "If delivery is delayed beyond the promised date, you may cancel the order for a full refund.",
        ]),
        ("3. Returns, replacements and exchanges", "Consumer Protection (E-Commerce) Rules, 2020", [
            f"You may request a return within {return_days} days of delivery.",
            "We will always accept a return, and offer a replacement or full refund, if the item is defective, damaged, "
            "deficient, spurious, not as described, or delivered late. This right cannot be waived.",
            "For other returns (e.g. change of mind), the item must be unused, with tags and original packaging. "
            "[List any non-returnable items, e.g. perishables, innerwear, customised items — and say why.]",
            "To request a return, write to [Email] or call [Phone] with your order number and photos of the item. "
            "We will arrange pickup or share the return address within [2] working days.",
        ]),
        ("4. Cancellations", "Consumer Protection (E-Commerce) Rules, 2020", [
            "You can cancel an order free of charge before it is dispatched.",
            "We do not charge cancellation fees unless we would bear a similar charge if we cancelled your order.",
            "If we cancel your order (for example, item out of stock), we will refund the full amount.",
        ]),
        ("5. Refunds", "Consumer Protection (E-Commerce) Rules, 2020", [
            f"Approved refunds are processed within {refund_days} working days of receiving the returned item "
            "(or of cancellation, if the order was not shipped).",
            "Refunds go to the original payment method. For cash on delivery, we refund by bank transfer or UPI to an account you provide.",
            "Your bank or payment provider may take a few extra days to show the credit.",
        ]),
        ("6. Payments, pricing and invoices", "Consumer Protection (E-Commerce) Rules, 2020; CGST Act, 2017", [
            "We accept [UPI / cards / net banking / cash on delivery] through [Payment gateway name], an RBI-regulated payment provider. "
            "We do not store your card details.",
            "All prices are in Indian Rupees and include applicable taxes unless stated otherwise. "
            "The total price, with a breakdown of item price, shipping and any other charges, is shown before you pay.",
            "A GST tax invoice is issued with every order [if GST-registered].",
        ]),
        ("7. Product information", "Legal Metrology (Packaged Commodities) Rules, 2011; E-Commerce Rules, 2020", [
            "Each product page shows: name and description, MRP, net quantity, name and address of the manufacturer/packer/importer, "
            "country of origin, best-before/expiry date where relevant, and consumer-care contact.",
            "Product photos are representative; colours may vary slightly by screen.",
            "Warranty or guarantee, if any, is stated on the product page along with how to claim it.",
        ]),
        ("8. Reviews and fair practices", "Consumer Protection Act, 2019; E-Commerce Rules, 2020", [
            "We do not post fake reviews or pay for positive reviews, and we do not hide genuine negative reviews.",
            "We do not misrepresent products or use misleading discounts.",
        ]),
        ("9. Privacy policy", "Digital Personal Data Protection Act, 2023 & DPDP Rules, 2025; IT Act, 2000 s.43A", [
            "What we collect: your name, delivery address, phone number and email, and order history. "
            "Payments are handled by our payment provider; we do not receive your full card details.",
            "Why: only to process and deliver your order, provide customer support, issue invoices and meet legal obligations. "
            "We will ask for separate consent before sending marketing messages; you can withdraw consent at any time.",
            "Sharing: only with service providers who help fulfil your order (courier, payment provider, hosting), under contract, "
            "and with authorities when required by law. We do not sell your personal data.",
            "Retention: we keep order records for as long as tax and accounting laws require [typically 8 years for GST records], "
            "and delete other data when it is no longer needed.",
            "Security: we use reasonable security safeguards to protect your data. If a breach affects you, we will inform you "
            "and the Data Protection Board as required by law.",
            "Your rights: you can ask to access, correct or erase your data, withdraw consent, and nominate someone to exercise "
            "your rights. Write to [Privacy contact email]. We respond within [30] days.",
            "If you are not satisfied with our response, you may complain to the Data Protection Board of India.",
        ]),
        ("10. Grievance redressal", "Consumer Protection (E-Commerce) Rules, 2020; Consumer Protection Act, 2019", [
            "Grievance Officer: [Name], [Designation]. Email: [Email]. Phone: [Phone]. Address: [Address].",
            "We acknowledge every complaint within 48 hours and resolve it within one month of receiving it.",
            "You can also contact the National Consumer Helpline: call 1915 or visit consumerhelpline.gov.in, "
            "or file a complaint with the Consumer Commission online at edaakhil.nic.in.",
        ]),
        ("11. Governing law", "", [
            "These policies are governed by the laws of India. Courts at [City, State] have jurisdiction, "
            "without limiting your right to approach a Consumer Commission.",
            "Last updated: [Date]. We will post any changes on this page.",
        ]),
    ]
    return {
        "title": f"{s} — Store Policies",
        "disclaimer": "Draft prepared by Hetu from a template based on Indian consumer and data-protection law. "
                      "It is not legal advice. Fill every [placeholder], adjust the terms to your business, "
                      "and have it reviewed by a lawyer or CA before publishing.",
        "sections": [{"heading": h, "law": law, "paras": p} for h, law, p in sections],
        "checklist": [{"requirement": r, "law": law, "where": w} for r, law, w in CHECKLIST],
        "sources": SOURCES,
    }


# ------------------------------------------------------------------ shop terms & conditions (physical / hybrid businesses)
SHOP_SOURCES = [
    {"title": "Consumer Protection Act, 2019 (unfair trade practices, consumer rights)", "url": "https://consumeraffairs.nic.in"},
    {"title": "Legal Metrology (Packaged Commodities) Rules, 2011 (MRP display, no sale above MRP)", "url": "https://consumeraffairs.nic.in"},
    {"title": "CCPA guidelines on service charge in hotels and restaurants, 2022", "url": "https://consumeraffairs.nic.in"},
    {"title": "FSSAI — display of licence / registration at premises", "url": "https://foscos.fssai.gov.in"},
    {"title": "Drugs and Cosmetics Rules, 1945 (prescription medicines)", "url": "https://cdsco.gov.in"},
    {"title": "Digital Personal Data Protection Act, 2023", "url": "https://www.meity.gov.in"},
    {"title": "National Consumer Helpline (1915)", "url": "https://consumerhelpline.gov.in"},
]
SHOP_EXTRA = {
    "food_outlet": [("Food, hygiene and service charge", "FSSAI; CCPA guidelines 2022", [
        "Our FSSAI registration / licence number is [FSSAI number] and is displayed at the counter.",
        "Please tell us about allergies (nuts, dairy, gluten) before ordering. Dishes marked with a green dot are vegetarian.",
        "We do not add a service charge to your bill. Tips are voluntary.",
        "Packaged food is sold at or below MRP. Fresh food is best eaten within [2] hours of packing."])],
    "books": [("Special orders", "", [
        "Books not in stock can be ordered with an advance of [20]%. We tell you the expected date when you order.",
        "Special-order books are not returnable unless they are damaged, defective or the wrong edition."])],
    "pharmacy": [("Medicines", "Drugs and Cosmetics Rules, 1945", [
        "Prescription medicines are sold only against a valid prescription from a registered medical practitioner.",
        "Medicines are not taken back once sold, except when they are damaged, expired, or not what you were given a bill for.",
        "A registered pharmacist is available during opening hours: [Name, registration number]."])],
    "repair": [("Repairs", "Consumer Protection Act, 2019", [
        "Every device gets a job card noting its condition, the problem and our estimate. We start work only after you approve the estimate.",
        "If we find more work is needed, we call you for approval before doing it.",
        "Repairs carry a [30]-day warranty on the work done and the part replaced, unless the device is physically or water damaged again.",
        "Please collect your device within [30] days of our 'ready' message; we will remind you before taking any further step."])],
    "tailoring": [("Stitching orders", "", [
        "We note your measurements, design and delivery date on the order slip. Please check them before you leave.",
        "Free alterations within [7] days of delivery if the fit differs from the measurements taken.",
        "An advance of [50]% is taken on stitching orders. Unclaimed orders are kept for [60] days."])],
    "salon": [("Services", "", [
        "Please tell us about skin or hair allergies. We do a patch test before colour and chemical treatments.",
        "Appointments are held for [15] minutes. Cancel at least [2] hours ahead so we can serve others.",
        "Tools are sterilised after every client."])],
    "electronics": [("Warranty", "Consumer Protection Act, 2019", [
        "Products carry the manufacturer's warranty; keep the bill and warranty card. We help you reach the brand's service centre.",
        "Defective products found at the counter or within [7] days are replaced as per the brand's policy."])],
}


def build_shop_terms(store: str, category: str, label: str, exchange_days: int = 7) -> dict:
    s = (store or "[Your shop name]").strip()[:60]
    sections = [
        ("1. Prices and bills", "Legal Metrology (Packaged Commodities) Rules, 2011; CGST Act, 2017", [
            "All prices include taxes. Packaged goods are never sold above their printed MRP.",
            "You get a bill for every purchase" + (" (a GST tax invoice when we are GST-registered)" if category != "books" else "") + ". Please keep it for exchanges and warranty."]),
        ("2. Payments", "", [
            "We accept cash, UPI and [cards]. We do not add any extra charge for paying by UPI.",
            "Please check your change and the UPI confirmation before leaving the counter."]),
        ("3. Exchange and returns", "Consumer Protection Act, 2019", [
            f"Unused items with the bill and original packaging can be exchanged within {exchange_days} days. [List any items that cannot be exchanged.]",
            "Defective, damaged or wrongly supplied items are always replaced or refunded — this right cannot be removed by any notice. "
            "Signs like 'goods once sold will not be taken back' do not apply to defective goods.",
            "Refunds are made the same way you paid, within [7] days."]),
    ]
    for h, law, p in SHOP_EXTRA.get(category, []):
        sections.append((f"{len(sections) + 1}. {h}", law, p))
    sections += [
        (f"{len(sections) + 1}. Your information", "Digital Personal Data Protection Act, 2023", [
            "We ask for your phone number only for bills, order updates or offers you agree to. We never sell it.",
            "CCTV operates in the shop for security only; recordings are kept for [30] days and then deleted."]),
        (f"{len(sections) + 2}. Complaints", "Consumer Protection Act, 2019", [
            "Speak to us first: [Owner name], [Phone], [Email]. We reply within 2 working days.",
            "You can also call the National Consumer Helpline on 1915 or visit consumerhelpline.gov.in."]),
    ]
    display = [("Shop & Establishment / trade licence certificate", "State Shops & Establishments Act; municipal rules", "Display near the entrance"),
               ("Prices on every item (MRP on packaged goods)", "Legal Metrology Rules, 2011", "Price tags / shelf labels"),
               ("These terms (exchange and refund)", "Consumer Protection Act, 2019", "Print and display at the counter")]
    if category == "food_outlet":
        display.append(("FSSAI licence / registration number", "FSSAI", "Display at the counter and on the menu"))
    if category == "pharmacy":
        display.append(("Drug licence and pharmacist registration", "Drugs and Cosmetics Rules, 1945", "Display in the shop"))
    if category == "grocery":
        display.append(("Weighing scale verification stamp", "Legal Metrology Act, 2009", "Keep the scale's verification certificate current"))
    return {
        "title": f"{s} — Shop Terms and Conditions",
        "disclaimer": f"Draft prepared by Hetu for a {label.lower()} from consumer-law basics. Not legal advice — fill the [placeholders] "
                      "and adjust to your shop before displaying it.",
        "sections": [{"heading": h, "law": law, "paras": p} for h, law, p in sections],
        "checklist": [{"requirement": r, "law": law, "where": w} for r, law, w in display],
        "sources": SHOP_SOURCES,
    }
