"""Declarative form specs: which vault field goes into which form control.

The form agent works from these specs, so every filled value is traceable to (vault field -> selector).
Values are referenced by token ({{PAN}}); the executor resolves them locally at typing time.
"""
from .. import config

FORMS = {
    "udyam": {
        "title_en": "Udyam Registration (MSME)", "title_hi": "उद्यम पंजीकरण (MSME)",
        "purpose": "form_udyam", "path": "/sandbox/udyam.html",
        "fields": [
            {'field': 'aadhaar', 'selector': '#aadhaarNo', 'kind': 'text', 'item': '1', 'label_en': 'Aadhaar number', 'label_hi': 'आधार संख्या', 'required': True},
            {'field': 'name', 'selector': '#nameAsPerAadhaar', 'kind': 'text', 'item': '2', 'label_en': 'Name of entrepreneur (as per Aadhaar)', 'label_hi': 'उद्यमी का नाम (आधार के अनुसार)', 'required': True},
            {'field': 'org_type', 'selector': '#orgType', 'kind': 'select', 'item': '3', 'label_en': 'Type of organisation', 'label_hi': 'संगठन का प्रकार', 'required': True},
            {'field': 'pan', 'selector': '#panNo', 'kind': 'text', 'item': '4', 'label_en': 'PAN', 'label_hi': 'पैन', 'required': True},
            {'field': 'itr_filed', 'selector': '#itrFiled', 'kind': 'select', 'item': '4.1', 'label_en': 'Have you filed the ITR for the previous year?', 'label_hi': 'क्या पिछले वर्ष का ITR भरा है?', 'required': True},
            {'field': 'has_gstin', 'selector': '#hasGstin', 'kind': 'select', 'item': '4.2', 'label_en': 'Do you have a GSTIN?', 'label_hi': 'क्या आपके पास GSTIN है?', 'required': True},
            {'field': 'mobile', 'selector': '#mobile', 'kind': 'text', 'item': '5', 'label_en': 'Mobile number', 'label_hi': 'मोबाइल नंबर', 'required': True},
            {'field': 'email', 'selector': '#email', 'kind': 'text', 'item': '6', 'label_en': 'Email', 'label_hi': 'ईमेल', 'required': True},
            {'field': 'social_category', 'selector': '#socialCategory', 'kind': 'select', 'item': '7', 'label_en': 'Social category', 'label_hi': 'सामाजिक वर्ग', 'required': True},
            {'field': 'gender', 'selector': "input[name='gender']", 'kind': 'radio', 'item': '8', 'label_en': 'Gender', 'label_hi': 'लिंग', 'required': True},
            {'field': 'enterprise_name', 'selector': '#enterpriseName', 'kind': 'text', 'item': '10', 'label_en': 'Name of enterprise', 'label_hi': 'उद्यम का नाम', 'required': True},
            {'constant': 'Yes', 'selector': '#plantSame', 'kind': 'select', 'item': '11', 'label_en': 'Location of plant/unit same as official address?', 'label_hi': 'क्या प्लांट/इकाई का स्थान आधिकारिक पते जैसा है?', 'rule_en': 'One shop/unit at the official address', 'rule_hi': 'एक ही दुकान/इकाई आधिकारिक पते पर', 'required': True},
            {'field': 'address_line', 'selector': '#address', 'kind': 'text', 'item': '12', 'label_en': 'Official address of enterprise', 'label_hi': 'उद्यम का आधिकारिक पता', 'required': True},
            {'field': 'district', 'selector': '#district', 'kind': 'text', 'item': '12', 'label_en': 'District', 'label_hi': 'ज़िला', 'required': True},
            {'field': 'state', 'selector': '#state', 'kind': 'select', 'item': '12', 'label_en': 'State', 'label_hi': 'राज्य', 'required': True},
            {'field': 'pincode', 'selector': '#pincode', 'kind': 'text', 'item': '12', 'label_en': 'PIN code', 'label_hi': 'पिनकोड', 'required': True},
            {'field': 'start_date', 'selector': '#commenceDate', 'kind': 'date', 'item': '13', 'label_en': 'Date of incorporation / commencement', 'label_hi': 'स्थापना / शुरू होने की तारीख', 'required': True},
            {'field': 'prev_registration', 'selector': '#prevReg', 'kind': 'select', 'item': '14', 'label_en': 'Previous registration details', 'label_hi': 'पिछले पंजीकरण का विवरण', 'required': True},
            {'field': 'ifsc', 'selector': '#ifsc', 'kind': 'text', 'item': '15', 'label_en': 'Bank IFS code', 'label_hi': 'बैंक IFSC', 'required': True},
            {'field': 'account_number', 'selector': '#accountNo', 'kind': 'text', 'item': '15', 'label_en': 'Bank account number', 'label_hi': 'बैंक खाता संख्या', 'required': True},
            {'field': 'major_activity', 'selector': '#majorActivity', 'kind': 'select', 'item': '16', 'label_en': 'Major activity of unit', 'label_hi': 'इकाई की मुख्य गतिविधि', 'required': True},
            {'field': 'nic_code', 'selector': '#nicCode', 'kind': 'text', 'item': '17', 'label_en': 'NIC code (National Industrial Classification 2008)', 'label_hi': 'NIC कोड (राष्ट्रीय औद्योगिक वर्गीकरण 2008)', 'required': True},
            {'field': 'activity', 'selector': '#activity', 'kind': 'text', 'item': '17', 'label_en': 'Description of main activity', 'label_hi': 'मुख्य गतिविधि का विवरण', 'required': True},
            {'field': 'employees', 'selector': '#employees', 'kind': 'text', 'item': '18', 'label_en': 'Number of persons employed', 'label_hi': 'कार्यरत व्यक्तियों की संख्या', 'required': True},
            {'field': 'investment', 'selector': '#investment', 'kind': 'text', 'item': '19', 'label_en': 'Investment in plant & machinery / equipment (₹, written-down value)', 'label_hi': 'संयंत्र व मशीनरी / उपकरण में निवेश (₹)', 'required': True},
            {'field': 'turnover', 'selector': '#turnover', 'kind': 'text', 'item': '20', 'label_en': 'Turnover (₹)', 'label_hi': 'टर्नओवर (₹)', 'required': True},
            {'field': 'dic', 'selector': '#dic', 'kind': 'text', 'item': '22', 'label_en': 'District Industries Centre (DIC)', 'label_hi': 'ज़िला उद्योग केंद्र (DIC)', 'required': True},
        ],
        "portal": "https://udyamregistration.gov.in", "otp_selector": "#otp", "submit_selector": "#submitBtn", "ack_selector": "#ackNumber",
    },
    "gst": {
        "title_en": "GST Registration (REG-01)", "title_hi": "GST पंजीकरण (REG-01)",
        "purpose": "form_gst", "path": "/sandbox/gst.html",
        "fields": [
            {'field': 'state', 'selector': '#state', 'kind': 'select', 'item': 'A', 'label_en': 'State / UT', 'label_hi': 'राज्य / केंद्र शासित प्रदेश', 'required': True},
            {'field': 'name', 'selector': '#legalName', 'kind': 'text', 'item': 'A(i)', 'label_en': 'Legal name of the business (as per PAN)', 'label_hi': 'व्यवसाय का कानूनी नाम (पैन के अनुसार)', 'required': True},
            {'field': 'pan', 'selector': '#pan', 'kind': 'text', 'item': 'A(ii)', 'label_en': 'PAN', 'label_hi': 'पैन', 'required': True},
            {'field': 'email', 'selector': '#email', 'kind': 'text', 'item': 'A(iii)', 'label_en': 'Email address', 'label_hi': 'ईमेल पता', 'required': True},
            {'field': 'mobile', 'selector': '#mobile', 'kind': 'text', 'item': 'A(iv)', 'label_en': 'Mobile number', 'label_hi': 'मोबाइल नंबर', 'required': True},
            {'field': 'enterprise_name', 'selector': '#tradeName', 'kind': 'text', 'item': '1', 'label_en': 'Trade name', 'label_hi': 'व्यापारिक नाम', 'required': True},
            {'field': 'constitution', 'selector': '#constitution', 'kind': 'select', 'item': '2', 'label_en': 'Constitution of business', 'label_hi': 'व्यवसाय का गठन', 'required': True},
            {'field': 'composition', 'selector': '#composition', 'kind': 'select', 'item': '5', 'label_en': 'Option for composition', 'label_hi': 'कंपोज़िशन का विकल्प', 'required': True},
            {'field': 'start_date', 'selector': '#commenceDate', 'kind': 'date', 'item': '7', 'label_en': 'Date of commencement of business', 'label_hi': 'व्यवसाय शुरू होने की तारीख', 'required': True},
            {'constant': 'No', 'selector': '#casual', 'kind': 'select', 'item': '9', 'label_en': 'Applying as a casual taxable person?', 'label_hi': 'क्या आकस्मिक कर योग्य व्यक्ति के रूप में आवेदन?', 'rule_en': 'A shop at a fixed place is not a casual taxable person', 'rule_hi': 'निश्चित जगह की दुकान आकस्मिक कर योग्य व्यक्ति नहीं है', 'required': True},
            {'constant': 'No', 'selector': '#sez', 'kind': 'select', 'item': '12', 'label_en': 'Applying as an SEZ unit?', 'label_hi': 'क्या SEZ इकाई के रूप में आवेदन?', 'rule_en': 'Not in a Special Economic Zone', 'rule_hi': 'विशेष आर्थिक क्षेत्र में नहीं', 'required': True},
            {'field': 'gst_reason', 'selector': '#reason', 'kind': 'select', 'item': '14', 'label_en': 'Reason to obtain registration', 'label_hi': 'पंजीकरण लेने का कारण', 'required': True},
            {'field': 'address_line', 'selector': '#ppobAddress', 'kind': 'text', 'item': '16(a)', 'label_en': 'Principal place of business — address', 'label_hi': 'व्यवसाय का मुख्य स्थान — पता', 'required': True},
            {'field': 'district', 'selector': '#district', 'kind': 'text', 'item': '16(a)', 'label_en': 'District', 'label_hi': 'ज़िला', 'required': True},
            {'field': 'pincode', 'selector': '#pincode', 'kind': 'text', 'item': '16(a)', 'label_en': 'PIN code', 'label_hi': 'पिनकोड', 'required': True},
            {'field': 'premises_nature', 'selector': '#premises', 'kind': 'select', 'item': '16(c)', 'label_en': 'Nature of premises', 'label_hi': 'परिसर का प्रकार', 'required': True},
            {'field': 'business_nature', 'selector': '#bizNature', 'kind': 'select', 'item': '16(d)', 'label_en': 'Nature of business activity at the premises', 'label_hi': 'परिसर पर व्यावसायिक गतिविधि का प्रकार', 'required': True},
            {'field': 'ifsc', 'selector': '#ifsc', 'kind': 'text', 'item': '17', 'label_en': 'Bank IFSC', 'label_hi': 'बैंक IFSC', 'required': True},
            {'field': 'account_number', 'selector': '#accountNo', 'kind': 'text', 'item': '17', 'label_en': 'Bank account number', 'label_hi': 'बैंक खाता संख्या', 'required': True},
            {'field': 'activity', 'selector': '#activity', 'kind': 'text', 'item': '18/19', 'label_en': 'Description of main goods / services', 'label_hi': 'मुख्य सामान / सेवाओं का विवरण', 'required': True},
            {'field': 'hsn_code', 'selector': '#hsn', 'kind': 'text', 'item': '18/19', 'label_en': 'HSN / SAC code', 'label_hi': 'HSN / SAC कोड', 'required': True},
        ],
        "portal": "https://reg.gst.gov.in/registration/", "otp_selector": "#otp", "submit_selector": "#submitBtn", "ack_selector": "#ackNumber",
    },
    "copyright": {
        "title_en": "Copyright Registration (Form XIV)", "title_hi": "कॉपीराइट पंजीकरण (फ़ॉर्म XIV)",
        "purpose": "form_copyright", "path": "/sandbox/copyright.html",
        "fields": [
            {"field": "name", "selector": "#applicantName", "item": "2", "kind": "text", "label_en": "Name of applicant", "label_hi": "आवेदक का नाम", "required": True},
            {"field": "address_line", "selector": "#applicantAddress", "item": "2", "kind": "text", "label_en": "Address of applicant", "label_hi": "आवेदक का पता", "required": True},
            {"field": "district", "selector": "#district", "item": "2", "kind": "text", "label_en": "District", "label_hi": "ज़िला", "required": True},
            {"field": "state", "selector": "#state", "item": "2", "kind": "select", "label_en": "State", "label_hi": "राज्य", "required": True},
            {"field": "pincode", "selector": "#pincode", "item": "2", "kind": "text", "label_en": "Pincode", "label_hi": "पिनकोड", "required": True},
            {"constant": "Indian", "selector": "#nationality", "item": "2", "kind": "select", "label_en": "Nationality of applicant", "label_hi": "आवेदक की राष्ट्रीयता",
             "rule_en": "Hetu currently supports Indian applicants only", "rule_hi": "हेतु अभी केवल भारतीय आवेदकों के लिए है", "required": True},
            {"field": "mobile", "selector": "#mobile", "item": "2", "kind": "text", "label_en": "Mobile", "label_hi": "मोबाइल", "required": True},
            {"field": "email", "selector": "#email", "item": "2", "kind": "text", "label_en": "Email", "label_hi": "ईमेल", "required": True},
            {"field": "applicant_interest", "selector": "#interest", "item": "3", "kind": "select", "label_en": "Nature of applicant's interest", "label_hi": "आवेदक का हित", "required": True},
            {"field": "work_class", "selector": "#workClass", "item": "4", "kind": "select", "label_en": "Class of work", "label_hi": "काम की श्रेणी", "required": True},
            {"field": "work_title", "selector": "#workTitle", "item": "5", "kind": "text", "label_en": "Title of the work", "label_hi": "काम का शीर्षक", "required": True},
            {"field": "work_language", "selector": "#workLanguage", "item": "6", "kind": "text", "label_en": "Language of the work", "label_hi": "काम की भाषा", "required": True},
            {"field": "name", "selector": "#authorName", "item": "7", "kind": "text", "label_en": "Name of the author", "label_hi": "लेखक का नाम", "required": True},
            {"field": "published", "selector": "input[name='published']", "item": "8", "kind": "radio", "label_en": "Published or unpublished", "label_hi": "प्रकाशित या अप्रकाशित", "required": True},
            {"field": "pub_year", "selector": "#pubYear", "item": "9(a)", "kind": "text", "label_en": "Year of creation or first publication", "label_hi": "बनाने या पहली बार प्रकाशन का वर्ष", "required": True},
        ],
        "portal": "https://copyright.gov.in", "otp_selector": "#otp", "submit_selector": "#submitBtn", "ack_selector": "#ackNumber",
    },
    "fssai": {
        "title_en": "FSSAI Food Business Registration", "title_hi": "FSSAI खाद्य व्यवसाय पंजीकरण",
        "purpose": "form_fssai", "path": "/sandbox/fssai.html",
        "fields": [
            {'field': 'fssai_type', 'selector': '#licType', 'kind': 'select', 'item': '—', 'label_en': 'Registration or licence', 'label_hi': 'पंजीकरण या लाइसेंस', 'required': True},
            {'field': 'name', 'selector': '#applicantName', 'kind': 'text', 'item': '1', 'label_en': 'Name of applicant', 'label_hi': 'आवेदक का नाम', 'required': True},
            {'constant': 'Proprietor', 'selector': '#designation', 'kind': 'select', 'item': '2', 'label_en': 'Designation', 'label_hi': 'पद', 'rule_en': 'Individual owner applying for their own business', 'rule_hi': 'अपने व्यवसाय के लिए आवेदन करने वाला मालिक', 'required': True},
            {'field': 'mobile', 'selector': '#mobile', 'kind': 'text', 'item': '3', 'label_en': 'Mobile', 'label_hi': 'मोबाइल', 'required': True},
            {'field': 'email', 'selector': '#email', 'kind': 'text', 'item': '3', 'label_en': 'Email', 'label_hi': 'ईमेल', 'required': True},
            {'field': 'enterprise_name', 'selector': '#businessName', 'kind': 'text', 'item': '4', 'label_en': 'Name of food business', 'label_hi': 'खाद्य व्यवसाय का नाम', 'required': True},
            {'field': 'address_line', 'selector': '#premises', 'kind': 'text', 'item': '5', 'label_en': 'Address of premises', 'label_hi': 'परिसर का पता', 'required': True},
            {'field': 'district', 'selector': '#district', 'kind': 'text', 'item': '5', 'label_en': 'District', 'label_hi': 'ज़िला', 'required': True},
            {'field': 'state', 'selector': '#state', 'kind': 'select', 'item': '5', 'label_en': 'State', 'label_hi': 'राज्य', 'required': True},
            {'field': 'pincode', 'selector': '#pincode', 'kind': 'text', 'item': '5', 'label_en': 'PIN code', 'label_hi': 'पिनकोड', 'required': True},
            {'field': 'fssai_kind', 'selector': '#kind', 'kind': 'text', 'item': '6', 'label_en': 'Kind of business', 'label_hi': 'व्यवसाय का प्रकार', 'required': True},
            {'field': 'food_category', 'selector': '#foodCategory', 'kind': 'text', 'item': '7', 'label_en': 'Food category / products', 'label_hi': 'खाद्य श्रेणी / उत्पाद', 'required': True},
            {'field': 'fssai_products', 'selector': '#products', 'kind': 'text', 'item': '7', 'label_en': 'Description of food products', 'label_hi': 'खाद्य उत्पादों का विवरण', 'required': True},
            {'field': 'start_date', 'selector': '#commenceDate', 'kind': 'date', 'item': '8', 'label_en': 'Date of commencement', 'label_hi': 'शुरू होने की तारीख', 'required': True},
            {'field': 'turnover', 'selector': '#turnover', 'kind': 'text', 'item': '9', 'label_en': 'Expected annual turnover (₹)', 'label_hi': 'अनुमानित वार्षिक टर्नओवर (₹)', 'required': True},
            {'field': 'fssai_years', 'selector': '#years', 'kind': 'select', 'item': '10', 'label_en': 'Registration for how many years', 'label_hi': 'कितने वर्षों के लिए पंजीकरण', 'required': True},
        ],
        "portal": "https://foscos.fssai.gov.in", "otp_selector": "#otp", "submit_selector": "#submitBtn", "ack_selector": "#ackNumber",
    },
}


def form_url(form_id: str) -> str:
    return config.BASE_URL + FORMS[form_id]["path"]


def required_vault_fields(form_id: str) -> list[str]:
    return list(dict.fromkeys(f["field"] for f in FORMS[form_id]["fields"] if f.get("field") and f.get("required")))
