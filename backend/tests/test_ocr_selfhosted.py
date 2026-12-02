"""On-device OCR runs entirely from our own origin: no CDN, no third-party requests, image never uploaded."""
import base64
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from app import config

FIXTURES = Path(__file__).resolve().parent / "fixtures"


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


def test_qr_reads_dense_aadhaar_on_card_with_decoy_and_no_third_party_requests(server):
    expected = (FIXTURES / "synthetic_secure_qr.txt").read_text(encoding="ascii").strip()
    assert len(expected) > 4500
    qr_b64 = base64.b64encode((FIXTURES / "synthetic_secure_qr.png").read_bytes()).decode("ascii")
    decoy_b64 = base64.b64encode((FIXTURES / "decoy_url_qr.png").read_bytes()).decode("ascii")

    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page()
        reqs, errors = [], []
        page.on("request", lambda r: reqs.append(r.url))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.goto(config.BASE_URL + "/")
        got = page.evaluate("""async ([qrB64, decoyB64]) => {
          const loadImg = (b64) => new Promise((res, rej) => {
            const img = new Image();
            img.onload = () => res(img);
            img.onerror = rej;
            img.src = 'data:image/png;base64,' + b64;
          });
          const [qrImg, decoyImg] = await Promise.all([loadImg(qrB64), loadImg(decoyB64)]);
          const c = document.createElement('canvas'); c.width = 1200; c.height = 760;
          const g = c.getContext('2d');
          g.fillStyle = '#f8f5ef'; g.fillRect(0, 0, c.width, c.height);
          g.fillStyle = '#222'; g.font = 'bold 28px Arial'; g.fillText('Government of India', 60, 80);
          g.fillText('Sita Devi', 60, 180);
          g.drawImage(decoyImg, 60, 260, 150, 150);
          g.drawImage(qrImg, 780, 320, 340, 340);
          const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.85));
          return await window.HetuOCR.readQR(new File([blob], 'aadhaar_card.jpg', { type: 'image/jpeg' }));
        }""", [qr_b64, decoy_b64])
        b.close()

    assert got == expected
    origins = {urlparse(u).netloc for u in reqs if u.startswith("http")}
    assert origins == {urlparse(config.BASE_URL).netloc}, origins
    assert any(u.endswith("/vendor/zxing/zxing_reader.wasm") for u in reqs), reqs
    assert not any("/api/" in u and "vault" in u for u in reqs)
    assert not errors, errors


def test_copyright_form_qr_scan_fills_fields_in_browser(server, tmp_path):
    qr_b64 = base64.b64encode((FIXTURES / "synthetic_secure_qr.png").read_bytes()).decode("ascii")
    decoy_b64 = base64.b64encode((FIXTURES / "decoy_url_qr.png").read_bytes()).decode("ascii")

    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 412, "height": 915}, is_mobile=True, has_touch=True)
        reqs, errors = [], []
        page.on("request", lambda r: reqs.append(r.url))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        page.goto(config.BASE_URL + "/")
        page.select_option("#langSel", "en")
        page.click("#startCta")
        page.click("#deskEntry")
        page.wait_for_selector("h1:has-text('Filing desk')")
        page.click(".card:has-text('Copyright registration (Form XIV)') >> text=Let Hetu fill this form")
        page.check("input[type=checkbox]")
        page.click("button.primary:has-text('Continue')")
        page.wait_for_selector("#fv_name")
        assert page.locator("#fv_name").count() == 1

        # Create a composite Aadhaar card photo (with decoy QR + dense Secure QR) and upload it
        card_jpg = tmp_path / "aadhaar_card.jpg"
        b64_jpg = page.evaluate("""async ([qrB64, decoyB64]) => {
          const loadImg = (b64) => new Promise((res, rej) => {
            const img = new Image();
            img.onload = () => res(img);
            img.onerror = rej;
            img.src = 'data:image/png;base64,' + b64;
          });
          const [qrImg, decoyImg] = await Promise.all([loadImg(qrB64), loadImg(decoyB64)]);
          const c = document.createElement('canvas'); c.width = 1200; c.height = 760;
          const g = c.getContext('2d');
          g.fillStyle = '#ffffff'; g.fillRect(0, 0, c.width, c.height);
          g.drawImage(decoyImg, 80, 120, 150, 150);
          g.drawImage(qrImg, 780, 320, 340, 340);
          return c.toDataURL('image/jpeg', 0.85).split(',')[1];
        }""", [qr_b64, decoy_b64])
        card_jpg.write_bytes(base64.b64decode(b64_jpg))

        decoy_jpg = tmp_path / "front_decoy.png"
        decoy_jpg.write_bytes((FIXTURES / "decoy_url_qr.png").read_bytes())

        # Upload decoy first + card second to verify multi-file upload keeps trying until a valid Aadhaar QR succeeds
        page.locator("input[type='file'][multiple]").set_input_files([str(decoy_jpg), str(card_jpg)])
        page.wait_for_selector("text=Aadhaar Secure QR", timeout=20000)

        for field_id in ("#fv_name", "#fv_address_line", "#fv_district", "#fv_state", "#fv_pincode"):
            assert page.locator(field_id).count() == 0, f"{field_id} should have been filled by QR"
        id_card_text = page.locator(".card:has-text('Identity')").inner_text()
        assert "Sita Devi" in id_card_text
        assert "please type it" not in id_card_text
        b.close()

    origins = {urlparse(u).netloc for u in reqs if u.startswith("http")}
    assert origins == {urlparse(config.BASE_URL).netloc}, origins
    assert not errors, errors
