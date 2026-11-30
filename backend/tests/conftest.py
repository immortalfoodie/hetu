import os
import sys
import tempfile
from pathlib import Path

# Configure BEFORE importing the app: test port, no real LLM, no network lookups, temp audit log.
os.environ["HETU_SKIP_DOTENV"] = "1"   # tests never read your real keys from backend/.env
os.environ["HETU_UIDAI_CERT"] = tempfile.mkdtemp()   # no certificates unless a test installs its own
os.environ.setdefault("HETU_PORT", "8765")
os.environ.setdefault("HETU_BASE_URL", "http://127.0.0.1:8765")
os.environ["HETU_ALLOWED_ORIGINS"] = os.environ["HETU_BASE_URL"]
os.environ["HETU_LLM"] = "off"
os.environ["HETU_ONLINE_LOOKUPS"] = "0"
os.environ["HETU_HEADLESS"] = "1"
os.environ["HETU_DEV"] = "1"          # enables the tamper-simulation endpoint for tests only
os.environ["HETU_RATE_LIMIT"] = "100000"  # all tests share one client IP
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config  # noqa: E402

config.AUDIT_LOG_PATH = Path(tempfile.mkdtemp()) / "audit_test.jsonl"
from app.xai import decision  # noqa: E402

decision.AUDIT.path = config.AUDIT_LOG_PATH
decision.AUDIT._last = "0" * 64


import threading  # noqa: E402
import time  # noqa: E402

import pytest  # noqa: E402
import uvicorn  # noqa: E402


@pytest.fixture(scope="session")
def server():
    from app.main import app
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=config.PORT, log_level="warning"))
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.1)
    yield
    srv.should_exit = True
    th.join(timeout=10)
