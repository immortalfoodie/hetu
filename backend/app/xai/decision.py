"""Decision Records and the tamper-evident audit log.

Every decision any agent makes produces a DecisionRecord. Records are:
  - shown to the user (timeline, "Why?" buttons),
  - appended to a hash-chained audit log on disk (PII-free by construction; enforced by assert_no_pii).
"""
import hashlib
import json
import secrets
import string
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from .. import config
from ..security.pii import assert_no_pii

def new_ref(prefix: str, n: int = 10) -> str:
    """Letters-only random reference (cannot be mistaken for a phone/account number)."""
    return prefix + "".join(secrets.choice(string.ascii_lowercase) for _ in range(n))


def audit_view(rec: "DecisionRecord") -> dict:
    """What goes to the on-disk audit log: decision + rule + input *names* only (no input values)."""
    return {"decision_id": rec.decision_id, "agent": rec.agent, "decision": rec.decision,
            "rule_or_method": rec.rule_or_method, "confidence": rec.confidence,
            "inputs": [i.split(":")[0].strip() for i in rec.inputs_used], "timestamp": rec.timestamp}


REQUIRED_FIELDS = ("decision_id", "agent", "decision", "inputs_used", "rule_or_method",
                   "explanation_en", "explanation_hi", "confidence", "sources", "timestamp")


@dataclass
class DecisionRecord:
    agent: str
    decision: str
    inputs_used: list[str]
    rule_or_method: str
    explanation_en: str
    explanation_hi: str
    confidence: float = 1.0
    sources: list[dict] = field(default_factory=list)   # [{"title":..., "url":...}]
    counterfactual_en: str | None = None
    counterfactual_hi: str | None = None
    explanation_mr: str | None = None
    counterfactual_mr: str | None = None
    detail: dict = field(default_factory=dict)
    user_can_override: bool = False
    decision_id: str = field(default_factory=lambda: new_ref("dr_"))
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict:
        return asdict(self)

    def is_complete(self) -> bool:
        d = self.to_dict()
        return all(d.get(k) not in (None, "") for k in REQUIRED_FIELDS) and isinstance(d["inputs_used"], list)


class AuditLog:
    """Append-only JSONL log; each entry stores the SHA-256 of the previous entry (hash chain)."""

    def __init__(self, path=config.AUDIT_LOG_PATH):
        self.path = path
        self._lock = threading.Lock()
        self._last = self._read_last_hash()

    def _read_last_hash(self) -> str:
        if not self.path.exists():
            return "0" * 64
        last = "0" * 64
        with open(self.path, "r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    last = json.loads(line)["entry_hash"]
        return last

    def append(self, session_ref: str, kind: str, payload: dict) -> str:
        body = json.dumps({"session_ref": session_ref, "kind": kind, "payload": payload},
                          ensure_ascii=False, sort_keys=True)
        assert_no_pii(body, "audit log")  # hard guarantee: audit log is PII-free
        with self._lock:
            # Re-read the chain tip from disk so a second writer (e.g. a stray process) cannot fork the chain.
            self._last = self._tail_hash()
            entry_hash = hashlib.sha256((self._last + body).encode()).hexdigest()
            line = json.dumps({"prev_hash": self._last, "entry_hash": entry_hash,
                               "at": datetime.now(timezone.utc).isoformat(), "body": body},
                              ensure_ascii=False)
            with open(self.path, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")
            self._last = entry_hash
        return entry_hash

    def _tail_hash(self) -> str:
        if not self.path.exists():
            return "0" * 64
        with open(self.path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 8192))
            lines = [ln for ln in fh.read().splitlines() if ln.strip()]
        for ln in reversed(lines):
            try:
                return json.loads(ln.decode("utf-8"))["entry_hash"]
            except (ValueError, KeyError):
                continue
        return "0" * 64

    def verify_chain(self) -> tuple[bool, int]:
        """Return (ok, entries_checked). Any edited line breaks the chain."""
        prev = "0" * 64
        n = 0
        if not self.path.exists():
            return True, 0
        with open(self.path, "r", encoding="utf-8") as fh:
            for line in fh:
                if not line.strip():
                    continue
                e = json.loads(line)
                if e["prev_hash"] != prev:
                    return False, n
                if hashlib.sha256((prev + e["body"]).encode()).hexdigest() != e["entry_hash"]:
                    return False, n
                prev = e["entry_hash"]
                n += 1
        return True, n


AUDIT = AuditLog()
