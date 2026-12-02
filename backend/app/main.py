"""Hetu API server. Serves the mobile web app (PWA), the sandbox portals, and the JSON API."""
import asyncio
import logging
import mimetypes
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager

mimetypes.add_type("application/wasm", ".wasm")

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import aadhaar_qr, config, llm, voice
from .agents import advisor, copilot, form_agent, report as report_mod, user_actions, verifier
from .agents.generators import GENERATORS
from .forms.specs import FORMS, required_vault_fields
from .agents import generic_form
from .rules import composer, engine, filings
from .agents import tools as biz_tools
from .agents import starter, policy_doc
from .rules.catalog import STAGES, VENTURES
from .security.consent import PURPOSES
from .security import guards
from .security.cloud import AI_ALLOWED, VOICE_ALLOWED
from .security.pii import install_log_redaction, redact
from .security.vault import ConsentRequiredError, Provenance, now_iso
from .sessions import RETENTION_SCHEDULE, STORE, FormRun, make_receipt
from .validators import pincode_district_state, validate
from .xai.decision import AUDIT, DecisionRecord

logging.basicConfig(level=logging.INFO)
install_log_redaction()
log = logging.getLogger("hetu")
COOKIE = "hetu_sid"
BROWSER_SLOTS = asyncio.Semaphore(config.MAX_BROWSER_JOBS)   # protects server memory from bursts of form jobs


@asynccontextmanager
async def lifespan(app):
    async def janitor():
        while True:
            await asyncio.sleep(30)
            for r in await STORE.purge_expired():
                log.info("Session expired and crypto-shredded: %s", r["receipt_id"])
            for r in await STORE.purge_idle_forms():
                log.info("Idle form browser closed: %s", r["receipt_id"])
            if await form_agent.BROWSERS.close_if_idle(config.BROWSER_IDLE_TTL):
                log.info("Idle Chromium browser closed to free memory")
    task = asyncio.create_task(janitor())
    yield
    task.cancel()
    for sid in list(STORE._s):
        await STORE.destroy(sid, "shutdown")
    await form_agent.BROWSERS.shutdown()


app = FastAPI(title="Hetu", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
from .security.body_limit import BodyLimitMiddleware
app.add_middleware(BodyLimitMiddleware)

# ------------------------------------------------------------------ security middleware
# Everything is self-hosted: no third-party origins at all.
CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; connect-src 'self'; "
       "img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; font-src 'self'; media-src 'self' blob:; "
       "object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
_rate: dict[str, deque] = defaultdict(deque)


def _prune_rate_buckets(now: float) -> None:
    """Drop stale IP entries so the in-memory rate table stays bounded."""
    stale = [ip for ip, q in list(_rate.items()) if not q or now - q[-1] > 60]
    for ip in stale:
        _rate.pop(ip, None)


@app.middleware("http")
async def security_mw(request: Request, call_next):
    path = request.url.path
    cl = request.headers.get("content-length")
    limit = config.VOICE_MAX_BYTES if path == "/api/voice/stt" else config.MAX_BODY_BYTES
    if cl and cl.isdigit() and int(cl) > limit:
        return JSONResponse({"detail": "Request too large"}, status_code=413)
    if path.startswith("/api/") and request.method == "POST":
        # Basic rate limit per client IP (configurable).
        ip = request.client.host if request.client else "?"
        now = time.time()
        if len(_rate) > 1024:
            _prune_rate_buckets(now)
        q = _rate[ip]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= config.RATE_LIMIT_PER_MIN:
            return JSONResponse({"detail": "Too many requests"}, status_code=429)
        q.append(now)
    async def dispatch(session):
        ai = AI_ALLOWED.set(bool(session and session.consent.has("cloud_ai")))
        speech = VOICE_ALLOWED.set(bool(session and session.consent.has("cloud_voice")))
        try:
            return await call_next(request)
        finally:
            AI_ALLOWED.reset(ai)
            VOICE_ALLOWED.reset(speech)

    session = STORE.get(request.cookies.get(COOKIE)) if path.startswith('/api/') else None
    if session:
        async with session.operation_lock:
            # Another request may have deleted the session while this one waited.
            if STORE._s.get(session.sid) is not session and path != '/api/session':
                resp = JSONResponse({'detail': 'Session expired. Please start again.'}, status_code=401)
            else:
                resp = await dispatch(session)
    else:
        resp = await dispatch(None)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Permissions-Policy"] = "camera=(self), microphone=(self), geolocation=()"
    if path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"
    elif not path.startswith(("/vendor/", "/fonts/")) and (path == "/" or path.endswith((".html", ".js", ".css", ".json"))):
        # App shell: always revalidate (ETag -> cheap 304) so a page never mixes new and stale scripts after an update.
        resp.headers["Cache-Control"] = "no-cache"
    resp.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    resp.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    https = _is_https(request)
    if https:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    if path.startswith("/sandbox/"):
        resp.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"
    else:
        resp.headers["Content-Security-Policy"] = CSP + ("; upgrade-insecure-requests" if https else "")
    resp.headers["X-Frame-Options"] = "DENY"
    return resp


def _is_https(request: Request) -> bool:
    """True when the visitor is on HTTPS: real https scheme (via the proxy), or FORCE_HTTPS for non-local hosts.
    Local development on http://127.0.0.1 never gets HSTS / upgrade-insecure-requests / Secure cookies."""
    if request.url.scheme == "https":
        return True
    host = (request.url.hostname or "").lower()
    return config.FORCE_HTTPS and host not in ("127.0.0.1", "localhost", "::1")


def sess_of(request: Request):
    s = STORE.get(request.cookies.get(COOKIE))
    if not s:
        raise HTTPException(401, "Session expired. Please start again.")
    return s


def bilingual_error(code: int, en: str, hi: str):
    raise HTTPException(code, {"en": en, "hi": hi})


# ------------------------------------------------------------------ models
class LangIn(BaseModel):
    lang: str = Field(pattern="^(hi|en|mr)$")


class IntakeIn(BaseModel):
    text: str = Field(min_length=1, max_length=500)


class VentureIn(BaseModel):
    venture: str


class AnswersIn(BaseModel):
    answers: dict[str, str]


class PurposeIn(BaseModel):
    purpose: str


class SchemeIn(BaseModel):
    age_band: str | None = None
    gender: str | None = None
    social_category: str | None = None
    area_type: str | None = None
    loan_band: str | None = None


class FieldIn(BaseModel):
    field: str = Field(max_length=40)
    value: str = Field(max_length=300)
    method: str = Field(pattern="^(manual|ocr_on_device|qr|derived|device_profile)$")
    source: str = Field(max_length=80)


class QRIn(BaseModel):
    qr_text: str = Field(max_length=20000)


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=400)


class TranslationIn(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=80)
    lang: str = Field(pattern='^(en|hi|mr)$')
    private_values: list[str] = Field(default_factory=list, max_length=100)


@app.post('/api/translate')
async def translate_export(body: TranslationIn, request: Request):
    s = sess_of(request)
    if not AI_ALLOWED.get():
        raise HTTPException(403, 'Translation requires cloud AI consent')
    if sum(map(len, body.texts)) > 16000 or any(len(x) > 3000 for x in body.texts + body.private_values):
        raise HTTPException(413, 'Translation batch too large')
    from .agents.translation import translate
    output = await asyncio.to_thread(translate, body.texts, body.lang, s.vault.known_values() + body.private_values)
    if output is None:
        raise HTTPException(503, 'Translation unavailable; please retry later')
    return {'texts': output}


class GenIn(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    key: str | None = Field(default=None, max_length=30, pattern="^[a-z_]*$")


class ProfileIn(BaseModel):
    category: str = Field(max_length=30)
    channel: str = Field(max_length=10)
    state: str | None = Field(default=None, max_length=40)
    city: str | None = Field(default=None, max_length=40)
    staff: str = Field(default="0", max_length=6)
    turnover: str = Field(default="lt20", max_length=6)
    extras_taxable: bool = False
    label: str | None = Field(default=None, max_length=40)


class PlanIn(BaseModel):
    one_time: list[float] = Field(max_length=20)
    monthly: dict[str, float]
    avg_sale: float = Field(gt=0, le=10_000_000)
    sales_per_day: float = Field(ge=0, le=100_000)
    days: int = Field(ge=1, le=31)
    margin: float = Field(gt=0, lt=100)
    own_funds: float = Field(default=0, ge=0, le=1_000_000_000)
    loan: float = Field(default=0, ge=0, le=1_000_000_000)
    rate: float = Field(default=0, ge=0, le=60)
    tenure: int = Field(default=0, ge=0, le=240)


class DemandIn(BaseModel):
    asked: int = Field(ge=0, le=100_000)
    interested: int = Field(ge=0, le=100_000)
    paid: int = Field(ge=0, le=100_000)


class QuoteIn(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    price: float = Field(gt=0, le=1_000_000_000)
    credit_days: int = Field(ge=0, le=365)
    delivery_days: int = Field(ge=0, le=365)
    returns: bool = False


class QuotesIn(BaseModel):
    quotes: list[QuoteIn] = Field(min_length=2, max_length=6)


class KitIn(BaseModel):
    ai: bool = False


class MenuIn(BaseModel):
    cuisines: list[str] = Field(default_factory=list, max_length=4)
    speciality: str | None = Field(default=None, max_length=60)
    veg_only: bool = False


class CatalogueIn(BaseModel):
    budget: float = Field(ge=10000, le=50_000_000)
    discount: float = Field(default=30, ge=0, le=60)


class TermsIn(BaseModel):
    store: str | None = Field(default=None, max_length=60)
    exchange_days: int = Field(default=7, ge=0, le=60)


class LaunchIn(BaseModel):
    store: str | None = Field(default=None, max_length=60)
    highlights: str | None = Field(default=None, max_length=200)


class SubmitIn(BaseModel):
    otp: str = Field(max_length=8)
    confirmation: str = Field(max_length=20)
    accept_declarations: bool = False


class DeskRouteIn(BaseModel):
    text: str = Field(min_length=2, max_length=300)


class DiscoverIn(BaseModel):
    filing_id: str = Field(max_length=40)


class MappingIn(BaseModel):
    mapping: dict[str, str]


class CalendarIn(BaseModel):
    items: list[str] = Field(max_length=10)
    fssai_expiry: str | None = Field(default=None, max_length=10)


# ------------------------------------------------------------------ session & catalog
def vdef(s) -> dict:
    """Venture definition for this session: a curated venture, or one composed from the confirmed profile."""
    if s.venture == "custom":
        if not s.custom:
            raise HTTPException(400, "Confirm your business details first")
        return s.custom
    return VENTURES[s.venture]


def venture_info(s) -> dict | None:
    if not s.venture:
        return None
    v = vdef(s)
    return {"id": s.venture, "icon": v["icon"], "en": v["en"], "hi": v["hi"], "nature": v["nature"], "profile": s.profile}


@app.post("/api/session")
async def new_session(response: Response, request: Request):
    old = request.cookies.get(COOKIE)
    if old and STORE.get(old):
        s = STORE.get(old)
    else:
        if not await STORE.ensure_capacity():
            raise HTTPException(503, "Server is busy. Please try again shortly.")
        s = STORE.create()
        response.set_cookie(COOKIE, s.sid, httponly=True, samesite="strict",
                            secure=_is_https(request), max_age=config.SESSION_IDLE_TTL)
    return {"lang": s.lang, "llm": llm.status(), "voice": voice.enabled(), "dev": config.DEV_MODE, "venture": s.venture, "stage": s.stage}


@app.post("/api/lang")
async def set_lang(body: LangIn, request: Request):
    sess_of(request).lang = body.lang
    return {"ok": True}


def _preview(venture_id: str) -> list[dict]:
    """Three real steps for the landing page example card: a form step, a hands-on step and an automated step."""
    tasks, _ = engine.build_roadmap(venture_id, 0)
    picks = []
    for want in (lambda t: t["form_id"], lambda t: t["tag"] == "offline", lambda t: t["tag"] == "auto"):
        t = next((x for x in tasks if want(x) and x not in picks), None)
        if t:
            picks.append(t)
    return [{"title_en": t["title_en"], "title_hi": t["title_hi"], "tag": t["tag"]} for t in picks]


@app.get("/api/catalog")
async def catalog():
    return {
        "ventures": [{"id": k, "icon": v["icon"], "en": v["en"], "hi": v["hi"], "nature": v["nature"],
                      "counts": engine.build_roadmap(k, 0)[1].detail["counts"], "preview": _preview(k)} for k, v in VENTURES.items()],
        "stages": STAGES,
        "profile_options": {
            "categories": [{"id": k, "en": c["en"], "hi": c["hi"], "sector": c["sector"], "exempt": c["gst"] == "exempt"}
                           for k, c in composer.CATEGORIES.items()],
            "channels": [{"id": k, **v} for k, v in composer.CHANNELS.items()],
            "staff": [{"id": k, **v} for k, v in composer.STAFF.items()],
            "turnover": [{"id": k, **v} for k, v in composer.TURNOVER.items()],
            "states": composer.STATES},
        "purposes": {k: {kk: vv for kk, vv in p.items()} for k, p in PURPOSES.items()},
        "forms": {k: {"title_en": f["title_en"], "title_hi": f["title_hi"], "purpose": f["purpose"],
                      "required": required_vault_fields(k)} for k, f in FORMS.items()},
        "retention": RETENTION_SCHEDULE,
    }


# ------------------------------------------------------------------ intake & readiness
@app.post("/api/intake")
async def intake(body: IntakeIn, request: Request):
    s = sess_of(request)
    known = s.vault.known_values() if not s.vault.shredded else []
    text = redact(body.text, known)   # never keep raw goal text; it may contain PII
    venture, rec = engine.identify_venture(text)
    prof, prec = composer.extract_profile(text)
    if not prof["category"]:
        llm_prof = await asyncio.to_thread(composer.extract_profile_llm, text, known)
        if llm_prof:
            prof = llm_prof
            prec = DecisionRecord(agent="intake", decision=f"draft profile (AI-extracted): category {prof['category']}, channel {prof['channel']}",
                                  inputs_used=["goal_text (redacted)"],
                                  rule_or_method="llm_extraction constrained to fixed categories (keyword rules found no match); user confirms",
                                  explanation_en="I think this is your business. Please check and fix anything that is wrong.",
                                  explanation_hi="मुझे लगता है यह आपका व्यवसाय है। कृपया जाँचें और जो गलत हो उसे ठीक करें।",
                                  confidence=0.6, user_can_override=True)
    # Curated presets win only for their speciality (dairy, copyright) when no specific product category was found.
    # Curated journeys are richer than generic profiles for these core Indian micro-businesses.
    curated_cats = {"dairy", "grocery", "tailoring", "salon", "repair", "coaching"}
    specific = prof["category"] and prof["category"] not in ({"general_retail"} | curated_cats)
    if venture is None and not specific:
        v2, rec2 = await asyncio.to_thread(advisor.suggest_venture_llm, text, known)
        if v2:
            venture, rec = v2, rec2
    suggest = "venture" if venture in ("dairy", "creator", "kirana", "tailoring", "salon", "repair", "coaching") and not specific else ("profile" if prof["category"] else ("venture" if venture else None))
    return {"venture": venture, "decision": s.record(rec), "profile": prof, "profile_decision": s.record(prec), "suggest": suggest,
            "redacted": text != body.text}


@app.post("/api/profile")
async def confirm_profile(body: ProfileIn, request: Request):
    s = sess_of(request)
    p = composer.clean_profile(body.model_dump())
    v, regs, rrec = composer.compose(p)
    s.venture, s.profile, s.custom, s.answers, s.stage = "custom", p, v, {}, None
    s.record(DecisionRecord(agent="user", decision=f"user confirmed business profile: {p['category']} / {p['channel']}",
                            inputs_used=["user choice"], rule_or_method="explicit user confirmation of every profile field",
                            explanation_en=f"You confirmed: {p['label']} ({composer.CHANNELS[p['channel']]['en'].lower()}).",
                            explanation_hi=f"आपने पुष्टि की: {composer.CATEGORIES[p['category']]['hi']} ({composer.CHANNELS[p['channel']]['hi']})।"))
    return {"questions": v["questions"], "venture": venture_info(s), "registrations": regs, "registrations_decision": s.record(rrec)}


@app.post("/api/venture")
async def confirm_venture(body: VentureIn, request: Request):
    s = sess_of(request)
    if body.venture not in VENTURES:
        raise HTTPException(400, "Unknown venture")
    s.venture, s.answers, s.stage, s.profile, s.custom = body.venture, {}, None, None, None
    v = VENTURES[body.venture]
    rec = DecisionRecord(agent="user", decision=f"user confirmed venture = {body.venture}", inputs_used=["user choice"],
                         rule_or_method="explicit user confirmation", explanation_en=f"You chose: {v['en']}.",
                         explanation_hi=f"आपने चुना: {v['hi']}।")
    s.record(rec)
    return {"questions": v["questions"], "venture": {"id": body.venture, "icon": v["icon"], "en": v["en"], "hi": v["hi"],
                                                     "nature": v["nature"]}}


@app.post("/api/assess")
async def assess(body: AnswersIn, request: Request):
    s = sess_of(request)
    if not s.venture:
        raise HTTPException(400, "Choose a venture first")
    vd = vdef(s)
    qs = {q["id"]: {o["value"] for o in q["options"]} for q in vd["questions"]}
    clean = {k: v for k, v in body.answers.items() if k in qs and v in qs[k]}
    s.answers = clean
    stage, rec = engine.assess_readiness(s.venture, clean, vd)
    s.stage = stage
    tasks, trec = engine.build_roadmap(s.venture, stage, vd)
    return {"stage": stage, "stage_name": STAGES[stage], "decision": s.record(rec), "tasks": tasks,
            "task_decision": s.record(trec), "insights": engine.insights(s.venture, vd),
            "forms_unlocked": stage >= 3, "venture": venture_info(s)}


@app.get("/api/state")
async def state(request: Request):
    s = sess_of(request)
    if not s.venture or s.stage is None:
        return {"venture": s.venture, "stage": s.stage}
    vd = vdef(s)
    tasks, _ = engine.build_roadmap(s.venture, s.stage, vd)
    return {"venture": s.venture, "stage": s.stage, "tasks": tasks, "insights": engine.insights(s.venture, vd), "venture_info": venture_info(s), "answers": s.answers, "questions": vd["questions"]}


# ------------------------------------------------------------------ consent & privacy
@app.post("/api/consent")
async def grant_consent(body: PurposeIn, request: Request):
    s = sess_of(request)
    if body.purpose not in PURPOSES:
        raise HTTPException(400, "Unknown purpose")
    if not s.consent.has(body.purpose):
        s.consent.grant(body.purpose)
        AUDIT.append(s.ref, "consent_granted", {"purpose": body.purpose})
    return {"consents": s.consent.to_public()}


@app.post("/api/consent/withdraw")
async def withdraw_consent(body: PurposeIn, request: Request):
    s = sess_of(request)
    uncovered = s.consent.withdraw(body.purpose)
    closed = shots = 0
    for form_id, run in s.forms.items():
        if _spec(s, form_id)["purpose"] == body.purpose:
            c, n = await STORE.clear_form(run)
            closed += c
            shots += n
    gone = s.vault.delete_fields(uncovered)
    rec = make_receipt(s, f"consent_withdrawn:{body.purpose}", gone, False, closed, shots)
    s.receipts.append(rec)
    return {"consents": s.consent.to_public(), "receipt": rec}


@app.get("/api/privacy")
async def privacy(request: Request):
    s = sess_of(request)
    ok, entries = await asyncio.to_thread(AUDIT.verify_chain)
    return {"consents": s.consent.to_public(), "data": s.vault.public_view(), "retention": RETENTION_SCHEDULE,
            "receipts": s.receipts, "audit_chain": {"ok": ok, "entries": entries}}


@app.post("/api/delete-all")
async def delete_all(request: Request, response: Response):
    s = sess_of(request)
    receipt = await STORE.destroy(s.sid, "user_requested")
    response.delete_cookie(COOKIE)
    return {"receipt": receipt}


# ------------------------------------------------------------------ schemes, generators, advisor
@app.post("/api/schemes")
async def schemes(body: SchemeIn, request: Request):
    s = sess_of(request)
    if not s.venture:
        raise HTTPException(400, "Choose a venture first")
    personal = {k: getattr(body, k) for k in ("age_band", "gender", "social_category", "area_type") if getattr(body, k)}
    if personal and not s.consent.has("scheme_eligibility"):
        bilingual_error(403, "Please give consent for scheme checking first.", "कृपया पहले योजना जाँच के लिए सहमति दें।")
    for k, val in personal.items():
        ok, norm, note = validate(k, val)
        if not ok:
            raise HTTPException(400, {"en": f"{k}: {note}", "hi": f"{k}: {note}"})
        s.vault.put(k, norm, Provenance("Your answer", "manual", 1.0, True, note, True, now_iso()))
    if body.loan_band:
        if body.loan_band not in engine.LOAN_BANDS:
            raise HTTPException(400, "Invalid loan band")
        s.loan_band = body.loan_band
    profile = {"venture": s.venture, "stage": s.stage, "loan_band": s.loan_band,
               "existing_business": (s.answers.get("operating") == "yes") if "operating" in s.answers else None,
               "social_category": s.vault.get("social_category"), "gender": s.vault.get("gender"),
               "sector": (s.profile or {}).get("sector"), "category": (s.profile or {}).get("category")}
    results, rec = engine.check_schemes(profile)
    return {"schemes": results, "decision": s.record(rec)}


@app.post("/api/generate/{gen}")
async def generate(gen: str, body: GenIn, request: Request):
    s = sess_of(request)
    if gen not in GENERATORS or not s.venture:
        raise HTTPException(400, "Unknown generator")
    ctx = {"profile": s.profile, "venture_en": vdef(s)["en"]}
    out, rec = await asyncio.to_thread(GENERATORS[gen], s.venture, name=body.name or "", ctx=ctx, key=body.key or "")
    return {"result": out, "decision": s.record(rec) if rec else None}


# ------------------------------------------------------------------ working tools (deterministic; LLM only writes copy)
@app.post("/api/tools/plan")
async def tool_plan(body: PlanIn, request: Request):
    s = sess_of(request)
    if not s.venture:
        raise HTTPException(400, "Choose a venture first")
    monthly = {k: max(0.0, min(float(v), 1e9)) for k, v in body.monthly.items() if k in {m[0] for m in biz_tools.MONTHLY}}
    out, rec = biz_tools.compute_plan({**body.model_dump(), "monthly": monthly, "one_time": [min(max(x, 0), 1e9) for x in body.one_time]})
    s.last_plan = {k: out[k] for k in ("setup", "fixed", "emi", "revenue", "net", "breakeven_per_day", "funding_gap", "verdict")}
    return {"plan": out, "decision": s.record(rec)}


@app.post("/api/tools/demand")
async def tool_demand(body: DemandIn, request: Request):
    s = sess_of(request)
    out, rec = biz_tools.demand(body.asked, body.interested, body.paid)
    return {"result": out, "decision": s.record(rec)}


@app.post("/api/tools/quotes")
async def tool_quotes(body: QuotesIn, request: Request):
    s = sess_of(request)
    known = s.vault.known_values() if not s.vault.shredded else []
    quotes = [{**q.model_dump(), "name": redact(q.name, known)[:40]} for q in body.quotes]
    out, rec = biz_tools.compare_quotes(quotes)
    return {"result": out, "decision": s.record(rec)}


# ------------------------------------------------------------------ starter pack: concrete things this business needs
CURATED_LENS_PROFILE = {
    "food": {"category": "food_outlet", "channel": "both"},
    "ecommerce": {"category": "general_retail", "channel": "online"},
    "dairy": {"category": "dairy", "channel": "shop"},
    "kirana": {"category": "grocery", "channel": "shop"},
    "tailoring": {"category": "tailoring", "channel": "shop"},
    "salon": {"category": "salon", "channel": "shop"},
    "repair": {"category": "repair", "channel": "shop"},
    "coaching": {"category": "coaching", "channel": "shop"},
}


def _starter_ctx(s):
    if not s.venture:
        raise HTTPException(400, "Choose a venture first")
    prof = s.profile
    cat = (prof or {}).get("category") or starter.CURATED_CATEGORY.get(s.venture)
    return prof, cat


@app.get("/api/starter")
async def starter_overview(request: Request):
    """Which starter-pack tools apply to this business (rule: business type and channel)."""
    s = sess_of(request)
    prof, cat = _starter_ctx(s)
    channel = (prof or {}).get("channel") or ("online" if s.venture == "ecommerce" else "shop")
    tools_on = {"lens": cat is not None, "kit": cat is not None, "menu": cat == "food_outlet",
                "catalogue": cat == "books", "rates": cat in starter.RATES,
                "terms": channel in ("shop", "both") and cat not in (None, "poultry", "dairy"), "policies": channel in ("online", "both")}
    from .agents.menu_data import CUISINES, suggest
    return {"category": cat, "label": (prof or {}).get("label") or vdef(s)["en"], "channel": channel, "tools": tools_on,
            "city": (prof or {}).get("city"),
            "cuisines": [{"id": k, "en": v[0], "hi": v[1]} for k, v in CUISINES.items()],
            "suggested_cuisines": suggest(prof, vdef(s)["en"]) if tools_on["menu"] else []}


@app.post("/api/starter/kit")
async def starter_kit(body: KitIn, request: Request):
    s = sess_of(request)
    prof, cat = _starter_ctx(s)
    if not cat:
        raise HTTPException(400, "No starter kit for this business type")
    known = s.vault.known_values() if not s.vault.shredded else []
    out, rec = await asyncio.to_thread(starter.starter_kit, s.venture, prof, known, body.ai)
    return {"result": out, "decision": s.record(rec)}


@app.post("/api/starter/menu")
async def starter_menu(body: MenuIn, request: Request):
    s = sess_of(request)
    _starter_ctx(s)
    known = s.vault.known_values() if not s.vault.shredded else []
    speciality = redact(body.speciality or "", known)
    out, rec = await asyncio.to_thread(starter.menu, body.cuisines, speciality, body.veg_only, known)
    return {"result": out, "decision": s.record(rec)}


@app.post("/api/starter/catalogue")
async def starter_catalogue(body: CatalogueIn, request: Request):
    s = sess_of(request)
    _starter_ctx(s)
    out, rec = starter.book_catalogue(body.budget, body.discount)
    return {"result": out, "decision": s.record(rec)}


@app.post("/api/starter/rates")
async def starter_rates(request: Request):
    s = sess_of(request)
    _prof, cat = _starter_ctx(s)
    out, rec = starter.rate_card(cat or "")
    return {"result": out, "decision": s.record(rec)}


@app.post("/api/starter/terms")
async def starter_terms(body: TermsIn, request: Request):
    s = sess_of(request)
    prof, cat = _starter_ctx(s)
    known = s.vault.known_values() if not s.vault.shredded else []
    store = redact(body.store or "", known)
    label = (prof or {}).get("label") or vdef(s)["en"]
    doc = policy_doc.build_shop_terms(store, cat or "general_retail", label, body.exchange_days)
    rec = DecisionRecord(agent="generator", decision="shop terms and conditions drafted", inputs_used=["business type", "shop name"],
                         rule_or_method="shop_terms_v1: consumer-law basics + clauses specific to this business type, each with its legal basis",
                         explanation_en="Draft only, not legal advice. Fill the [placeholders] and display it at your counter.",
                         explanation_hi="यह केवल ड्राफ़्ट है, कानूनी सलाह नहीं। [खाली जगह] भरें और काउंटर पर लगाएँ।",
                         confidence=0.7, sources=policy_doc.SHOP_SOURCES)
    return {"result": {"kind": "policies", "store": store or "shop", "doc": doc}, "decision": s.record(rec)}


@app.post("/api/starter/lens")
async def starter_lens(request: Request):
    s = sess_of(request)
    prof, cat = _starter_ctx(s)
    p = prof or (composer.clean_profile(CURATED_LENS_PROFILE[s.venture]) if s.venture in CURATED_LENS_PROFILE else None)
    regs = composer.registrations(p)[0] if p else []
    known = s.vault.known_values() if not s.vault.shredded else []
    # curated ventures: use the business name, not its internal id
    out, rec = starter.lens(s.venture, prof, regs, s.last_plan, known, label=vdef(s)["en"].split(" (")[0])
    out["from_plan"] = s.last_plan is not None
    return {"result": out, "decision": s.record(rec)}


@app.post("/api/tools/launch")
async def tool_launch(body: LaunchIn, request: Request):
    s = sess_of(request)
    if not s.venture:
        raise HTTPException(400, "Choose a venture first")
    known = s.vault.known_values() if not s.vault.shredded else []
    store = redact(body.store or "", known)
    hl = redact(body.highlights or "", known)
    out, rec = await asyncio.to_thread(biz_tools.launch_kit, s.profile, vdef(s)["en"], store, hl, known)
    return {"result": out, "decision": s.record(rec)}


@app.post("/api/ask")
async def ask(body: AskIn, request: Request):
    s = sess_of(request)
    if not s.venture:
        raise HTTPException(400, "Choose a venture first")
    res = await asyncio.to_thread(advisor.answer_question, s.venture, body.question, s.lang, s.vault.known_values(), vdef(s))
    res["decision"] = s.record(res["decision"])
    return res


@app.post("/api/copilot")
async def copilot_ask(body: AskIn, request: Request):
    s = sess_of(request)
    if not s.venture:
        raise HTTPException(400, "Choose a venture first")
    known = s.vault.known_values() if not s.vault.shredded else []
    res = await asyncio.to_thread(copilot.ask_copilot, s, body.question, s.lang, known)
    redacted_q = res.pop("redacted_question", "")
    s.copilot_history.append({"q": redacted_q[:200], "tools": res["tools_used"]})
    del s.copilot_history[:-6]
    res["decision"] = s.record(res["decision"])
    return res


# ------------------------------------------------------------------ vault (document intake)
METHOD_CONFIDENCE = {"manual": 0.95, "ocr_on_device": 0.75, "qr": 0.9, "derived": 0.9, "device_profile": 0.95}


@app.post("/api/vault/field")
async def put_field(body: FieldIn, request: Request):
    s = sess_of(request)
    ok, norm, note = validate(body.field, body.value)
    if not ok:
        return {"ok": False, "field": body.field, "note": note}
    conf = METHOD_CONFIDENCE[body.method]
    try:
        s.vault.put(body.field, norm, Provenance(body.source[:80], body.method, conf, True, note,
                                                 body.method in ("manual", "device_profile"), now_iso()))
    except ConsentRequiredError:
        bilingual_error(403, "Consent needed before we can use this information.", "इस जानकारी के उपयोग से पहले सहमति ज़रूरी है।")
    extra = {}
    if body.field == "pincode":
        d, st = pincode_district_state(norm)
        if d:
            extra = {"suggest_district": d, "suggest_state": st}
    return {"ok": True, "field": body.field, "display": s.vault.masked(body.field), "note": note,
            "confidence": conf, "needs_confirmation": conf < config.CONFIDENCE_THRESHOLD, **extra}


@app.post("/api/vault/confirm/{field}")
async def confirm_field(field: str, request: Request):
    s = sess_of(request)
    s.vault.confirm(field)
    return {"ok": True}


@app.post("/api/vault/aadhaar-qr")
async def aadhaar_qr_intake(body: QRIn, request: Request):
    s = sess_of(request)
    t = (body.qr_text or "").strip()
    if aadhaar_qr.is_digilocker_qr(t):
        log.info("aadhaar_qr rejected: digilocker_qr (%d chars)", len(t))
        return {
            "ok": False,
            "reason": "digilocker_qr",
            "note": "This is a DigiLocker QR code — DigiLocker encrypts it so only the DigiLocker app can read it. "
                    "Upload a photo of your physical Aadhaar card, e-Aadhaar (from myaadhaar.uidai.gov.in / mAadhaar), "
                    "or the DigiLocker Aadhaar card screen showing your printed name and address.",
            "note_hi": "यह DigiLocker का QR कोड है — DigiLocker इसे एन्क्रिप्ट रखता है ताकि केवल DigiLocker ऐप ही पढ़ सके। "
                       "कृपया अपने असली आधार कार्ड, ई-आधार (myaadhaar.uidai.gov.in / mAadhaar), या नाम व पते वाले आधार कार्ड स्क्रीनशॉट की फ़ोटो अपलोड करें।",
        }
    try:
        r = aadhaar_qr.decode(t)
    except aadhaar_qr.QRDecodeError as exc:
        # Reason code only — never the QR content (PII-free logs).
        kind = "not_aadhaar" if not (t.isdigit() or t.startswith("<")) else "bad_payload"
        log.info("aadhaar_qr rejected: %s (%s, %d chars)", kind, type(exc).__name__, len(t))
        return {"ok": False, "reason": kind, "note": str(exc),
                "note_hi": "यह आधार का सुरक्षित QR नहीं लगता — कार्ड या ई-आधार पर बड़ा QR कोड स्कैन करें।"}
    except Exception:
        log.info("aadhaar_qr rejected: unreadable (%d chars)", len(t))
        return {"ok": False, "reason": "bad_payload", "note": "This QR could not be decoded as an Aadhaar QR.",
                "note_hi": "यह QR आधार QR के रूप में नहीं पढ़ा जा सका।"}
    if r["signature"] == "invalid":
        log.info("aadhaar_qr rejected: signature_invalid (%s)", r["format"])
        return {"ok": False, "reason": "signature_invalid",
                "note": "The QR was read, but its UIDAI signature does not match. Sample or demo Aadhaar images (from the internet) "
                        "and edited cards fail this check, so the data is not used.",
                "note_hi": "QR पढ़ा गया, पर उसका UIDAI हस्ताक्षर मेल नहीं खाता। इंटरनेट के सैंपल/डेमो आधार और बदले हुए कार्ड इस जाँच में फ़ेल होते हैं, इसलिए जानकारी इस्तेमाल नहीं की गई।"}
    conf, src = aadhaar_qr.confidence_for(r), aadhaar_qr.source_label(r)
    stored, notes = [], {}
    for f in ("name", "dob", "gender", "address_line", "district", "state", "pincode"):
        val = r.get(f)
        if not val:
            continue
        ok, norm, note = validate(f, val)
        if f == "state" and not ok:
            ok, norm, note = True, "Other", f"State '{val}' mapped to 'Other' — please check."
        # Data minimisation: only store fields an active consent covers; silently drop the rest.
        if ok and s.consent.allows(f):
            s.vault.put(f, norm, Provenance(src, "qr", conf, True, note, False, now_iso()))
            stored.append(f)
        notes[f] = note
    if not stored:
        bilingual_error(403, "Consent needed first.", "पहले सहमति ज़रूरी है।")
    if r.get("aadhaar_last4") and s.consent.allows("aadhaar_last4_qr"):
        s.vault.put("aadhaar_last4_qr", r["aadhaar_last4"], Provenance(src, "qr", conf, True, "From QR reference id", False, now_iso()))
    if r.get("aadhaar_full") and s.consent.allows("aadhaar"):
        ok, norm, note = validate("aadhaar", r["aadhaar_full"])
        if ok:
            s.vault.put("aadhaar", norm, Provenance(src, "qr", conf, True, note, False, now_iso()))
            stored.append("aadhaar")
    needs_aadhaar_input = s.consent.allows("aadhaar") and "aadhaar" not in stored
    extra_en = " The full Aadhaar number is not inside the Secure QR — please type it; we check it against the last 4 digits." if needs_aadhaar_input else ""
    extra_hi = " पूरा आधार नंबर Secure QR में नहीं होता — कृपया टाइप करें; हम आख़िरी 4 अंकों से मिलान करेंगे।" if needs_aadhaar_input else ""
    rec = DecisionRecord(agent="document_agent", decision=f"aadhaar qr decoded: signature {r['signature']}",
                         inputs_used=[f"format: {r['format']}", f"fields stored: {len(stored)}"],
                         rule_or_method="UIDAI Secure QR spec: decimal -> bytes -> gzip -> 0xFF-separated fields; RSA-SHA256 signature",
                         explanation_en=f"Read {len(stored)} details from your Aadhaar QR ({src}).{extra_en}",
                         explanation_hi=f"आपके आधार QR से {len(stored)} जानकारियाँ पढ़ीं।{extra_hi}",
                         confidence=conf)
    return {"ok": True, "stored": stored, "signature": r["signature"], "source": src,
            "data": s.vault.public_view(), "decision": s.record(rec)}


@app.get("/api/vault")
async def vault_view(request: Request):
    return {"data": sess_of(request).vault.public_view()}


# ------------------------------------------------------------------ forms
def _spec(s, form_id):
    if form_id in s.custom_specs:
        return s.custom_specs[form_id]
    if form_id in FORMS:
        return FORMS[form_id]
    raise HTTPException(404, "Unknown form")


def _required(spec) -> list[str]:
    return list(dict.fromkeys(f["field"] for f in spec["fields"] if f.get("field") and f.get("required")))


def _form_gate(s, form_id):
    spec = _spec(s, form_id)
    if not s.desk and (s.stage is None or s.stage < 3):
        bilingual_error(403, "Forms unlock at stage 3 (Ready to register). Finish the earlier steps first.",
                        "फ़ॉर्म चरण 3 (पंजीकरण के लिए तैयार) पर खुलते हैं। पहले के कदम पूरे करें।")
    if not s.consent.has(spec["purpose"]):
        bilingual_error(403, "Please give consent for this form first.", "कृपया पहले इस फ़ॉर्म के लिए सहमति दें।")
    return spec


def _form_public(run: FormRun, spec=None):
    return {"form_id": run.form_id, "status": run.status, "trace": run.trace, "screenshot": run.screenshot_b64,
            "report": report_mod.public_report(run.report), "verification": run.verification, "ack": run.ack,
            "error": run.error, "declarations": [d["label"] for d in (spec or {}).get("declarations", [])]}


@app.post("/api/forms/{form_id}/fill")
async def fill(form_id: str, request: Request):
    s = sess_of(request)
    spec = _form_gate(s, form_id)
    if form_id in FORMS:
        _run_derive(s, spec, form_id)
    missing = [f for f in _required(spec) if not s.vault.has(f)]
    if missing:
        return JSONResponse({"ok": False, "missing": missing}, status_code=409)
    run = s.forms.get(form_id)
    if run and run.status == "filling":
        return {"ok": True, "status": "filling"}
    if run:
        await STORE.clear_form(run)
    run = s.forms[form_id] = FormRun(form_id)
    run.status = "filling"

    async def job():
        try:
            async with s.operation_lock:
                if s.vault.shredded or not s.consent.has(spec['purpose']):
                    return
                async with BROWSER_SLOTS:
                    rec = await form_agent.fill_form(s, form_id, spec=spec)
                s.record(rec)
                if run.status == "filled":
                    used_spec = run.effective_spec or spec
                    run.status = "verifying"
                    run.report = report_mod.build_report(s, form_id, used_spec)
                    _, vrec = await verifier.verify(s, form_id, "after_fill", used_spec)
                    s.record(vrec)
        except Exception as exc:
            log.warning("form job failed: %s", type(exc).__name__)  # no traceback: it could echo values
            run.status, run.error = "error", f"{type(exc).__name__}: could not run the secure browser"

    run.task = asyncio.create_task(job())
    return {"ok": True, "status": "filling"}


# ------------------------------------------------------------------ fields Hetu works out itself + copy-paste guide for the real portal
PERSONAL_FIELDS = {"aadhaar", "pan", "pan_name", "name", "mobile", "email", "account_number", "ifsc", "address_line", "dob", "gender",
                   "social_category", "pincode"}


def _derive_inputs(s):
    from .forms import derive as derive_mod
    prof = s.profile
    p = prof or (composer.clean_profile(CURATED_LENS_PROFILE[s.venture]) if s.venture in CURATED_LENS_PROFILE else None)
    regs = composer.registrations(p)[0] if p else []
    items = starter.kit_items(s.venture, prof) if s.venture else []
    kit_mid = {sec["id"]: sec["mid"] for sec in starter.kit_totals(items)["sections"]} if items else None
    return derive_mod, p, regs, kit_mid


def _run_derive(s, spec, form_id) -> list[dict]:
    """Store every value Hetu can work out for this form (never overwrites what the user gave)."""
    derive_mod, p, regs, kit_mid = _derive_inputs(s)
    wanted = {f["field"] for f in spec["fields"] if f.get("field")}
    done = []
    for field, value, conf, rule in derive_mod.derive(form_id, s.venture or "", s.profile or p, regs, s.last_plan, kit_mid, s.answers, s.vault.get):
        if field not in wanted or s.vault.has(field) or not s.consent.allows(field):
            continue
        ok, norm, note = validate(field, value)
        if not ok:
            continue
        if field == "turnover" and not s.profile and rule.startswith("Middle of the yearly sales band"):
            # Curated journeys never asked for a sales band: say what the number really is.
            rule = "Typical yearly sales for a small business like yours (Hetu's estimate — change it to your own figure)"
        s.vault.put(field, norm, Provenance("Worked out by Hetu: " + rule, "derived", conf, True, note, False, now_iso()))
        done.append({"field": field, "rule": rule, "confidence": conf})
    return done


@app.post("/api/forms/{form_id}/derive")
async def form_derive(form_id: str, request: Request):
    """Fill every field Hetu can work out from the profile, registration rules, plan and starter kit (method 'derived')."""
    s = sess_of(request)
    spec = _form_gate(s, form_id)
    done = _run_derive(s, spec, form_id)
    left = [f for f in _required(spec) if not s.vault.has(f)]
    if not done and form_id in s.derive_logged:
        # Re-derived after the user typed a field but nothing new was worked out: no new decision, so no log entry.
        return {"derived": done, "left": left, "data": s.vault.public_view(), "decision": None}
    s.derive_logged.add(form_id)
    rec = DecisionRecord(agent="form_deriver", decision=f"{form_id}: {len(done)} fields worked out by Hetu; {len(left)} left for you",
                         inputs_used=["business profile", "registration rules", "plan (if made)", "starter kit", "readiness answers"],
                         rule_or_method="derive_v1: " + "; ".join(f"{d['field']} ← {d['rule']}" for d in done)[:900],
                         explanation_en=f"Hetu filled {len(done)} fields from what it already knows (codes, types, reasons). Fields marked "
                                        "'please confirm' are Hetu's best judgement — check them. You only type the {0} personal details left.".format(len(left)),
                         explanation_hi=f"हेतु ने जो पहले से पता है उससे {len(done)} फ़ील्ड भरे (कोड, प्रकार, कारण)। 'कृपया पुष्टि करें' वाले फ़ील्ड "
                                        f"हेतु का अनुमान हैं — जाँचें। आपको केवल बची {len(left)} निजी जानकारी टाइप करनी है।",
                         confidence=0.8, user_can_override=True)
    return {"derived": done, "left": left, "data": s.vault.public_view(), "decision": s.record(rec)}


@app.get("/api/forms/{form_id}/guide")
async def form_guide(form_id: str, request: Request):
    """Copy-paste guide for the REAL portal, in the portal's item order. Personal values stay masked (the user knows them)."""
    s = sess_of(request)
    spec = _form_gate(s, form_id)
    rows = []
    for f in spec["fields"]:
        field = f.get("field")
        if f.get("constant") is not None:
            val, src, copy = f["constant"], "Rule: " + f.get("rule_en", ""), True
        else:
            p = s.vault.provenance(field)
            personal = field in PERSONAL_FIELDS
            raw = s.vault.get(field)
            val = (s.vault.masked(field) if personal else raw) if raw is not None else None
            src, copy = (p.source if p else "Not given yet"), (raw is not None and not personal)
        rows.append({"item": f.get("item", ""), "label_en": f["label_en"], "label_hi": f["label_hi"], "value": val, "copy": copy,
                     "personal": field in PERSONAL_FIELDS, "source": src})
    return {"title_en": spec["title_en"], "portal": spec.get("portal"), "rows": rows}


@app.get("/api/forms/{form_id}")
async def form_status(form_id: str, request: Request):
    s = sess_of(request)
    run = s.forms.get(form_id)
    if not run:
        return {"form_id": form_id, "status": "idle"}
    return _form_public(run, _spec(s, form_id))


@app.post("/api/forms/{form_id}/verify")
async def form_verify(form_id: str, request: Request):
    s = sess_of(request)
    run = s.forms.get(form_id)
    if not run or not run.page:
        raise HTTPException(400, "Form is not open")
    spec = run.effective_spec or _spec(s, form_id)
    _, rec = await verifier.verify(s, form_id, "manual_recheck", spec)
    s.record(rec)
    return _form_public(run, spec)


@app.post("/api/forms/{form_id}/submit")
async def form_submit(form_id: str, body: SubmitIn, request: Request):
    """User-initiated submission. Re-verifies immediately before acting."""
    s = sess_of(request)
    base_spec = _form_gate(s, form_id)
    run = s.forms.get(form_id)
    if not run or not run.page:
        raise HTTPException(400, "Form is not open")
    spec = run.effective_spec or base_spec
    if body.confirmation.strip().upper() not in ("SUBMIT", "जमा", "सबमिट"):
        bilingual_error(400, "Type SUBMIT to confirm.", "पुष्टि के लिए 'जमा' लिखें।")
    _, vrec = await verifier.verify(s, form_id, "pre_submit", spec)
    s.record(vrec)
    if run.status != "verified":
        return JSONResponse({"ok": False, **_form_public(run, spec)}, status_code=409)
    try:
        out = await user_actions.submit_by_user(run, form_id, body.otp, spec, body.accept_declarations, vault=s.vault)
    except user_actions.UserActionError as exc:
        raise HTTPException(400, str(exc))
    if out["portal_error"] or not out["ack"]:
        run.screenshot_b64 = out["screenshot_b64"]
        return JSONResponse({"ok": False, "portal_error": out["portal_error"] or "No acknowledgment", **_form_public(run, spec)}, status_code=422)
    run.ack, run.status, run.screenshot_b64 = out["ack"], "submitted", out["screenshot_b64"]
    s.record(DecisionRecord(agent="user", decision=f"{form_id} submitted by user",
                            inputs_used=["user OTP", "confirmation phrase"] + (["declarations accepted by user"] if spec.get("declarations") else []),
                            rule_or_method="user-only action after verifier PASS", explanation_en="You submitted the form yourself.",
                            explanation_hi="आपने खुद फ़ॉर्म जमा किया।"))
    # Purpose limitation: this form's purpose is fulfilled -> withdraw consent -> delete data no other form needs.
    uncovered = s.consent.withdraw(spec["purpose"])
    gone = s.vault.delete_fields(uncovered)
    closed, shots = await STORE.clear_form(run)
    receipt = make_receipt(s, f"form_submitted:{form_id}", gone, False, closed, shots)
    s.receipts.append(receipt)
    pub = _form_public(run, spec)
    run.screenshot_b64 = None  # final screenshot returned once, then dropped from memory
    return {"ok": True, **pub, "receipt": receipt}


@app.post("/api/dev/tamper/{form_id}")
async def dev_tamper(form_id: str, request: Request):
    """DEMO ONLY: simulates a page changing a value after filling, to show the verifier blocking submit."""
    if not config.DEV_MODE:
        raise HTTPException(404)
    s = sess_of(request)
    run = s.forms.get(form_id)
    if not run or not run.page:
        raise HTTPException(400, "Form is not open")
    spec = _spec(s, form_id)
    sel = next(f["selector"] for f in spec["fields"] if f["kind"] == "text")
    await run.page.evaluate("(s) => { const el = document.querySelector(s); el.value = el.value.slice(0, -1) + 'X'; }", sel)
    _, rec = await verifier.verify(s, form_id, "manual_recheck", spec)
    s.record(rec)
    return _form_public(run, spec)


# ------------------------------------------------------------------ voice (Gnani), proxied so the key stays server-side
class TTSIn(BaseModel):
    text: str = Field(min_length=1, max_length=600)


@app.post("/api/voice/stt")
async def voice_stt(request: Request):
    s = sess_of(request)
    if not voice.enabled():
        raise HTTPException(503, "Voice service not configured")
    if not VOICE_ALLOWED.get():
        raise HTTPException(403, "Speech consent required")
    if request.headers.get("content-type", "").split(";")[0] != "audio/wav":
        raise HTTPException(415, "Send audio/wav")
    audio = await request.body()
    if len(audio) > config.VOICE_MAX_BYTES:
        raise HTTPException(413, "Recording too long")
    try:
        text = await asyncio.to_thread(voice.transcribe, audio, s.lang)
    except voice.VoiceError:
        bilingual_error(502, "Could not understand the recording. Please try again or type.",
                        "रिकॉर्डिंग समझ नहीं आई। फिर कोशिश करें या लिखें।")
    finally:
        del audio                        # never kept
    return {"text": text}


@app.post("/api/voice/tts")
async def voice_tts(body: TTSIn, request: Request):
    s = sess_of(request)
    if not voice.enabled():
        raise HTTPException(503, "Voice service not configured")
    if not VOICE_ALLOWED.get():
        raise HTTPException(403, "Speech consent required")
    try:
        audio = await asyncio.to_thread(voice.synthesize, redact(body.text, s.vault.known_values()), s.lang)
    except voice.VoiceError:
        raise HTTPException(502, "Speech failed")
    return Response(content=audio, media_type="audio/wav", headers={"Cache-Control": "no-store"})


# ------------------------------------------------------------------ Filing Desk (existing businesses)
@app.get("/api/desk/filings")
async def desk_filings(request: Request):
    sess_of(request)
    return {"filings": [filings.public_filing(f) for f in filings.FILINGS], "calendar_rules": filings.CAL_RULES}


@app.post("/api/desk/start")
async def desk_start(request: Request):
    s = sess_of(request)
    s.desk = True
    rec = DecisionRecord(agent="user", decision="filing desk: user declared an existing business", inputs_used=["user choice"],
                         rule_or_method="explicit user declaration; readiness questions skipped for existing businesses",
                         explanation_en="You told Hetu your business already exists, so the readiness questions are skipped and the Filing Desk is open.",
                         explanation_hi="आपने बताया कि आपका व्यवसाय पहले से है, इसलिए तैयारी के सवाल छोड़े गए और फ़ाइलिंग डेस्क खुला है।",
                         explanation_mr="तुमचा व्यवसाय आधीपासून आहे असे तुम्ही सांगितले, म्हणून तयारीचे प्रश्न वगळले आणि फाइलिंग डेस्क उघडला.")
    return {"ok": True, "decision": s.record(rec)}


@app.post("/api/desk/route")
async def desk_route(body: DeskRouteIn, request: Request):
    s = sess_of(request)
    text = redact(body.text, s.vault.known_values() if not s.vault.shredded else [])
    matched, rec = filings.route(text)
    return {"filings": matched, "decision": s.record(rec)}


@app.post("/api/generic/discover")
async def generic_discover(body: DiscoverIn, request: Request):
    s = sess_of(request)
    if not s.desk:
        bilingual_error(403, "Open the Filing Desk first.", "पहले फ़ाइलिंग डेस्क खोलें।")
    f = next((x for x in filings.FILINGS if x["id"] == body.filing_id and x["action"] == "fill_generic"), None)
    if not f:
        raise HTTPException(404, "Unknown filing")
    url = config.BASE_URL + f["url_path"]
    try:
        async with BROWSER_SLOTS:
            found = await generic_form.discover(url)
    except guards.GuardViolation:
        bilingual_error(403, "That address is not on the allowed list.", "यह पता अनुमति-सूची में नहीं है।")
    s.generic = found
    rows, rec = await asyncio.to_thread(generic_form.propose_mapping, found, s.vault.known_values())
    return {"title": found["title"], "rows": rows, "declarations": [d["label"] for d in found["declarations"]],
            "fields": generic_form.GENERIC_FIELDS, "decision": s.record(rec)}


@app.post("/api/generic/confirm")
async def generic_confirm(body: MappingIn, request: Request):
    s = sess_of(request)
    if not s.generic:
        raise HTTPException(400, "Discover a form first")
    try:
        spec = generic_form.build_spec(s.generic, body.mapping)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    if not spec["fields"]:
        bilingual_error(400, "Map at least one field.", "कम से कम एक फ़ील्ड चुनें।")
    s.custom_specs["generic"] = spec
    rec = DecisionRecord(agent="user", decision=f"user confirmed mapping for {len(spec['fields'])} fields",
                         inputs_used=[f"fields: {len(spec['fields'])}", f"declarations: {len(spec['declarations'])}"],
                         rule_or_method="explicit user confirmation of every field mapping",
                         explanation_en="You confirmed which of your details goes into each field.",
                         explanation_hi="आपने पुष्टि की कि आपकी कौन सी जानकारी किस फ़ील्ड में जाएगी।",
                         explanation_mr="तुमची कोणती माहिती कोणत्या क्षेत्रात जाईल याची तुम्ही पुष्टी केली.")
    s.record(rec)
    return {"form_id": "generic", "title_en": spec["title_en"], "title_hi": spec["title_hi"], "purpose": spec["purpose"],
            "required": _required(spec), "declarations": [d["label"] for d in spec["declarations"]]}


@app.post("/api/calendar")
async def compliance_calendar(body: CalendarIn, request: Request):
    from datetime import date
    s = sess_of(request)
    items = [i for i in body.items if i in filings.CAL_RULES]
    expiry = None
    if body.fssai_expiry:
        try:
            expiry = date.fromisoformat(body.fssai_expiry)
        except ValueError:
            raise HTTPException(400, "Invalid date")
    rows, rec = filings.calendar(items, date.today(), expiry)
    return {"events": rows, "decision": s.record(rec)}


# ------------------------------------------------------------------ explainability
@app.get("/api/decisions")
async def decisions(request: Request):
    return {"decisions": [d.to_dict() for d in sess_of(request).decisions]}


@app.get("/api/health")
async def health():
    ok, n = await asyncio.to_thread(AUDIT.verify_chain)
    return {"ok": True, "llm_enabled": llm.status()["enabled"], "audit_chain_ok": ok}


app.mount("/sandbox", StaticFiles(directory=config.SANDBOX_DIR, html=True), name="sandbox")
app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
