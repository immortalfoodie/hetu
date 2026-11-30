"""On-device OCR runs entirely from our own origin: no CDN, no third-party requests, image never uploaded."""
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from app import config


def test_ocr_reads_pan_without_any_third_party_request(server):
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        reqs, errors = [], []
        page.on("request", lambda r: reqs.append(r.url))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(config.BASE_URL + "/")
        text = page.evaluate("""async () => {
          const c = document.createElement('canvas'); c.width = 900; c.height = 220;
          const g = c.getContext('2d'); g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height);
          g.fillStyle = '#000'; g.font = 'bold 64px Arial'; g.fillText('PAN ABCPK1234F', 30, 130);
          const blob = await new Promise(r => c.toBlob(r, 'image/png'));
          return await window.HetuOCR.readText(new File([blob], 'pan.png', { type: 'image/png' }));
        }""")
        b.close()
    assert "ABCPK1234F" in text.replace(" ", "")
    origins = {urlparse(u).netloc for u in reqs if u.startswith("http")}
    assert origins == {urlparse(config.BASE_URL).netloc}, origins
    assert not any("/api/" in u and "vault" in u for u in reqs)        # OCR never uploads the image
    assert not errors, errors
