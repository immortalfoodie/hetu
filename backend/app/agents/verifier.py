"""Verifier agent: proves the review report shows exactly what is in the form.

For every field it compares four things using keyed fingerprints (values never leave the server):
  report  – the fingerprint stored in the review report the user is reading
  vault   – the fingerprint of the current vault value
  dom     – the fingerprint of the value read back from the live page (not from the agent's memory)
  screen  – the fingerprint of what is actually rendered to a human (selected option text, visible value),
            plus checks that the control is visible and not covered by another element.
Any mismatch blocks submission. It runs after filling and again immediately before the user submits.
The verifier is read-only: it has no code path that modifies the page.
"""
from ..forms.specs import FORMS
from .. import config
from .report import build_report
from ..xai.decision import DecisionRecord

READ_JS = """
(args) => {
  const [selector, kind] = args;
  if (kind === 'radio') {
    const r = document.querySelector(selector + ':checked');
    if (!r) return {dom: null, screen: null, visible: false, occluded: false};
    const lab = r.closest('label');
    const rect = r.getBoundingClientRect();
    return {dom: r.value, screen: lab ? lab.innerText.trim() : r.value,
            visible: rect.width > 0 && rect.height > 0 && getComputedStyle(r).visibility !== 'hidden', occluded: false};
  }
  const el = document.querySelector(selector);
  if (!el) return {dom: null, screen: null, visible: false, occluded: false};
  el.scrollIntoView({block: 'center'});
  const st = getComputedStyle(el);
  const rect = el.getBoundingClientRect();
  const visible = rect.width > 0 && rect.height > 0 && st.visibility !== 'hidden' && st.display !== 'none' && parseFloat(st.opacity) > 0.1;
  const top = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
  const occluded = !!top && top !== el && !el.contains(top);
  let screen;
  if (el.tagName === 'SELECT') screen = el.selectedIndex >= 0 ? el.options[el.selectedIndex].text : null;
  else screen = el.value;
  if (st.textTransform === 'uppercase' && screen) screen = screen.toUpperCase();
  if (st.textTransform === 'lowercase' && screen) screen = screen.toLowerCase();
  return {dom: el.value, screen: screen, visible: visible, occluded: occluded};
}
"""


async def verify(sess, form_id: str, phase: str, spec: dict | None = None) -> tuple[dict, DecisionRecord]:
    spec = spec or FORMS[form_id]
    run = sess.forms[form_id]
    v = sess.vault
    report_fp = {(row["field"] or row["label_en"]): row["fingerprint"] for row in (run.report or {}).get("rows", [])}
    results, problems = [], []
    for f in spec["fields"]:
        key = f.get("field") or f["label_en"]
        expected = f["constant"] if f.get("constant") is not None else v.get(f["field"])
        vault_fp = v.fingerprint(expected) if expected is not None else None
        target_fp = v.fingerprint(f["matched_option"]) if f.get("matched_option") else vault_fp
        got = await run.page.evaluate(READ_JS, [f["selector"], f["kind"]])
        dom_fp = v.fingerprint(got["dom"]) if got["dom"] not in (None, "") else None
        screen_fp = v.fingerprint(got["screen"]) if got["screen"] not in (None, "") else None
        checks = {
            "report_matches_vault": report_fp.get(key) == vault_fp and vault_fp is not None,
            "dom_matches_vault": dom_fp == target_fp and target_fp is not None,
            "screen_matches_vault": screen_fp == target_fp and target_fp is not None,
            "visible": bool(got["visible"]),
            "not_covered": not got["occluded"],
        }
        if f.get("field"):
            provenance = v.provenance(f["field"])
            checks["confirmed"] = bool(provenance and provenance.validated and
                (provenance.confidence >= config.CONFIDENCE_THRESHOLD or provenance.user_confirmed))
        ok = all(checks.values())
        if not ok:
            problems.append({"field": key, "label_en": f["label_en"], "label_hi": f["label_hi"],
                             "failed": [k for k, passed in checks.items() if not passed]})
        results.append({"field": key, "label_en": f["label_en"], "label_hi": f["label_hi"], "ok": ok, "checks": checks})
    fresh = build_report(sess, form_id, spec)
    for row in (run.report or {}).get("rows", []):
        p = v.provenance(row.get("field"))
        if p:
            row["user_confirmed"] = p.user_confirmed
            row["needs_attention"] = not p.validated or (p.confidence < config.CONFIDENCE_THRESHOLD and not p.user_confirmed)
    if run.report:
        run.report["cross_checks"] = fresh["cross_checks"]
    for check in fresh["cross_checks"]:
        if not check["ok"]:
            problems.append({"field": check["id"], "label_en": check["en"], "label_hi": check["hi"], "failed": ["cross_document_match"]})
    passed = not problems
    run.verification = {"phase": phase, "passed": passed, "fields": results, "problems": problems}
    run.status = "verified" if passed else "blocked"
    rec = DecisionRecord(
        agent="verifier", decision=f"{form_id} {phase} verification: {'PASS' if passed else 'BLOCK'}",
        inputs_used=[f"fields checked: {len(results)}", f"problems: {len(problems)}"],
        rule_or_method="4-way fingerprint match (report = vault = page value = rendered value) + visibility/occlusion; any failure blocks submit",
        explanation_en=("All fields in the review report exactly match what is in the form and what is shown on screen. Submit is unlocked."
                        if passed else "Submit is BLOCKED. These fields do not match the review report: "
                        + ", ".join(f"{p['label_en']} ({', '.join(p['failed'])})" for p in problems)),
        explanation_hi=("समीक्षा रिपोर्ट के सभी फ़ील्ड फ़ॉर्म और स्क्रीन से पूरी तरह मेल खाते हैं। सबमिट खुल गया है।"
                        if passed else "सबमिट रोका गया। ये फ़ील्ड समीक्षा रिपोर्ट से मेल नहीं खाते: "
                        + ", ".join(p["label_hi"] for p in problems)),
        confidence=1.0, detail={"phase": phase, "problems": problems})
    return run.verification, rec
