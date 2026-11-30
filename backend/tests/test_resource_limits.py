"""Tests for 2 vCPU / 2 GB RAM resource limits and idle browser/session cleanup."""
import time
from collections import deque

import pytest

from app import config, main
from app.agents.form_agent import BrowserManager
from app.sessions import FormRun, SessionStore


@pytest.mark.asyncio
async def test_browser_manager_close_if_idle_respects_active_contexts():
    bm = BrowserManager()

    class DummyPW:
        stopped = False

        async def stop(self):
            self.stopped = True

    class DummyBrowser:
        closed = False

        def __init__(self):
            self.contexts = ["active-ctx"]

        def is_connected(self):
            return not self.closed

        async def close(self):
            self.closed = True

    pw = DummyPW()
    browser = DummyBrowser()
    bm._pw = pw
    bm._browser = browser
    bm._last_used = time.monotonic() - 300

    # Must not close while a form context is still open
    assert await bm.close_if_idle(60) is False
    assert not browser.closed

    # Still within idle TTL -> must not close
    browser.contexts.clear()
    bm.mark_used()
    assert await bm.close_if_idle(60) is False
    assert not browser.closed

    # Past idle TTL with zero contexts -> closes Chromium & stops Playwright
    bm._last_used = time.monotonic() - 120
    assert await bm.close_if_idle(60) is True
    assert browser.closed and pw.stopped
    assert bm._browser is None and bm._pw is None


@pytest.mark.asyncio
async def test_purge_idle_forms_closes_abandoned_context_and_keeps_vault():
    store = SessionStore()
    sess = store.create()
    sess.consent.grant("form_udyam")
    from app.security.vault import Provenance
    sess.vault.put("pan", "ABCPD1234F", Provenance("test", "manual", 1.0, True, "ok", True, "now"))

    class DummyContext:
        closed = False

        async def close(self):
            self.closed = True

    ctx = DummyContext()
    run = sess.forms["udyam"] = FormRun("udyam", status="verified", context=ctx, page=object(), screenshot_b64="png")
    sess.last_active = time.time() - config.FORM_IDLE_TTL - 5

    receipts = await store.purge_idle_forms()
    assert len(receipts) == 1
    assert receipts[0]["reason"] == "form_idle_timeout:udyam"
    assert receipts[0]["browser_contexts_closed"] == 1
    assert ctx.closed and run.context is None and run.page is None
    assert run.status == "idle" and "timed out" in run.error
    assert not sess.vault.shredded and sess.vault.get("pan") == "ABCPD1234F"


@pytest.mark.asyncio
async def test_ensure_capacity_evicts_oldest_idle_session(monkeypatch):
    monkeypatch.setattr(config, "MAX_SESSIONS", 2)
    store = SessionStore()
    s1 = store.create()
    s2 = store.create()
    s1.last_active = time.time() - 500
    s2.last_active = time.time() - 10

    assert await store.ensure_capacity() is True
    assert store.count() == 1
    assert s1.vault.shredded
    assert not s2.vault.shredded


def test_prune_rate_buckets_drops_stale_ips(monkeypatch):
    buckets = {
        "1.1.1.1": deque([100.0]),
        "2.2.2.2": deque(),
        "3.3.3.3": deque([190.0]),
    }
    monkeypatch.setattr(main, "_rate", buckets)
    main._prune_rate_buckets(200.0)
    assert list(buckets.keys()) == ["3.3.3.3"]
