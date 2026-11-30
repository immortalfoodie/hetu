import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from app import config, llm, voice
from app.security.cloud import AI_ALLOWED
from test_e2e import Client, PERSON, ready_client, wait_form


def test_cloud_calls_require_consent_and_revocation_stops_them(server, monkeypatch):
    monkeypatch.setattr(config, 'LLM_MODE', 'auto')
    monkeypatch.setenv('GEMINI_API_KEY', 'synthetic')
    calls = []
    def fake(*args, **kwargs):
        calls.append(1)
        return {'candidates': [{'content': {'parts': [{'text': json.dumps({'answer': 'General guidance', 'cited_ids': [], 'grounded': False})}]}}]}
    monkeypatch.setattr(llm, '_http_post', fake)
    c, _ = ready_client()
    assert c.call('POST', '/api/ask', {'question': 'How do I find customers?'})[0] == 200
    assert not calls
    c.call('POST', '/api/consent', {'purpose': 'cloud_ai'})
    assert c.call('POST', '/api/ask', {'question': 'How do I find customers?'})[0] == 200
    assert len(calls) == 1
    c.call('POST', '/api/consent/withdraw', {'purpose': 'cloud_ai'})
    c.call('POST', '/api/ask', {'question': 'How do I find customers?'})
    assert len(calls) == 1
    other, _ = ready_client()
    other.call('POST', '/api/ask', {'question': 'How do I find customers?'})
    assert len(calls) == 1  # permission never crosses session boundaries
    monkeypatch.setenv('GNANI_API_KEY', 'synthetic')
    assert c.call('POST', '/api/voice/tts', {'text': 'Hello'})[0] == 403
    c.call('POST', '/api/delete-all'); other.call('POST', '/api/delete-all')


def test_provider_retry_budget(monkeypatch):
    monkeypatch.setattr(llm, 'gemini_keys', lambda: [str(i) for i in range(20)])
    monkeypatch.setattr(llm, '_key_state', {})
    calls = []
    def fail(*args, **kwargs):
        calls.append(kwargs['timeout'])
        raise TimeoutError('synthetic timeout')
    monkeypatch.setattr(llm, '_http_post', fail)
    token = AI_ALLOWED.set(True)
    try:
        assert llm._gemini_call('system', 'text', {}) is None
    finally:
        AI_ALLOWED.reset(token)
    assert len(calls) == 6 and all(0 < t <= 10 for t in calls)


def test_submit_and_delete_are_serialized(server, monkeypatch):
    from app.agents import user_actions
    c, _ = ready_client()
    c.call('POST', '/api/consent', {'purpose': 'form_udyam'})
    for field, value in PERSON.items():
        c.call('POST', '/api/vault/field', {'field': field, 'value': value, 'method': 'manual', 'source': 'Synthetic'})
    c.call('POST', '/api/forms/udyam/derive')
    for row in c.call('GET', '/api/vault')[1]['data']:
        c.call('POST', '/api/vault/confirm/' + row['field'])
    c.call('POST', '/api/forms/udyam/fill')
    assert wait_form(c, 'udyam')['status'] == 'verified'
    started = threading.Event()
    original = user_actions.submit_by_user
    async def slow(*args, **kwargs):
        started.set()
        await asyncio.sleep(.3)
        return await original(*args, **kwargs)
    monkeypatch.setattr(user_actions, 'submit_by_user', slow)
    with ThreadPoolExecutor(2) as pool:
        submitting = pool.submit(c.call, 'POST', '/api/forms/udyam/submit', {'otp': '123456', 'confirmation': 'SUBMIT'})
        assert started.wait(10)
        deleting = pool.submit(c.call, 'POST', '/api/delete-all')
        assert submitting.result(timeout=20)[0] == 200
        assert deleting.result(timeout=20)[0] == 200
    assert c.call('GET', '/api/vault')[0] == 401


def test_offline_records_are_accessible(server):
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context()
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.goto(config.BASE_URL)
            page.wait_for_selector('#startCta')
            page.evaluate('navigator.serviceWorker.ready')
            page.reload(); page.wait_for_selector('#startCta')
            context.set_offline(True)
            page.reload()
            page.get_by_role('heading', name='Offline access', exact=True).wait_for()
            page.get_by_role('button', name='Open local records', exact=True).click()
            page.get_by_role('button', name='Add entry', exact=True).wait_for()
            assert not errors
        finally:
            browser.close()
