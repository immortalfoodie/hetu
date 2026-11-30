"""PII detection and redaction.

Used in three places:
  1. Before every LLM call (hard block if PII remains).
  2. Logging filter (PII never written to logs).
  3. Audit log writer (decision records must be PII-free).
"""
import logging
import re

PII_PATTERNS: dict[str, re.Pattern] = {
    "AADHAAR": re.compile(r"(?<!\d)[2-9]\d{3}[\s-]?\d{4}[\s-]?\d{4}(?!\d)"),
    "PAN": re.compile(r"(?<![A-Z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Z0-9])", re.IGNORECASE),
    "GSTIN": re.compile(r"(?<![A-Z0-9])\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z](?![A-Z0-9])", re.IGNORECASE),
    "PHONE": re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9](?:[ -]?\d){9}(?!\d)"),
    "EMAIL": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "IFSC": re.compile(r"(?<![A-Z0-9])[A-Z]{4}0[A-Z0-9]{6}(?![A-Z0-9])", re.IGNORECASE),
    "ACCOUNT": re.compile(r"(?<!\d)\d{9,18}(?!\d)"),
}

# GSTIN must be checked before PAN (a GSTIN contains a PAN).
_ORDER = ["GSTIN", "AADHAAR", "PAN", "EMAIL", "IFSC", "PHONE", "ACCOUNT"]


def find_pii(text: str) -> list[str]:
    """Return the PII types present in text."""
    if not text:
        return []
    return [name for name in _ORDER if PII_PATTERNS[name].search(text)]


def redact(text: str, known_values: list[str] | None = None) -> str:
    """Replace PII patterns and any known sensitive values (e.g. the user's name) with placeholders."""
    if not text:
        return text
    out = text
    # Conservative removal of self-identifying clauses. This is not a general
    # named-entity detector; never describe arbitrary free text as guaranteed PII-free.
    out = re.sub(r"\b(?:my name is|i live at|my address is|date of birth|born)\b[^;,\n]*", "[PERSONAL DETAIL]", out, flags=re.IGNORECASE)
    for value in sorted(known_values or [], key=len, reverse=True):
        if value and len(value) >= 3:
            out = re.sub(re.escape(value), "[REDACTED]", out, flags=re.IGNORECASE)
    for name in _ORDER:
        out = PII_PATTERNS[name].sub(f"[{name}]", out)
    return out


class PIILeakError(RuntimeError):
    """Raised when data about to leave a trust boundary still contains PII."""


def assert_no_pii(text: str, where: str) -> None:
    found = find_pii(text)
    if found:
        raise PIILeakError(f"Blocked: PII types {found} detected in {where}")


class RedactingFilter(logging.Filter):
    """Logging filter that strips PII from every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        if record.exc_info or record.exc_text:
            # Exception messages/locals may contain unstructured personal data.
            # Retain the exception type only rather than formatting raw traceback text.
            kind = record.exc_info[0].__name__ if record.exc_info else "Exception"
            record.exc_text = f"{kind}: details withheld"
            record.exc_info = None
        record.stack_info = None
        # Redact the template and each argument separately, keeping the args structure intact
        # (uvicorn's access formatter reads record.args positionally).
        record.msg = redact(str(record.msg))
        if isinstance(record.args, tuple):
            record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
        elif isinstance(record.args, dict):
            record.args = {k: (redact(v) if isinstance(v, str) else v) for k, v in record.args.items()}
        return True


def install_log_redaction() -> None:
    root = logging.getLogger()
    f = RedactingFilter()
    root.addFilter(f)
    for h in root.handlers:
        h.addFilter(f)
    for name in ("uvicorn", "uvicorn.access", "uvicorn.error", "fastapi"):
        lg = logging.getLogger(name)
        lg.addFilter(f)
        for h in lg.handlers:
            h.addFilter(f)
