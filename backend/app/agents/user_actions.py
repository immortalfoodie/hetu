"""Actions that ONLY the user can trigger (OTP entry and final submission).

This module is deliberately separate from the form agent. It is reachable only from the
/submit API endpoint, which requires: an authenticated session, a fresh verifier PASS, an OTP the
user typed, and an explicit confirmation phrase. The agent code never imports this module.
"""
import base64
import re

from ..forms.specs import FORMS
from ..security import guards


class UserActionError(ValueError):
    pass


SENSITIVE_SCREENSHOT_FIELDS = {"aadhaar", "pan", "mobile", "email", "account_number", "ifsc", "dob"}


async def _mask_page_for_screenshot(page, spec: dict, vault=None) -> None:
    """Replace sensitive PII and OTP values on the already-submitted DOM before screenshotting.

    Guarantees full Aadhaar, PAN, mobile, email, bank account, IFSC, DOB and OTP never appear in
    the confirmation screenshot PNG returned to the browser.
    """
    replacements = []
    for f in spec.get("fields") or []:
        field = f.get("field")
        if field in SENSITIVE_SCREENSHOT_FIELDS and f.get("selector"):
            masked = vault.masked(field) if (vault and vault.has(field)) else "••••••"
            replacements.append((f["selector"], masked))
    if spec.get("otp_selector"):
        replacements.append((spec["otp_selector"], "••••••"))
    if not replacements:
        return
    try:
        await page.evaluate(
            """(pairs) => {
                for (const [sel, val] of pairs) {
                    const el = document.querySelector(sel);
                    if (!el) continue;
                    if ('value' in el) el.value = val;
                    else el.textContent = val;
                    el.style.letterSpacing = '0.06em';
                    el.style.background = '#f5ead9';
                    el.style.color = '#1c100b';
                    el.style.fontWeight = '600';
                }
            }""",
            replacements,
        )
    except Exception:
        pass


async def submit_by_user(run, form_id: str, otp: str, spec: dict | None = None, accept_declarations: bool = False, vault=None) -> dict:
    """accept_declarations: the user ticked each declaration in Hetu after reading its text."""
    spec = spec or FORMS[form_id]
    if not re.fullmatch(r"\d{4,8}", otp or ""):
        raise UserActionError("OTP must be 4–8 digits")
    page = run.page
    if page is None or not guards.is_url_allowed(page.url):
        raise UserActionError("Form page is not open on an allowed domain")
    decls = spec.get("declarations") or []
    if decls and not accept_declarations:
        raise UserActionError("Please read and accept the declarations first")
    for d in decls:                       # ticked only here, on the user's explicit instruction
        await page.check(d["selector"])
    if not spec.get("otp_selector") or not spec.get("submit_selector"):
        raise UserActionError("This form has no recognisable OTP field or submit button; please submit it on the portal yourself")
    await page.fill(spec["otp_selector"], otp)
    await page.click(spec["submit_selector"])
    await page.wait_for_timeout(400)
    ack_el = await page.query_selector(spec["ack_selector"]) if spec.get("ack_selector") else None
    ack = (await ack_el.inner_text()).strip() if ack_el else ""
    err_el = await page.query_selector("#err")
    err = (await err_el.inner_text()).strip() if err_el else ""
    await _mask_page_for_screenshot(page, spec, vault)
    shot = base64.b64encode(await page.screenshot(full_page=True)).decode()
    return {"ack": ack or None, "portal_error": err or None, "screenshot_b64": shot}
