"""Marathi translations shared with the frontend (frontend/i18n/mr.json, keyed by the English string).

Static strings are translated by lookup. Decisions with dynamic text build an explicit Marathi version
(explanation_mr). Anything not translated falls back to Hindi on the client (same script, widely understood).
"""
import json

from . import config

_PATH = config.FRONTEND_DIR / "i18n" / "mr.json"
MR: dict[str, str] = json.loads(_PATH.read_text(encoding="utf-8")) if _PATH.exists() else {}

# Strings composed inside the engine (not part of the static catalog).
MR.update({
    "Unlocks at stage 3 (Ready to register).": "टप्पा 3 (नोंदणीसाठी तयार) वर उघडेल.",
})


def mr(en: str | None) -> str | None:
    if en is None:
        return None
    return MR.get(en)


def mr_join(items: list[str], sep: str = "; ") -> str:
    return sep.join(mr(x) or x for x in items)
