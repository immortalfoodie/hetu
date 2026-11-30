"""Purpose-bound consent (DPDP Act aligned).

Every field that enters the PII vault must be covered by an active consent for a specific purpose.
The vault enforces this in code.
"""
from dataclasses import dataclass, field
from datetime import datetime, timezone

# Fields used by each purpose, with a plain-language description and retention rule.
PURPOSES: dict[str, dict] = {
    "cloud_ai": {
        "title_en": "Send text to Google Gemini for optional AI assistance",
        "title_hi": "वैकल्पिक AI सहायता के लिए Google Gemini को पाठ भेजें",
        "fields": [],
        "retention_en": "Until withdrawn or this session ends. Provider retention follows its terms; withdrawal cannot recall text already sent.",
        "retention_hi": "वापस लेने या सत्र समाप्त होने तक। पहले भेजा गया पाठ वापस नहीं लिया जा सकता।",
    },
    "cloud_voice": {
        "title_en": "Use speech services (Gnani or the browser's speech provider)",
        "title_hi": "वाणी सेवाएँ इस्तेमाल करें (Gnani या ब्राउज़र का वाणी प्रदाता)",
        "fields": [],
        "retention_en": "Audio or read-aloud text may leave this device. Never speak identity or bank details. Provider retention follows its terms.",
        "retention_hi": "ऑडियो या पढ़ा जाने वाला पाठ डिवाइस से बाहर जा सकता है। पहचान या बैंक विवरण न बोलें।",
    },
    "scheme_eligibility": {
        "title_en": "Check which government schemes you may be eligible for",
        "title_hi": "आप किन सरकारी योजनाओं के पात्र हैं, यह जाँचना",
        "fields": ["age_band", "social_category", "gender", "area_type"],
        "retention_en": "Deleted when your session ends (30 minutes of inactivity) or when you tap Delete.",
        "retention_hi": "सत्र समाप्त होने (30 मिनट निष्क्रियता) या 'डिलीट' दबाने पर मिटा दिया जाएगा।",
    },
    "form_udyam": {
        "title_en": "Fill the Udyam (MSME) registration form for you",
        "title_hi": "आपके लिए उद्यम (MSME) पंजीकरण फ़ॉर्म भरना",
        "fields": ["aadhaar", "aadhaar_last4_qr", "pan_name", "name", "dob", "gender", "social_category", "pan", "mobile", "email",
                   "address_line", "district", "state", "pincode", "ifsc", "account_number",
                   "enterprise_name", "activity", "start_date", "employees", "investment", "turnover", "org_type", "itr_filed", "has_gstin", "prev_registration", "major_activity", "nic_code", "dic"],
        "retention_en": "Personal data is deleted right after you submit, or when the session ends. Aadhaar is never written to disk.",
        "retention_hi": "जमा करने के तुरंत बाद या सत्र समाप्त होने पर व्यक्तिगत डेटा मिटा दिया जाता है। आधार कभी डिस्क पर नहीं लिखा जाता।",
    },
    "form_gst": {
        "title_en": "Fill the GST registration (REG-01) form for you",
        "title_hi": "आपके लिए GST पंजीकरण (REG-01) फ़ॉर्म भरना",
        "fields": ["name", "pan_name", "pan", "mobile", "email", "address_line", "district", "state", "pincode",
                   "ifsc", "account_number", "enterprise_name", "activity", "start_date", "constitution", "composition", "gst_reason", "premises_nature", "business_nature", "hsn_code"],
        "retention_en": "Personal data is deleted right after you submit, or when the session ends.",
        "retention_hi": "जमा करने के तुरंत बाद या सत्र समाप्त होने पर व्यक्तिगत डेटा मिटा दिया जाता है।",
    },
    "form_copyright": {
        "title_en": "Fill the copyright registration application (Form XIV) for you",
        "title_hi": "आपके लिए कॉपीराइट पंजीकरण आवेदन (फ़ॉर्म XIV) भरना",
        "fields": ["name", "address_line", "district", "state", "pincode", "mobile", "email",
                   "work_title", "work_class", "work_language", "applicant_interest", "published", "pub_year"],
        "retention_en": "Personal data is deleted right after you submit, or when the session ends. Your work file is never uploaded to Hetu.",
        "retention_hi": "जमा करने के तुरंत बाद या सत्र समाप्त होने पर व्यक्तिगत डेटा मिटा दिया जाता है। आपकी रचना की फ़ाइल हेतु पर कभी अपलोड नहीं होती।",
    },
    "form_generic": {
        "title_en": "Fill a form you chose from the Filing Desk",
        "title_hi": "फ़ाइलिंग डेस्क से चुना गया फ़ॉर्म भरना",
        "fields": ["name", "enterprise_name", "entity_type", "registration_no", "pan", "email", "mobile", "address_line",
                   "district", "state", "pincode", "start_date", "activity", "employees", "turnover", "investment"],
        "retention_en": "Personal data is deleted right after you submit, or when the session ends.",
        "retention_hi": "जमा करने के तुरंत बाद या सत्र समाप्त होने पर व्यक्तिगत डेटा मिटा दिया जाता है।",
    },
    "form_fssai": {
        "title_en": "Fill the FSSAI food business registration form for you",
        "title_hi": "आपके लिए FSSAI खाद्य व्यवसाय पंजीकरण फ़ॉर्म भरना",
        "fields": ["name", "mobile", "email", "address_line", "district", "state", "pincode",
                   "enterprise_name", "activity", "start_date", "turnover", "fssai_type", "fssai_kind", "food_category", "fssai_years", "fssai_products"],
        "retention_en": "Personal data is deleted right after you submit, or when the session ends.",
        "retention_hi": "जमा करने के तुरंत बाद या सत्र समाप्त होने पर व्यक्तिगत डेटा मिटा दिया जाता है।",
    },
}


@dataclass
class ConsentRecord:
    purpose: str
    fields: list[str]
    granted_at: str
    withdrawn_at: str | None = None

    @property
    def active(self) -> bool:
        return self.withdrawn_at is None


@dataclass
class ConsentLedger:
    records: list[ConsentRecord] = field(default_factory=list)

    def grant(self, purpose: str) -> ConsentRecord:
        if purpose not in PURPOSES:
            raise ValueError(f"Unknown purpose: {purpose}")
        rec = ConsentRecord(purpose, list(PURPOSES[purpose]["fields"]),
                            datetime.now(timezone.utc).isoformat())
        self.records.append(rec)
        return rec

    def withdraw(self, purpose: str) -> list[str]:
        """Withdraw consent; returns fields no longer covered by any active consent."""
        now = datetime.now(timezone.utc).isoformat()
        for r in self.records:
            if r.purpose == purpose and r.active:
                r.withdrawn_at = now
        still = self.covered_fields()
        return [f for f in PURPOSES.get(purpose, {}).get("fields", []) if f not in still]

    def covered_fields(self) -> set[str]:
        return {f for r in self.records if r.active for f in r.fields}

    def allows(self, field_name: str) -> bool:
        return field_name in self.covered_fields()

    def has(self, purpose: str) -> bool:
        return any(r.purpose == purpose and r.active for r in self.records)

    def to_public(self) -> list[dict]:
        return [{"purpose": r.purpose, "fields": r.fields, "granted_at": r.granted_at,
                 "withdrawn_at": r.withdrawn_at, "active": r.active} for r in self.records]
