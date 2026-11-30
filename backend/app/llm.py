"""Guarded LLM client — Google Gemini only, with a pool of API keys and automatic fallback.

Every request first passes through `_outbound_check`, which:
  1. redacts known vault values and PII patterns,
  2. HARD-BLOCKS the call if any PII pattern remains (PIILeakError),
  3. records the final payload in an inspection buffer (used by the PII-leak test).

The LLM never makes decisions here. It only (a) suggests a business type / profile for free text the keyword rules could
not classify (the user confirms), (b) answers questions grounded in curated sources, (c) suggests field mappings from form
LABELS (never values), and (d) writes text (menus, launch copy, extra kit items). Without keys, deterministic fallbacks run.

Keys (never logged, never sent to the browser) — any mix of:
  GEMINI_API_KEYS="key1,key2,key3"      GEMINI_API_KEY=key      GEMINI_API_KEY_1 ... GEMINI_API_KEY_20
Fallback: a key that is rate-limited (429) or hits a server/network error rests for a cooldown and the next key is tried at
once; a key Google rejects (invalid / forbidden) is skipped until restart. If every key is resting on the main model, the
fallback models (HETU_GEMINI_FALLBACK_MODELS) are tried with the same keys.
"""
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request

from . import config
from .security.pii import assert_no_pii, redact
from .security.cloud import AI_ALLOWED

log = logging.getLogger("hetu.llm")

OUTBOUND_INSPECTION: list[str] = []   # last payloads sent (PII-free by construction); for tests/audit
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_disabled_reason = None
_lock = threading.Lock()
_key_state: dict[str, dict] = {}       # key -> {"bad": bool, "until": {model: epoch seconds}}; in memory only (limits are per model)


def gemini_keys() -> list[str]:
    """All configured keys, in order, without duplicates."""
    keys = [k.strip() for k in os.getenv("GEMINI_API_KEYS", "").replace(";", ",").split(",")]
    keys.append(os.getenv("GEMINI_API_KEY", "").strip())
    keys += [os.getenv(f"GEMINI_API_KEY_{i}", "").strip() for i in range(1, 21)]
    out = []
    for k in keys:
        if k and k not in out:
            out.append(k)
    return out


# Built-in backups (checked live 2026-11-26: these answer structured-JSON requests on free keys). Always tried after any
# models you configure, so an outdated name in HETU_GEMINI_FALLBACK_MODELS cannot break the fallback.
DEFAULT_FALLBACK_MODELS = ["gemini-3.5-flash-lite", "gemini-flash-lite-latest", "gemini-3.1-flash-lite"]


def gemini_models() -> list[str]:
    extra = [m.strip() for m in os.getenv("HETU_GEMINI_FALLBACK_MODELS", "").split(",") if m.strip()]
    out = []
    for m in [config.GEMINI_MODEL] + extra + DEFAULT_FALLBACK_MODELS:
        if m not in out:
            out.append(m)
    return out


def _usable(key: str, now: float, model: str | None = None) -> bool:
    st = _key_state.get(key, {})
    return not st.get("bad") and st.get("until", {}).get(model or config.GEMINI_MODEL, 0) <= now


def provider() -> str:
    if config.LLM_MODE == "off" or config.LLM_PROVIDER == "off":
        return "off"
    return "gemini" if gemini_keys() else "off"


def status() -> dict:
    keys = gemini_keys()
    now = time.time()
    good = [k for k in keys if not _key_state.get(k, {}).get("bad")]
    enabled = provider() == "gemini" and bool(good) and _disabled_reason is None
    return {"enabled": enabled, "provider": "gemini" if enabled else None, "model": config.GEMINI_MODEL if enabled else None,
            "keys": len(keys), "keys_ready": sum(1 for k in good if _usable(k, now)), "reason": _disabled_reason}


def _outbound_check(text: str, known_values: list[str]) -> str:
    safe = redact(text, known_values)
    assert_no_pii(safe, "LLM request")
    OUTBOUND_INSPECTION.append(safe)
    del OUTBOUND_INSPECTION[:-50]
    return safe


def _conforms(obj, schema) -> bool:
    """Small structural check of the model's JSON against our schema (required keys, enums, basic types)."""
    t = schema.get("type")
    if t == "object":
        if not isinstance(obj, dict):
            return False
        for k in schema.get("required", []):
            if k not in obj:
                return False
        props = schema.get("properties", {})
        return all(_conforms(obj[k], props[k]) for k in obj if k in props)
    if t == "array":
        return isinstance(obj, list) and all(_conforms(x, schema.get("items", {})) for x in obj)
    if t == "string":
        return isinstance(obj, str) and ("enum" not in schema or obj in schema["enum"])
    if t == "boolean":
        return isinstance(obj, bool)
    return True


def _http_post(url: str, headers: dict, body: dict, timeout: float = 30.0) -> dict:
    """Separate function so tests can replace the network call."""
    req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": config.USER_AGENT, **headers})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _rest(key: str, seconds: float, model: str | None = None, bad: bool = False):
    with _lock:
        st = _key_state.setdefault(key, {})
        if bad:
            st["bad"] = True
            return
        until = st.setdefault("until", {})
        m = model or config.GEMINI_MODEL
        until[m] = max(until.get(m, 0), time.time() + seconds)


def _error_text(exc: urllib.error.HTTPError) -> str:
    try:
        return exc.read().decode("utf-8", "ignore")[:2000]
    except Exception:
        return ""


def _parse(data: dict, schema: dict) -> dict | None:
    cands = data.get("candidates") or []
    if not cands or cands[0].get("finishReason") in ("SAFETY", "PROHIBITED_CONTENT", "BLOCKLIST", "RECITATION"):
        log.warning("Gemini returned no usable candidate")
        return None
    text = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
    out = json.loads(text) if text else None
    return out if out is not None and _conforms(out, schema) else None


def _gemini_call(system: str, user: str, schema: dict) -> dict | None:
    """Try each model, and within it each usable key, until one answers. Returns None if all fail."""
    global _disabled_reason
    if not AI_ALLOWED.get():
        return None
    deadline = time.monotonic() + 20.0
    attempts = 0

    def send(url, key, body):
        nonlocal attempts
        remaining = deadline - time.monotonic()
        if attempts >= 6 or remaining <= 0:
            raise TimeoutError("AI request budget exhausted")
        attempts += 1
        return _http_post(url, {"x-goog-api-key": key}, body, timeout=min(10.0, remaining))
    keys = gemini_keys()
    if not keys:
        return None
    for model in gemini_models():
        url = GEMINI_URL.format(model=model)
        for idx, key in enumerate(keys, start=1):
            if attempts >= 6 or time.monotonic() >= deadline:
                return None
            if not _usable(key, time.time(), model):
                continue
            body = {"systemInstruction": {"parts": [{"text": system}]},
                    "contents": [{"role": "user", "parts": [{"text": user}]}],
                    "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": schema, "maxOutputTokens": 8192}}
            if model.startswith("gemini-2.5"):
                # short structured answers: no hidden "thinking", which would eat the output budget and cut the JSON off
                body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 0}
            try:
                try:
                    data = send(url, key, body)
                except urllib.error.HTTPError as exc:
                    if exc.code == 400 and "API_KEY_INVALID" not in _error_text(exc):
                        # schema field not accepted by this model: ask for JSON in the prompt instead
                        body["generationConfig"].pop("responseJsonSchema")
                        body["contents"][0]["parts"][0]["text"] = user + "\n\nReply ONLY with JSON matching this schema:\n" + json.dumps(schema)
                        data = send(url, key, body)
                    else:
                        raise
                return _parse(data, schema)
            except urllib.error.HTTPError as exc:
                if exc.code in (400, 401, 403):
                    log.warning("Gemini key #%d rejected (HTTP %s) - skipping it", idx, exc.code)
                    _rest(key, 0, bad=True)
                elif exc.code == 429:
                    retry = exc.headers.get("Retry-After") if exc.headers else None
                    wait = float(retry) if retry and str(retry).isdigit() else 60.0
                    log.warning("Gemini key #%d rate-limited on %s - resting %.0fs, trying the next key", idx, model, wait)
                    _rest(key, wait, model)
                elif exc.code == 404:
                    log.warning("Gemini model %s not available - trying the next model", model)
                    break
                else:
                    log.warning("Gemini key #%d failed (HTTP %s) - trying the next key", idx, exc.code)
                    _rest(key, 15, model)
            except (TimeoutError, urllib.error.URLError, OSError) as exc:
                log.warning("Gemini key #%d network error (%s) - trying the next key", idx, type(exc).__name__)
                _rest(key, 15, model)
            except json.JSONDecodeError:   # answer cut off / malformed: another key won't help, try the next model
                log.warning("Gemini answer on %s was not valid JSON - trying the next model", model)
                break
            except Exception as exc:
                log.warning("Gemini answer unusable: %s", type(exc).__name__)
                return None
    if all(_key_state.get(k, {}).get("bad") for k in keys):
        _disabled_reason = "all Gemini keys were rejected"
    return None


def structured_call(system: str, user: str, schema: dict, known_values: list[str] | None = None) -> dict | None:
    """Return parsed JSON matching schema, or None if the LLM is unavailable/failed/refused."""
    safe_system = _outbound_check(system, known_values or [])
    safe_user = _outbound_check(user, known_values or [])
    if provider() == "gemini":
        return _gemini_call(safe_system, safe_user, schema)
    return None
