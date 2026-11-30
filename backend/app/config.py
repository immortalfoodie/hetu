"""Central configuration. Secrets come only from environment variables."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    """Local convenience: read backend/.env (or ./.env) into os.environ for settings NOT already set.
    Values are never logged. In Docker, --env-file supplies them instead. Tests set HETU_SKIP_DOTENV=1."""
    if os.getenv("HETU_SKIP_DOTENV") == "1":
        return
    import re
    for f in (Path(__file__).resolve().parents[1] / ".env", ROOT / ".env"):
        if not f.exists():
            continue
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            m = re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)", line)
            if not m or line.lstrip().startswith("#"):
                continue
            raw = m.group(2).strip()
            val = "" if raw.startswith("#") else re.split(r"\s+#", raw, maxsplit=1)[0].strip()   # comment-only value = empty
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "'\"":
                val = val[1:-1]
            os.environ.setdefault(m.group(1), val)


def _strip_inline_comments() -> None:
    """`docker run --env-file` keeps inline comments as part of the value (`KEY=1  # note` -> "1  # note").
    That would silently turn off HETU_FORCE_HTTPS, corrupt HETU_ALLOWED_ORIGINS and crash int() settings.
    Strip ` # ...` from our own settings whatever their source. Only key NAMES are ever printed."""
    import re
    import sys
    for k, v in list(os.environ.items()):
        if not k.startswith(("HETU_", "GEMINI_", "GNANI_")):
            continue
        clean = "" if v.lstrip().startswith("#") else re.split(r"\s+#", v, maxsplit=1)[0].strip()
        if clean != v.strip():
            os.environ[k] = clean
            print(f"[hetu config] removed an inline comment from {k}; put comments on their own line", file=sys.stderr)


_load_dotenv()
_strip_inline_comments()
FRONTEND_DIR = ROOT / "frontend"
SANDBOX_DIR = ROOT / "sandbox"
DATA_DIR = ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

HOST = os.getenv("HETU_HOST", "127.0.0.1")
PORT = int(os.getenv("HETU_PORT", "8000"))
BASE_URL = os.getenv("HETU_BASE_URL", f"http://{HOST}:{PORT}")

# Browser agent: headless on servers; set HETU_HEADLESS=0 for a visible browser (local/CSC kiosk demo).
HEADLESS = os.getenv("HETU_HEADLESS", "1") != "0"

# Domains the browser agent may reach. Enforced at the network layer (see security/guards.py).
# Only the local sandbox replicas are allowed by default. Real portals would be added here deliberately.
ALLOWED_ORIGINS = [o.strip() for o in os.getenv("HETU_ALLOWED_ORIGINS", BASE_URL).split(",") if o.strip()]
ALLOWED_PATH_PREFIX = "/sandbox/"

# Session lifetime: idle sessions are crypto-shredded after this many seconds.
SESSION_IDLE_TTL = int(os.getenv("HETU_SESSION_TTL", str(30 * 60)))
# Maximum concurrent in-memory sessions (protects 2 GB RAM hosts from bursts).
MAX_SESSIONS = int(os.getenv("HETU_MAX_SESSIONS", "200"))

# LLM: Google Gemini only. "auto" uses it when at least one key is set (GEMINI_API_KEYS / GEMINI_API_KEY / GEMINI_API_KEY_n);
# otherwise deterministic fallbacks run. Keys are rotated with fallback — see llm.py.
LLM_MODE = os.getenv("HETU_LLM", "auto")  # auto | off
LLM_PROVIDER = os.getenv("HETU_LLM_PROVIDER", "auto")   # auto | gemini | off
GEMINI_MODEL = os.getenv("HETU_GEMINI_MODEL", "gemini-2.5-flash")

# Voice (Gnani Vachana). Key in GNANI_API_KEY; without it the browser's built-in speech is used.
GNANI_BASE = os.getenv("HETU_GNANI_BASE", "https://api.vachana.ai")
GNANI_STT_MODEL = os.getenv("HETU_GNANI_STT_MODEL", "")          # empty = Gnani's default model
GNANI_TTS_MODEL = os.getenv("HETU_GNANI_TTS_MODEL", "timbre-v2.5")
GNANI_TTS_VOICE = os.getenv("HETU_GNANI_TTS_VOICE", "Nalini")
VOICE_MAX_BYTES = int(os.getenv("HETU_VOICE_MAX_BYTES", str(1_200_000)))   # ~30 s of 16 kHz mono WAV

# Online lookups for non-personal reference data (IFSC -> bank branch, pincode -> district).
ONLINE_LOOKUPS = os.getenv("HETU_ONLINE_LOOKUPS", "1") != "0"

# Optional: path to UIDAI's public certificate for Aadhaar Secure QR signature verification.
# UIDAI public certificates (public keys, safe to ship) — a file or a folder; empty falls back to the bundled folder.
UIDAI_CERT_PATH = os.getenv("HETU_UIDAI_CERT") or str(Path(__file__).resolve().parents[1] / "certs" / "uidai")

# Below this confidence the user must confirm a value (XAI principle P8).
CONFIDENCE_THRESHOLD = 0.85

# Agent may not perform more than this many actions per form (step budget).
MAX_AGENT_ACTIONS = 80

# Max POST requests per client IP per minute (one form flow uses ~45).
RATE_LIMIT_PER_MIN = int(os.getenv("HETU_RATE_LIMIT", "300"))

# Developer-only endpoints (tamper simulation for the verifier demo).
DEV_MODE = os.getenv("HETU_DEV", "0") == "1"   # off by default; never enable on a public deployment

# Behind HTTPS (reverse proxy): force Secure cookies + HSTS even if the proxy hop is plain HTTP.
FORCE_HTTPS = os.getenv("HETU_FORCE_HTTPS", "0") == "1"

# At most this many server-side browser jobs (fill or discover) run at once; others wait in line.
MAX_BROWSER_JOBS = int(os.getenv("HETU_MAX_BROWSERS", "2"))
# Close idle headless Chromium process / abandoned form contexts to free RAM on small VMs.
BROWSER_IDLE_TTL = int(os.getenv("HETU_BROWSER_IDLE_TTL", "180"))
FORM_IDLE_TTL = int(os.getenv("HETU_FORM_IDLE_TTL", "600"))

# Maximum accepted request body (bytes). Largest legitimate body is an Aadhaar QR string (~20 KB).
MAX_BODY_BYTES = int(os.getenv("HETU_MAX_BODY", str(64 * 1024)))

AUDIT_LOG_PATH = DATA_DIR / "audit.jsonl"

# Generic client name for outbound API calls (some APIs sit behind bot protection that rejects default library agents).
USER_AGENT = "Hetu/1.0 (+https://hetu-ai.me)"
