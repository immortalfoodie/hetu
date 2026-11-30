"""In-memory session store with retention enforcement.

Nothing personal is persisted to disk. A session is destroyed (vault key shredded, browser context
closed, screenshots dropped) when: the user taps Delete, the session is idle for SESSION_IDLE_TTL,
or the server restarts. Every deletion emits a PII-free deletion receipt.
"""
import asyncio
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import config
from .security.consent import ConsentLedger
from .security.vault import PIIVault
from .xai.decision import AUDIT, DecisionRecord, audit_view, new_ref

RETENTION_SCHEDULE = [
    {"data_en": "Photos of your documents", "data_hi": "आपके दस्तावेज़ों की फ़ोटो",
     "rule_en": "Never uploaded — read on your phone, then discarded", "rule_hi": "कभी अपलोड नहीं — आपके फ़ोन पर पढ़ी जाती हैं, फिर हटा दी जाती हैं"},
    {"data_en": "Full Aadhaar number", "data_hi": "पूरा आधार नंबर",
     "rule_en": "Encrypted in memory only; deleted right after the Udyam form is submitted or the session ends", "rule_hi": "केवल मेमोरी में एन्क्रिप्टेड; उद्यम फ़ॉर्म जमा होते ही या सत्र खत्म होते ही मिटाया जाता है"},
    {"data_en": "PAN, address, bank details", "data_hi": "पैन, पता, बैंक विवरण",
     "rule_en": "Deleted when no remaining form needs them, or at session end", "rule_hi": "जब किसी बचे फ़ॉर्म को ज़रूरत न हो, या सत्र के अंत में मिटाए जाते हैं"},
    {"data_en": "Browser used to fill forms (cookies, cache)", "data_hi": "फ़ॉर्म भरने वाला ब्राउज़र (कुकीज़, कैश)",
     "rule_en": "Fresh for every form; destroyed after submission or session end", "rule_hi": "हर फ़ॉर्म के लिए नया; जमा होने या सत्र खत्म होने पर नष्ट"},
    {"data_en": "Screenshots of filled forms", "data_hi": "भरे फ़ॉर्म के स्क्रीनशॉट",
     "rule_en": "Memory only; deleted with the session", "rule_hi": "केवल मेमोरी में; सत्र के साथ मिटाए जाते हैं"},
    {"data_en": "Whole session", "data_hi": "पूरा सत्र",
     "rule_en": f"Auto-deleted after {config.SESSION_IDLE_TTL // 60} minutes of inactivity", "rule_hi": f"{config.SESSION_IDLE_TTL // 60} मिनट निष्क्रियता के बाद अपने-आप मिटाया जाता है"},
    {"data_en": "Audit log (decisions, no personal data)", "data_hi": "ऑडिट लॉग (फ़ैसले, कोई व्यक्तिगत डेटा नहीं)",
     "rule_en": "Kept for accountability; verified PII-free on every write", "rule_hi": "जवाबदेही के लिए रखा जाता है; हर बार जाँचा जाता है कि इसमें व्यक्तिगत डेटा नहीं"},
]


@dataclass
class FormRun:
    form_id: str
    status: str = "idle"          # idle | filling | filled | verifying | verified | blocked | submitted | error
    trace: list = field(default_factory=list)
    screenshot_b64: str | None = None
    report: dict | None = None
    verification: dict | None = None
    effective_spec: dict | None = None
    ack: str | None = None
    error: str | None = None
    context: object = None        # Playwright BrowserContext
    page: object = None
    task: object = None


@dataclass
class Session:
    sid: str
    operation_lock: object = field(default_factory=asyncio.Lock)
    ref: str = field(default_factory=lambda: new_ref("s_"))
    created: float = field(default_factory=time.time)
    last_active: float = field(default_factory=time.time)
    lang: str = "en"
    venture: str | None = None
    answers: dict = field(default_factory=dict)
    stage: int | None = None
    loan_band: str | None = None
    decisions: list = field(default_factory=list)
    consent: ConsentLedger = field(default_factory=ConsentLedger)
    vault: PIIVault = None
    forms: dict = field(default_factory=dict)
    receipts: list = field(default_factory=list)
    desk: bool = False                                   # existing business using the Filing Desk
    custom_specs: dict = field(default_factory=dict)     # form_id -> spec built by the generic mapper
    generic: dict | None = None                          # last discovery result (server-side only)
    profile: dict | None = None                          # confirmed business profile (enums only, no PII) for "custom" ventures
    custom: dict | None = None                           # composed venture definition built from the profile
    last_plan: dict | None = None                        # last plan-calculator result (numbers only, no PII) for the reality lens
    derive_logged: set = field(default_factory=set)      # forms whose "worked out by Hetu" summary is already in the decision log
    copilot_history: list = field(default_factory=list)  # last redacted Q&A turns (no PII)

    def __post_init__(self):
        if self.vault is None:
            self.vault = PIIVault(self.consent)

    def record(self, rec: DecisionRecord) -> dict:
        self.decisions.append(rec)
        AUDIT.append(self.ref, "decision", audit_view(rec))
        return rec.to_dict()


def make_receipt(sess: Session, reason: str, deleted_fields: list[str], shredded: bool,
                 contexts_closed: int, screenshots: int) -> dict:
    r = {"receipt_id": new_ref("rcpt_"), "at": datetime.now(timezone.utc).isoformat(), "reason": reason,
         "deleted_fields": deleted_fields, "vault_key_destroyed": shredded,
         "browser_contexts_closed": contexts_closed, "screenshots_deleted": screenshots}
    AUDIT.append(sess.ref, "deletion_receipt", r)
    return r


class SessionStore:
    def __init__(self):
        self._s: dict[str, Session] = {}

    def create(self) -> Session:
        sid = secrets.token_urlsafe(32)
        s = Session(sid=sid)
        self._s[sid] = s
        AUDIT.append(s.ref, "session_created", {})
        return s

    def get(self, sid: str | None) -> Session | None:
        s = self._s.get(sid or "")
        if s and time.time() - s.last_active > config.SESSION_IDLE_TTL:
            return None  # leave expired sessions for the janitor; never revive them
        if s:
            s.last_active = time.time()
        return s

    async def close_form_browser(self, run: FormRun) -> int:
        closed = 0
        if run.context is not None:
            try:
                await run.context.close()
            except Exception:
                pass
            closed = 1
        run.context = None
        run.page = None
        if closed:
            from .agents import form_agent
            form_agent.BROWSERS.mark_used()
        return closed

    async def clear_form(self, run: FormRun) -> tuple[int, int]:
        task = run.task
        if task and task is not asyncio.current_task() and not task.done():
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
        run.task = None
        shots = int(bool(run.screenshot_b64))
        closed = await self.close_form_browser(run)
        run.screenshot_b64 = run.report = run.verification = run.effective_spec = None
        run.trace.clear()
        run.error = None
        if run.status != "submitted":
            run.status = "idle"
        return closed, shots

    async def destroy(self, sid: str, reason: str) -> dict | None:
        s = self._s.pop(sid, None)
        if not s:
            return None
        closed = 0
        shots = 0
        for run in s.forms.values():
            c, n = await self.clear_form(run)
            closed += c
            shots += n
        deleted = s.vault.shred()
        return make_receipt(s, reason, deleted, True, closed, shots)

    async def purge_idle_forms(self) -> list[dict]:
        """Close open form browser contexts on idle sessions so Chromium slots are reclaimed quickly."""
        now = time.time()
        candidates = [
            s for s in list(self._s.values())
            if now - s.last_active > config.FORM_IDLE_TTL
            and any(r.context is not None and r.status not in ("filling", "verifying") for r in s.forms.values())
        ]
        receipts = []
        for s in candidates:
            async with s.operation_lock:
                if self._s.get(s.sid) is not s or time.time() - s.last_active <= config.FORM_IDLE_TTL:
                    continue
                for run in list(s.forms.values()):
                    if run.context is not None and run.status not in ("filling", "verifying"):
                        closed, shots = await self.clear_form(run)
                        run.error = "Form preview timed out to free browser memory; tap Fill the form again."
                        receipt = make_receipt(s, f"form_idle_timeout:{run.form_id}", [], False, closed, shots)
                        s.receipts.append(receipt)
                        receipts.append(receipt)
        return receipts

    async def purge_expired(self) -> list[dict]:
        now = time.time()
        expired = [s for s in list(self._s.values()) if now - s.last_active > config.SESSION_IDLE_TTL]
        receipts = []
        for s in expired:
            async with s.operation_lock:
                if time.time() - s.last_active > config.SESSION_IDLE_TTL:
                    receipt = await self.destroy(s.sid, "idle_timeout")
                    if receipt:
                        receipts.append(receipt)
        return receipts

    async def ensure_capacity(self) -> bool:
        """Keep total in-memory sessions under MAX_SESSIONS to prevent OOM on small hosts."""
        if len(self._s) < config.MAX_SESSIONS:
            return True
        await self.purge_expired()
        if len(self._s) < config.MAX_SESSIONS:
            return True
        idle = [s for s in list(self._s.values()) if all(r.context is None for r in s.forms.values())]
        if idle:
            oldest = min(idle, key=lambda s: s.last_active)
            async with oldest.operation_lock:
                if self._s.get(oldest.sid) is oldest and all(r.context is None for r in oldest.forms.values()):
                    await self.destroy(oldest.sid, "capacity_eviction")
        return len(self._s) < config.MAX_SESSIONS

    def count(self) -> int:
        return len(self._s)


STORE = SessionStore()
