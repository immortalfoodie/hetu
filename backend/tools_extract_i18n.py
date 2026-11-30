"""Extracts every English UI string that needs a translation (frontend t() calls + backend *_en data).
Usage: python tools_extract_i18n.py  -> writes ../data/mr_keys.json and reports which keys mr.json is missing."""
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from app.agents import generators  # noqa: E402
from app.forms import specs  # noqa: E402
from app.rules import catalog, engine  # noqa: E402
from app.security import consent  # noqa: E402
from app import sessions  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
STR = r'"((?:[^"\\]|\\.)*)"'


def extract() -> list[str]:
    keys: list[str] = []

    def add(x):
        if isinstance(x, str) and x.strip() and x not in keys and not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", x):  # skip locale codes
            keys.append(x)

    js = (ROOT / "frontend" / "app.js").read_text(encoding="utf-8")
    for m in re.finditer(r"\bt\(" + STR + r"\s*,\s*\"", js):
        add(json.loads('"' + m.group(1) + '"'))
    for m in re.finditer(r"\{ en: " + STR + r", hi: \"", js):
        add(json.loads('"' + m.group(1) + '"'))
    for m in re.finditer(r'\["(?:id|pan|contact|addr|bank|biz|work)", ' + STR, js):
        add(json.loads('"' + m.group(1) + '"'))
    # "English", "हिंदी" pairs passed to t() through variables (tag chips, badges, select options)
    for m in re.finditer(r'"((?:[A-Za-z]|₹)[^"ऀ-ॿ]{1,120})",\s*"[^"]*[ऀ-ॿ][^"]*"', js):
        add(m.group(1))
    for m in re.finditer(r"opts: \[(.*?)\], group", js):
        for v in re.findall(r'\["([^"]+)", "', m.group(1)):
            add(v)

    def walk(o):
        if isinstance(o, dict):
            for k, v in o.items():
                if isinstance(k, str) and (k == "en" or k.endswith("_en")) and isinstance(v, str):
                    add(v)
                elif isinstance(k, str) and k.endswith("_en") and isinstance(v, list) and all(isinstance(x, str) for x in v):
                    for x in v:
                        add(x)
                else:
                    walk(v)
        elif isinstance(o, (list, tuple)):
            if len(o) == 4 and isinstance(o[1], list) and all(isinstance(x, str) for x in o[2:]):
                add(o[2])  # readiness prerequisite labels
            for x in o:
                walk(x)

    for obj in (catalog.VENTURES, catalog.STAGES, consent.PURPOSES, sessions.RETENTION_SCHEDULE, specs.FORMS, engine.SCHEMES):
        walk(obj)
    from app.rules import filings
    walk(filings.FILINGS); walk(filings.CAL_RULES)
    for en, _hi in filings.CLASS_LABEL.values():
        add(en)
    from app.security import consent as _c  # noqa: F401  (form_generic purpose already walked via PURPOSES)
    for _attr, _tag, en, _hi in engine.TAG_RULES:
        add(en)
    for heads in generators.BUDGET_HEADS.values():
        for en, _hi, *_ in heads:
            add(en)
    # profile-based ventures: vocabulary, composed questions/tasks/insights, plan template labels
    from app.rules import composer
    from app.agents import tools as biz_tools
    for tbl in (composer.SECTORS, composer.CHANNELS, composer.STAFF, composer.TURNOVER):
        for v in tbl.values():
            add(v["en"])
    for c in composer.CATEGORIES.values():
        add(c["en"])
    for cat in ("books", "repair", "food_outlet"):
        for ch in ("shop", "online", "both"):
            v, _r, _d = composer.compose(composer.clean_profile({"category": cat, "channel": ch, "state": "Maharashtra", "staff": "20+"}))
            for q in v["questions"]:
                add(q["en"]); [add(o["en"]) for o in q["options"]]
            for t in v["tasks"]:
                if not t.get("reg"):
                    add(t["en"])
            for i in v["insights"]:
                add(i["en"])
            for _a, _b, _c, en, _h in [(0, 0, 0, x[0], x[1]) for x in v["stage_prereqs"].values() for x in [(y[2], y[3]) for y in x]]:
                add(en)
    for heads in (biz_tools.SHOP_HEADS, biz_tools.SERVICE_HEADS, biz_tools.MAKE_HEADS, biz_tools.AGRI_HEADS, biz_tools.ONLINE_EXTRA):
        for h in heads:
            add(h["en"])
    for _k, en, _h in biz_tools.MONTHLY:
        add(en)
    return keys


if __name__ == "__main__":
    keys = extract()
    (ROOT / "data" / "mr_keys.json").write_text(json.dumps(keys, ensure_ascii=False, indent=0), encoding="utf-8")
    mr_path = ROOT / "frontend" / "i18n" / "mr.json"
    have = json.loads(mr_path.read_text(encoding="utf-8")) if mr_path.exists() else {}
    missing = [k for k in keys if k not in have]
    print(f"keys: {len(keys)}  translated: {len(keys) - len(missing)}  missing: {len(missing)}")
    if "--json" in sys.argv:
        print(json.dumps(missing, ensure_ascii=False)); sys.exit(0)
    for k in missing[:40]:
        print("  MISSING:", k[:100])
