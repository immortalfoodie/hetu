"""Review report: field-by-field provenance + cross-document checks (explainability)."""
from datetime import datetime, timezone

from .. import config
from ..forms.specs import FORMS
from ..validators import name_similarity


def build_report(sess, form_id: str, spec: dict | None = None) -> dict:
    spec = spec or FORMS[form_id]
    v = sess.vault
    rows = []
    for f in spec["fields"]:
        if f.get("constant") is not None:
            rows.append({"field": None, "label_en": f["label_en"], "label_hi": f["label_hi"], "display": f["constant"],
                         "source": "Rule", "method": "rule", "rule_en": f.get("rule_en"), "rule_hi": f.get("rule_hi"),
                         "confidence": 1.0, "validated": True, "validation_note": f.get("rule_en", ""),
                         "user_confirmed": True, "fingerprint": v.fingerprint(f["constant"])})
            continue
        name = f["field"]
        val = v.get(name)
        p = v.provenance(name)
        rows.append({
            "field": name, "label_en": f["label_en"], "label_hi": f["label_hi"],
            "display": v.masked(name) if val is not None else None,
            "source": p.source if p else None, "method": p.method if p else None,
            "confidence": p.confidence if p else 0.0, "validated": p.validated if p else False,
            "validation_note": p.validation_note if p else "Not provided",
            "user_confirmed": p.user_confirmed if p else False,
            "needs_attention": (p is None) or (p.confidence < config.CONFIDENCE_THRESHOLD and not p.user_confirmed) or (not p.validated),
            "fingerprint": v.fingerprint(val) if val is not None else None,
        })

    checks = []
    name, pan_name = v.get("name"), v.get("pan_name")
    if name and pan_name:
        sim = name_similarity(name, pan_name)
        checks.append({"id": "name_vs_pan", "ok": sim >= 0.9, "score": round(sim, 2),
                       "en": "Name on Aadhaar matches name on PAN" if sim >= 0.9 else
                       f"Name on Aadhaar and PAN differ (similarity {sim:.0%}). Mismatched names are a common reason for rejection — fix one before submitting.",
                       "hi": "आधार और पैन पर नाम मेल खाते हैं" if sim >= 0.9 else
                       f"आधार और पैन पर नाम अलग हैं (समानता {sim:.0%})। नाम न मिलना अस्वीकृति का आम कारण है — जमा करने से पहले ठीक करें।"})
    aad, qr4 = v.get("aadhaar"), v.get("aadhaar_last4_qr")
    if aad and qr4:
        ok = aad[-4:] == qr4
        checks.append({"id": "aadhaar_vs_qr", "ok": ok,
                       "en": "Typed Aadhaar matches the last 4 digits in the scanned Aadhaar QR" if ok else
                       "Typed Aadhaar does NOT match the scanned Aadhaar QR — please re-check the number.",
                       "hi": "टाइप किया आधार, स्कैन किए QR के आख़िरी 4 अंकों से मेल खाता है" if ok else
                       "टाइप किया आधार स्कैन किए QR से मेल नहीं खाता — कृपया नंबर दोबारा जाँचें।"})
    return {"form_id": form_id, "title_en": spec["title_en"], "title_hi": spec["title_hi"],
            "generated_at": datetime.now(timezone.utc).isoformat(), "rows": rows, "cross_checks": checks}


def public_report(report: dict) -> dict:
    """Strip fingerprints before sending to the browser (they are only for the verifier)."""
    if not report:
        return report
    r = dict(report)
    r["rows"] = [{k: val for k, val in row.items() if k != "fingerprint"} for row in report["rows"]]
    return r
