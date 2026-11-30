"""Hard guards for the browser agent. These are enforced in code; prompts are never relied upon.

1. Domain allowlist   – every network request from the agent's browser is checked; others are aborted.
2. Click guard        – the agent may never click submit / pay / OTP / sign / confirm controls.
3. Action allowlist   – the agent can only issue a fixed set of action types.
4. Step budget        – the agent halts after a maximum number of actions.
"""
import re
from urllib.parse import urlparse

from .. import config


class GuardViolation(PermissionError):
    """Raised when the agent attempts something it is not permitted to do."""


# ---------------------------------------------------------------- domain allowlist
def _origin(url: str) -> str:
    p = urlparse(url)
    port = f":{p.port}" if p.port else ""
    return f"{p.scheme}://{p.hostname}{port}"


def is_url_allowed(url: str) -> bool:
    if url.startswith(("data:", "blob:", "about:")):
        return url.startswith("about:blank")
    p = urlparse(url)
    if p.scheme not in ("http", "https"):
        return False
    if _origin(url) not in config.ALLOWED_ORIGINS:
        return False
    # For the local sandbox origin, only the sandbox portal paths are reachable.
    return p.path.startswith(config.ALLOWED_PATH_PREFIX)


# ---------------------------------------------------------------- click guard
_FORBIDDEN_WORDS = re.compile(
    r"submit|pay|payment|otp|sign|e-?sign|confirm|final|declar|authori[sz]e|proceed\s*to\s*pay|"
    r"जमा|भुगतान|पुष्टि|हस्ताक्षर|सबमिट|ओटीपी",
    re.IGNORECASE,
)


def check_click_target(attrs: dict) -> None:
    """attrs: tag, type, id, name, text, value, aria_label, form_action_role.
    Raises GuardViolation if the element is (or looks like) an irreversible control."""
    tag = (attrs.get("tag") or "").lower()
    typ = (attrs.get("type") or "").lower()
    if typ == "submit" or (tag == "button" and typ in ("", "submit") and attrs.get("in_form")):
        raise GuardViolation(f"Blocked click on a submit control ({tag} type={typ or 'default'})")
    haystack = " ".join(str(attrs.get(k) or "") for k in ("id", "name", "text", "value", "aria_label", "class"))
    if _FORBIDDEN_WORDS.search(haystack):
        raise GuardViolation("Blocked click on a control that looks like submit/pay/OTP/sign/confirm")
    if attrs.get("data_final") or attrs.get("data_irreversible"):
        raise GuardViolation("Blocked click on a control marked irreversible")


def check_fill_target(attrs: dict) -> None:
    """The agent may never type into OTP / password / captcha fields."""
    haystack = " ".join(str(attrs.get(k) or "") for k in ("id", "name", "autocomplete", "aria_label", "placeholder"))
    if (attrs.get("type") or "").lower() == "password" or re.search(r"otp|captcha|password|one-time-code|ओटीपी", haystack, re.I):
        raise GuardViolation("Blocked: agent may not enter OTP / password / CAPTCHA")


# ---------------------------------------------------------------- action allowlist
ALLOWED_ACTIONS = {"navigate", "fill", "select", "check", "click", "read", "screenshot"}


def check_action(action: str) -> None:
    if action not in ALLOWED_ACTIONS:
        raise GuardViolation(f"Action '{action}' is not in the agent's allowlist")


class StepBudget:
    def __init__(self, limit: int = config.MAX_AGENT_ACTIONS):
        self.limit = limit
        self.used = 0

    def spend(self) -> None:
        self.used += 1
        if self.used > self.limit:
            raise GuardViolation(f"Step budget of {self.limit} actions exceeded; handing over to user")


# JS that collects the attributes the guards need from an element handle.
ELEMENT_ATTRS_JS = """
(el) => ({
  tag: el.tagName, type: el.getAttribute('type'), id: el.id, name: el.getAttribute('name'),
  text: (el.innerText || '').slice(0, 120), value: el.getAttribute('value'),
  aria_label: el.getAttribute('aria-label'), class: el.className,
  autocomplete: el.getAttribute('autocomplete'), placeholder: el.getAttribute('placeholder'),
  in_form: !!el.form, data_final: el.dataset ? el.dataset.final : null,
  data_irreversible: el.dataset ? el.dataset.irreversible : null
})
"""
