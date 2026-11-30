"""Field validators. Every value must pass its validator before it enters the vault.

Validators return (ok, normalized_value, note). Notes are shown to the user (explainability).
"""
import json
import re
import urllib.request
from datetime import date, datetime
from difflib import SequenceMatcher

from . import config

# ---------------------------------------------------------------- Verhoeff (Aadhaar check digit)
_D = [[0,1,2,3,4,5,6,7,8,9],[1,2,3,4,0,6,7,8,9,5],[2,3,4,0,1,7,8,9,5,6],[3,4,0,1,2,8,9,5,6,7],
      [4,0,1,2,3,9,5,6,7,8],[5,9,8,7,6,0,4,3,2,1],[6,5,9,8,7,1,0,4,3,2],[7,6,5,9,8,2,1,0,4,3],
      [8,7,6,5,9,3,2,1,0,4],[9,8,7,6,5,4,3,2,1,0]]
_P = [[0,1,2,3,4,5,6,7,8,9],[1,5,7,6,2,8,3,0,9,4],[5,8,0,3,7,9,6,1,4,2],[8,9,1,6,0,4,3,5,2,7],
      [9,4,5,3,1,2,6,8,7,0],[4,2,8,6,5,7,3,9,0,1],[2,7,9,3,8,0,6,4,1,5],[7,0,4,6,9,1,3,2,5,8]]
_INV = [0,4,3,2,1,5,6,7,8,9]


def verhoeff_valid(num: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[i % 8][int(ch)]]
    return c == 0


def verhoeff_digit(num: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(num)):
        c = _D[c][_P[(i + 1) % 8][int(ch)]]
    return str(_INV[c])


def validate_aadhaar(v: str):
    d = re.sub(r"[\s-]", "", v or "")
    if not re.fullmatch(r"[2-9]\d{11}", d):
        return False, d, "Aadhaar must be 12 digits and cannot start with 0 or 1."
    if not verhoeff_valid(d):
        return False, d, "Check digit (Verhoeff) failed — a digit is probably mistyped."
    return True, d, "12 digits, Verhoeff check digit valid. (This proves the number is well-formed, not who owns it.)"


def validate_pan(v: str):
    p = (v or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{5}\d{4}[A-Z]", p):
        return False, p, "PAN format must be 5 letters, 4 digits, 1 letter (e.g. ABCPK1234F)."
    kinds = {"P": "Individual", "C": "Company", "H": "HUF", "F": "Firm", "A": "AOP", "T": "Trust",
             "B": "BOI", "L": "Local authority", "J": "Artificial juridical person", "G": "Government"}
    kind = kinds.get(p[3], "Unknown")
    return True, p, f"Format valid. 4th letter '{p[3]}' means holder type: {kind}."


def validate_mobile(v: str):
    m = re.sub(r"[\s-]", "", v or "")
    m = re.sub(r"^(\+91|91|0)(?=\d{10}$)", "", m)
    if not re.fullmatch(r"[6-9]\d{9}", m):
        return False, m, "Indian mobile numbers have 10 digits starting with 6–9."
    return True, m, "Valid Indian mobile format."


def validate_email(v: str):
    e = (v or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", e):
        return False, e, "Email format looks wrong."
    return True, e, "Valid email format."


def _lookup_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": config.USER_AGENT})
    with urllib.request.urlopen(req, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


def validate_ifsc(v: str):
    i = (v or "").strip().upper()
    if not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", i):
        return False, i, "IFSC is 11 characters: 4 letters, a zero, then 6 letters/digits."
    if config.ONLINE_LOOKUPS:
        try:
            data = _lookup_json(f"https://ifsc.razorpay.com/{i}")
            return True, i, f"Found: {data.get('BANK')}, {data.get('BRANCH')} ({data.get('CITY') or data.get('DISTRICT')})."
        except Exception as exc:  # 404 = unknown IFSC; network errors = can't confirm
            if "404" in str(exc):
                return False, i, "This IFSC was not found in the public IFSC directory."
            return True, i, "Format valid (bank directory unreachable — please double-check)."
    return True, i, "Format valid."


def validate_pincode(v: str):
    p = (v or "").strip()
    if not re.fullmatch(r"[1-9]\d{5}", p):
        return False, p, "Pincode is 6 digits and does not start with 0."
    if config.ONLINE_LOOKUPS:
        try:
            data = _lookup_json(f"https://api.postalpincode.in/pincode/{p}")
            po = (data[0].get("PostOffice") or [None])[0]
            if po:
                return True, p, f"Pincode area: {po.get('District')}, {po.get('State')}."
            return False, p, "Pincode not found in India Post directory."
        except Exception:
            return True, p, "Format valid (India Post directory unreachable)."
    return True, p, "Format valid."


def pincode_district_state(p: str):
    """Return (district, state) for autofill, or (None, None)."""
    if not config.ONLINE_LOOKUPS:
        return None, None
    try:
        data = _lookup_json(f"https://api.postalpincode.in/pincode/{p}")
        po = (data[0].get("PostOffice") or [None])[0]
        return (po.get("District"), po.get("State")) if po else (None, None)
    except Exception:
        return None, None


def validate_account(v: str):
    a = re.sub(r"\s", "", v or "")
    if not re.fullmatch(r"\d{9,18}", a):
        return False, a, "Bank account numbers are 9–18 digits."
    return True, a, "Valid length. (Only your bank can confirm the account exists.)"


def validate_name(v: str):
    n = " ".join((v or "").split())
    if not re.fullmatch(r"[A-Za-zऀ-ॿ .'-]{2,100}", n):
        return False, n, "Name should contain only letters, spaces, dots or hyphens."
    return True, n, "Looks valid."


def validate_dob(v: str):
    s = (v or "").strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            d = datetime.strptime(s, fmt).date()
            break
        except ValueError:
            continue
    else:
        return False, s, "Date must look like DD/MM/YYYY."
    age = (date.today() - d).days // 365
    if age < 18:
        return False, d.strftime("%d/%m/%Y"), "Applicant must be at least 18 years old."
    if age > 110:
        return False, d.strftime("%d/%m/%Y"), "Date of birth looks wrong."
    return True, d.strftime("%d/%m/%Y"), f"Valid date (age {age})."


def validate_date(v: str):
    s = (v or "").strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y"):
        try:
            return True, datetime.strptime(s, fmt).date().strftime("%Y-%m-%d"), "Valid date."
        except ValueError:
            continue
    return False, s, "Date must look like YYYY-MM-DD."


def validate_nonneg_int(v: str):
    s = re.sub(r"[,\s₹]", "", str(v or ""))
    if not re.fullmatch(r"\d{1,12}", s):
        return False, s, "Enter a whole number."
    return True, str(int(s)), "Valid number."


def validate_text(v: str):
    t = " ".join((v or "").split())
    if not (1 <= len(t) <= 200) or re.search(r"[<>{}]", t):
        return False, t, "Enter 1–200 characters without < > { }."
    return True, t, "Looks valid."


def validate_choice(options):
    def _v(v: str):
        s = (v or "").strip()
        if s not in options:
            return False, s, f"Choose one of: {', '.join(options)}."
        return True, s, "Valid choice."
    return _v


STATES = ["Madhya Pradesh", "Maharashtra", "Gujarat", "Rajasthan", "Uttar Pradesh", "Bihar", "Karnataka",
          "Tamil Nadu", "Delhi", "West Bengal", "Telangana", "Andhra Pradesh", "Kerala", "Punjab",
          "Haryana", "Chhattisgarh", "Odisha", "Jharkhand", "Assam", "Other"]

VALIDATORS = {
    "aadhaar": validate_aadhaar, "pan": validate_pan, "mobile": validate_mobile, "email": validate_email,
    "ifsc": validate_ifsc, "pincode": validate_pincode, "account_number": validate_account,
    "name": validate_name, "pan_name": validate_name,
    "aadhaar_last4_qr": lambda v: (bool(re.fullmatch(r"\d{4}", (v or "").strip())), (v or "").strip(), "Last 4 digits from Aadhaar QR."),
    "dob": validate_dob, "start_date": validate_date,
    "gender": validate_choice(["Male", "Female", "Transgender"]),
    "social_category": validate_choice(["General", "OBC", "SC", "ST"]),
    "state": validate_choice(STATES), "district": validate_text, "address_line": validate_text,
    "enterprise_name": validate_text, "activity": validate_text,
    "employees": validate_nonneg_int, "investment": validate_nonneg_int, "turnover": validate_nonneg_int,
    "entity_type": validate_choice(["Proprietorship", "Partnership", "Registered Partnership", "LLP", "Private Limited Company", "One Person Company"]),
    "registration_no": validate_text,
    "work_title": validate_text,
    "work_class": validate_choice(["Literary/Dramatic", "Musical", "Artistic", "Computer Software", "Cinematograph Film", "Sound Recording"]),
    "work_language": validate_text,
    "applicant_interest": validate_choice(["Author", "Owner of the copyright", "Legal heir of the author"]),
    "published": validate_choice(["Unpublished", "Published"]),
    "pub_year": validate_nonneg_int,
    "age_band": validate_choice(["18-25", "26-35", "36-45", "46-60", "60+"]),
    "nic_code": validate_text, "hsn_code": validate_text, "dic": validate_text, "fssai_kind": validate_text, "food_category": validate_text, "fssai_products": validate_text,
    **{k: validate_choice(v) for k, v in __import__("app.forms.derive", fromlist=["CHOICES"]).CHOICES.items()},
    "area_type": validate_choice(["Rural", "Urban"]),
}


def validate(field_name: str, value: str):
    fn = VALIDATORS.get(field_name)
    if fn is None:
        return False, value, "Unknown field."
    return fn(value)


def name_similarity(a: str, b: str) -> float:
    def norm(s):
        s = re.sub(r"[^a-z ]", "", (s or "").lower())
        return " ".join(s.split())
    return SequenceMatcher(None, norm(a), norm(b)).ratio()
