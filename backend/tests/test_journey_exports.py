import json
import re
import asyncio

import pytest
from app.agents import translation


def test_translation_preserves_private_values_amounts_and_urls(monkeypatch):
    def fake(system, user, schema):
        assert 'Kavya Example' not in user and '12500' not in user and 'https://example.org' not in user
        source = json.loads(user)['texts'][0]
        tokens = re.findall(r'__KEEP_[A-Z]+__', source)
        return {'texts': ['खर्च ' + ' '.join(tokens)]}
    monkeypatch.setattr(translation.llm, 'structured_call', fake)
    out = translation.translate(['Kavya Example has a budget of 12500. See https://example.org'], 'mr', ['Kavya Example'])
    assert out and all(x in out[0] for x in ('Kavya Example', '12500', 'https://example.org'))


def test_translation_rejects_dropped_values_and_untranslated_text(monkeypatch):
    monkeypatch.setattr(translation.llm, 'structured_call', lambda *a: {'texts': ['खर्च']})
    assert translation.translate(['Budget 10000'], 'mr', []) is None
    monkeypatch.setattr(translation.llm, 'structured_call', lambda system, user, schema: json.loads(user))
    assert translation.translate(['Business guidance'], 'hi', []) is None


def test_translation_private_value_cannot_corrupt_placeholder(monkeypatch):
    def fake(system, user, schema):
        return {'texts': ['विवरण ' + ' '.join(re.findall(r'__KEEP_[A-Z]+__', json.loads(user)['texts'][0]))]}
    monkeypatch.setattr(translation.llm, 'structured_call', fake)
    out = translation.translate(['Kavya Example KEEP 12500'], 'hi', ['Kavya Example', 'KEEP'])
    assert out == ['विवरण Kavya Example KEEP 12500']


def test_local_download_catalogue_covers_both_languages():
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parents[2] / 'frontend/i18n/downloads.json').read_text(encoding='utf-8'))
    for lang in ('hi', 'mr'):
        for label in ('Business plan', 'Price', 'Date', 'Source', 'Download my journey', 'My business journey'):
            assert data[lang][label] != label


@pytest.mark.asyncio
async def test_session_operations_are_serialized_without_network():
    from starlette.requests import Request
    from starlette.responses import JSONResponse
    from app.main import security_mw, STORE, COOKIE
    from app.security.cloud import AI_ALLOWED
    session = STORE.create()
    session.consent.grant('cloud_ai')
    running = 0
    maximum = 0

    async def handler(request):
        nonlocal running, maximum
        assert AI_ALLOWED.get()
        running += 1
        maximum = max(maximum, running)
        await asyncio.sleep(.01)
        running -= 1
        return JSONResponse({'ok': True})

    def request():
        return Request({'type': 'http', 'method': 'GET', 'path': '/api/test', 'scheme': 'http', 'server': ('localhost', 80),
                        'headers': [(b'cookie', (COOKIE + '=' + session.sid).encode())], 'query_string': b'', 'client': ('127.0.0.1', 1)})
    try:
        await asyncio.gather(security_mw(request(), handler), security_mw(request(), handler))
        assert maximum == 1
        assert not AI_ALLOWED.get()
    finally:
        await STORE.destroy(session.sid, 'test')


def test_browser_back_resume_and_copyright_pack(server):
    from playwright.sync_api import sync_playwright
    from app import config
    with sync_playwright() as p:
        browser = p.chromium.launch()
        try:
            context = browser.new_context()
            page = context.new_page()
            page.goto(config.BASE_URL)
            page.locator('#startCta').click()
            page.locator('#backBtn').click()
            page.locator('#startCta').wait_for()
            page.locator('#startCta').click()
            picker = page.locator('#app h1').inner_text()
            page.locator('button.big').filter(has_text=re.compile('copyright', re.I)).first.click()
            page.wait_for_function('old => document.querySelector("#app h1").innerText !== old', arg=picker)
            first = page.locator('#app h1').inner_text()
            page.locator('#app button.big').first.click()
            page.wait_for_function('old => document.querySelector("#app h1").innerText !== old', arg=first)
            page.locator('#backBtn').click()
            assert page.locator('#app h1').inner_text() == first
            for _ in range(4):
                heading = page.locator('#app h1').inner_text()
                page.locator('#app button.big').first.click()
                page.wait_for_function('old => document.querySelector("#app h1").innerText !== old', arg=heading)
            assert page.get_by_role('tab', name='Starter pack', exact=True).count() == 0
            assert page.locator('.spcta').count() == 0
            page.get_by_role('tab', name='Advice', exact=True).click()
            page.wait_for_function('localStorage.getItem("hetu_journey_v1") !== null')
            # Wait until the most recent navigation snapshot reaches encrypted storage.
            page.wait_for_timeout(300)
            context.clear_cookies()
            page.reload()
            page.get_by_role('tab', name='Advice', exact=True).wait_for()
            assert page.get_by_role('tab', name='Advice', exact=True).get_attribute('aria-selected') == 'true'
            assert page.locator('.spcta').count() == 0
        finally:
            browser.close()
