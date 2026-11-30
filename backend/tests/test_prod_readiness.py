"""Deployment readiness: things that commonly leak or break on a real domain."""
import json
import pathlib
import re
import urllib.error
import urllib.request

import pytest

from app import config
from app.security.pii import find_pii
from test_e2e import Client

ROOT = pathlib.Path(__file__).resolve().parents[2]
SERVED = [ROOT / "frontend", ROOT / "sandbox"]
PUBLISHED_CONTACT = "mefoodie1000@gmail.com"      # owner's public contact for bug reports (intentional)


def get(path, method="GET", data=None, headers=None):
    req = urllib.request.Request(config.BASE_URL + path, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, CI(r.headers), r.read()
    except urllib.error.HTTPError as e:
        return e.code, CI(e.headers), e.read()


class CI(dict):
    """Case-insensitive header dict (HTTP header names are case-insensitive)."""
    def __init__(self, headers):
        super().__init__({k.lower(): v for k, v in headers.items()})

    def __getitem__(self, k):
        return super().__getitem__(k.lower())

    def get(self, k, d=None):
        return super().get(k.lower(), d)


# ---------------------------------------------------------------- headers, cookies, endpoints
def test_security_headers_and_no_third_party_origins(server):
    st, h, _ = get("/")
    csp = h["Content-Security-Policy"]
    assert st == 200 and "default-src 'self'" in csp and "object-src 'none'" in csp
    assert not re.search(r"https?://", csp), csp                       # no external origins allowed at all
    assert h["X-Frame-Options"] == "DENY" and h["X-Content-Type-Options"] == "nosniff"
    assert h["Referrer-Policy"] == "no-referrer" and h["Cross-Origin-Opener-Policy"] == "same-origin"
    assert "geolocation=()" in h["Permissions-Policy"]


def test_https_mode_sets_hsts_and_secure_cookie(server, monkeypatch):
    proxy = {"X-Forwarded-Proto": "https"}                 # what Caddy sends in production
    st, h, _ = get("/", headers=proxy)
    assert "max-age=31536000" in h.get("Strict-Transport-Security", "")
    assert "upgrade-insecure-requests" in h["Content-Security-Policy"]
    st, h, _ = get("/api/session", "POST", b"", headers=proxy)
    cookie = h.get("set-cookie") or h.get("Set-Cookie")
    assert "Secure" in cookie and "HttpOnly" in cookie and "SameSite=strict" in cookie.replace("Strict", "strict")


def test_dev_endpoint_off_by_default_in_production(server, monkeypatch):
    monkeypatch.setattr(config, "DEV_MODE", False)
    c = Client(); c.call("POST", "/api/session")
    assert c.call("POST", "/api/dev/tamper/udyam")[0] == 404


def test_env_default_for_dev_mode_is_off():
    src = (ROOT / "backend" / "app" / "config.py").read_text(encoding="utf-8")
    assert 'os.getenv("HETU_DEV", "0")' in src


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/data/audit.jsonl", "/../backend/app/config.py",
                                  "/%2e%2e/backend/app/config.py", "/.env", "/backend/app/main.py"])
def test_no_internal_files_or_api_docs_exposed(server, path):
    st, _, body = get(path)
    assert st == 404 or b"HETU_" not in body, path


def test_health_does_not_leak_usage(server):
    _, _, body = get("/api/health")
    data = json.loads(body)
    assert set(data) == {"ok", "llm_enabled", "audit_chain_ok"}


def test_oversized_request_rejected(server):
    # The server refuses before reading the body: the client sees 413, or a reset if it was still uploading.
    try:
        st, _, _ = get("/api/intake", "POST", b"x" * (config.MAX_BODY_BYTES + 1), {"Content-Type": "application/json"})
        assert st == 413
    except (ConnectionResetError, ConnectionAbortedError, urllib.error.URLError):
        pass


def test_robots_and_sandbox_noindex(server):
    _, _, body = get("/robots.txt")
    assert b"Disallow: /api/" in body and b"Disallow: /sandbox/" in body
    _, h, _ = get("/sandbox/udyam.html")
    assert "noindex" in h.get("X-Robots-Tag", "")


def test_api_responses_not_cached(server):
    _, h, _ = get("/api/catalog")
    assert h.get("Cache-Control") == "no-store"


# ---------------------------------------------------------------- static scans of what we serve / ship
def _files(roots, exts):
    for r in roots:
        for p in r.rglob("*"):
            if p.suffix in exts and "vendor" not in p.parts and "i18n" not in p.parts:
                yield p


def test_no_secrets_anywhere_in_source():
    pat = re.compile(r"sk-ant-[A-Za-z0-9_-]{10,}|AKIA[0-9A-Z]{16}|-----BEGIN (RSA |EC )?PRIVATE KEY-----|ghp_[A-Za-z0-9]{20,}")
    roots = [ROOT / "backend" / "app", ROOT / "frontend", ROOT / "sandbox", ROOT / "docs"]
    hits = [str(p) for p in _files(roots, {".py", ".js", ".html", ".css", ".json", ".md"}) if pat.search(p.read_text(encoding="utf-8", errors="ignore"))]
    for f in (ROOT / ".env.example", ROOT / "Dockerfile", ROOT / "README.md"):
        if pat.search(f.read_text(encoding="utf-8")):
            hits.append(str(f))
    assert not hits, hits


def test_served_files_contain_no_personal_data():
    hits = []
    for p in _files(SERVED, {".js", ".html", ".css", ".json"}):
        text = p.read_text(encoding="utf-8", errors="ignore").replace(PUBLISHED_CONTACT, "")
        found = [t for t in find_pii(text) if t in ("AADHAAR", "EMAIL", "PHONE")]
        if found:
            hits.append((p.name, found))
    assert not hits, hits


def test_frontend_references_no_external_scripts():
    pat = re.compile(r"""(src|href)\s*=\s*["']https?://(?!unsplash\.com|kombai\.com|github\.com|phosphoricons\.com|fonts\.google\.com)""")
    hits = [p.name for p in _files([ROOT / "frontend"], {".html"}) if pat.search(p.read_text(encoding="utf-8"))]
    js = (ROOT / "frontend" / "ocr.js").read_text(encoding="utf-8")
    assert "cdn.jsdelivr" not in js and not hits, hits


def test_gitignore_protects_secrets_and_runtime_data():
    gi = (ROOT / ".gitignore").read_text(encoding="utf-8")
    for must in (".env", "data/", ".venv/"):
        assert must in gi


def test_full_app_crawl_makes_no_third_party_requests(server):
    from urllib.parse import urlparse
    from playwright.sync_api import sync_playwright
    own = urlparse(config.BASE_URL).netloc
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(viewport={"width": 1280, "height": 900})
        reqs, errors = [], []
        page.on("request", lambda r: reqs.append(r.url))
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(config.BASE_URL + "/")
        page.select_option("#langSel", "mr"); page.wait_for_timeout(300)
        page.select_option("#langSel", "en")
        page.evaluate("window.scrollTo(0, document.body.scrollHeight)"); page.wait_for_timeout(500)
        page.click("#startCta"); page.click("button.big:has-text('Online store')")
        for _ in range(6):
            heading = page.locator("#app h1").inner_text()
            page.locator("#app button.big").first.click()
            page.wait_for_function("old => document.querySelector('#app h1')?.innerText !== old", arg=heading)
        page.wait_for_selector("text=Your stage:")
        for tab in ("Advice", "Schemes", "Ask"):
            page.click(f".tabs >> text={tab}")
        page.click("nav >> text=Filing desk"); page.wait_for_selector("h1:has-text('Filing desk')")
        page.click("text=Open"); page.wait_for_selector("text=Show my deadlines")
        page.click("nav >> text=Privacy"); page.wait_for_selector("text=Your data")
        b.close()
    third = sorted({urlparse(u).netloc for u in reqs if u.startswith("http") and urlparse(u).netloc != own})
    assert not third, third
    assert not errors, errors


def test_footer_credit_features_and_bug_report_link(server):
    from urllib.parse import unquote
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        b = p.chromium.launch(); page = b.new_page(viewport={"width": 1280, "height": 900})
        page.goto(config.BASE_URL + "/"); page.select_option("#langSel", "en")
        page.evaluate("document.querySelectorAll('.reveal').forEach(e => e.classList.add('in'))")
        assert page.locator("#features .fgroup").count() == 4 and page.locator("#features li").count() >= 18
        foot = page.inner_text("footer.lp-foot").lower()
        assert "created by" in foot and "yash naik" in foot and PUBLISHED_CONTACT in foot
        href = page.locator("footer a:has-text('Report a bug or issue')").get_attribute("href")
        b.close()
    assert href.startswith("mailto:" + PUBLISHED_CONTACT + "?subject=")
    body = unquote(href)
    assert "do not include Aadhaar" in body and "Screen:" in body and "Language: en" in body


def test_force_https_does_not_break_local_http(server, monkeypatch):
    monkeypatch.setattr(config, "FORCE_HTTPS", True)        # e.g. .env copied from production
    st, h, _ = get("/")
    assert "Strict-Transport-Security" not in {k.title(): v for k, v in h.items()}
    assert "upgrade-insecure-requests" not in h["Content-Security-Policy"]
