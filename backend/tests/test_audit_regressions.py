import asyncio
import io
import logging
import time

import pytest

from app import config, llm
from app.security.pii import RedactingFilter
from app.sessions import SessionStore, FormRun
from test_e2e import ready_client, PERSON, wait_form


def test_personal_clauses_and_spaced_phone_redacted():
    text = 'My name is Kavya Example; I live at 12 Example Lane; born 03/04/1990; phone 98765 43210'
    out = llm._outbound_check(text, [])
    for secret in ('Kavya Example', '12 Example Lane', '03/04/1990', '98765 43210'):
        assert secret not in out


def test_traceback_does_not_expose_exception_data():
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactingFilter())
    record = logging.LogRecord('probe', logging.ERROR, '', 0, 'Failed', (), None)
    try:
        raise ValueError('ABCPD1234F Kavya Example')
    except ValueError:
        import sys
        record.exc_info = sys.exc_info()
    handler.handle(record)
    assert 'ABCPD1234F' not in stream.getvalue()
    assert 'Kavya Example' not in stream.getvalue()
    assert 'ValueError' in stream.getvalue()


@pytest.mark.asyncio
async def test_expired_session_cannot_be_revived():
    store = SessionStore()
    session = store.create()
    session.last_active = time.time() - config.SESSION_IDLE_TTL - 1
    assert store.get(session.sid) is None
    assert len(await store.purge_expired()) == 1
    assert session.vault.shredded


@pytest.mark.asyncio
async def test_destroy_cancels_queued_work():
    store = SessionStore()
    session = store.create()
    run = session.forms['udyam'] = FormRun('udyam')
    run.task = asyncio.create_task(asyncio.sleep(100))
    pending = run.task
    run.report = {'private': 'synthetic'}
    run.screenshot_b64 = 'synthetic'
    receipt = await store.destroy(session.sid, 'test')
    assert pending.cancelled()
    assert run.report is None and run.screenshot_b64 is None
    assert receipt['screenshots_deleted'] == 1


@pytest.mark.asyncio
async def test_delete_during_page_creation_closes_context(monkeypatch):
    from app.agents import form_agent
    started = asyncio.Event()

    class Context:
        closed = False

        async def new_page(self):
            started.set()
            await asyncio.sleep(100)

        async def close(self):
            self.closed = True

    context = Context()

    async def new_context(blocked):
        return context

    monkeypatch.setattr(form_agent.BROWSERS, 'new_guarded_context', new_context)
    store = SessionStore()
    session = store.create()
    run = session.forms['udyam'] = FormRun('udyam')
    run.task = asyncio.create_task(form_agent.fill_form(session, 'udyam'))
    await started.wait()
    await store.destroy(session.sid, 'test')
    assert context.closed


def test_chunked_body_limit(server):
    import http.client
    conn = http.client.HTTPConnection('127.0.0.1', config.PORT)
    try:
        conn.request('POST', '/api/session', body=iter([b'x' * (config.MAX_BODY_BYTES + 1)]), encode_chunked=True)
        response = conn.getresponse()
        assert response.status == 413
        response.read()
    finally:
        conn.close()


def test_confirmation_mismatch_withdrawal_and_submission_cleanup(server):
    c, _ = ready_client()
    c.call('POST', '/api/consent', {'purpose': 'form_udyam'})
    for field, value in PERSON.items():
        c.call('POST', '/api/vault/field', {'field': field, 'value': value, 'method': 'ocr_on_device' if field == 'pan' else 'manual', 'source': 'Synthetic'})
    c.call('POST', '/api/forms/udyam/fill')
    result = wait_form(c, 'udyam')
    assert result['status'] == 'blocked'
    assert any(p['field'] == 'pan' and 'confirmed' in p['failed'] for p in result['verification']['problems'])
    assert c.call('POST', '/api/forms/udyam/submit', {'otp': '123456', 'confirmation': 'SUBMIT'})[0] == 409
    _, vault = c.call('GET', '/api/vault')
    for row in vault['data']:
        c.call('POST', '/api/vault/confirm/' + row['field'])
    assert c.call('POST', '/api/forms/udyam/verify')[1]['status'] == 'verified'
    c.call('POST', '/api/vault/field', {'field': 'pan_name', 'value': 'Different Person', 'method': 'manual', 'source': 'Synthetic'})
    assert c.call('POST', '/api/forms/udyam/verify')[1]['status'] == 'blocked'
    c.call('POST', '/api/consent/withdraw', {'purpose': 'form_udyam'})
    result = c.call('GET', '/api/forms/udyam')[1]
    assert result['report'] is None and result['screenshot'] is None
    assert result['verification'] is None and result['status'] == 'idle'
    c.call('POST', '/api/delete-all')


def test_delete_everything_clears_device_profile(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            page = browser.new_page()
            page.goto(config.BASE_URL)
            page.wait_for_selector('#startCta')
            page.evaluate('localStorage.setItem("hetu_profile_v1", "synthetic-encrypted-profile")')
            page.get_by_role('navigation', name='Main', exact=True).get_by_text('Privacy', exact=True).click()
            page.get_by_role('heading', name='Your data', exact=True).wait_for()
            page.get_by_role('button', name='Delete everything now', exact=False).click()
            page.locator('#confirmDelete').click()
            page.get_by_role('heading', name='Everything deleted', exact=False).wait_for()
            assert page.evaluate('localStorage.getItem("hetu_profile_v1")') is None
        finally:
            browser.close()
