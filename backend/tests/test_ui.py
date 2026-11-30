"""Drives the real mobile web app in a phone-sized headless browser: idea -> stage 3 -> consent -> fill -> review -> submit."""
import os
from pathlib import Path

import pytest
from playwright.sync_api import sync_playwright

from app import config
from test_e2e import PERSON

SHOTS = Path(__file__).resolve().parents[2] / "data" / "ui_screens"


@pytest.fixture()
def phone(server):
    errors = []
    with sync_playwright() as p:
        b = p.chromium.launch(headless=True)
        ctx = b.new_context(viewport={"width": 412, "height": 915}, device_scale_factor=1, is_mobile=True, has_touch=True)
        page = ctx.new_page()
        page.on("pageerror", lambda e: errors.append(f"pageerror: {e}"))
        page.on("console", lambda m: errors.append(f"console: {m.text}") if m.type == "error" else None)
        page.on("dialog", lambda d: d.accept())
        yield page, errors
        ctx.close(); b.close()


def shot(page, name):
    if os.getenv("HETU_UI_SHOTS"):
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / f"{name}.png"), full_page=True)


def test_idea_stage_user_gets_guidance_not_forms(phone):
    page, errors = phone
    page.goto(config.BASE_URL + "/")
    page.select_option("#langSel", "en")
    page.click("#startCta")
    page.wait_for_selector("#sendBtn")
    shot(page, "0_home_en")
    page.fill("textarea", "I want to start a dairy with 2 buffaloes")
    page.click("#sendBtn")
    page.click("button.big:has-text('Dairy farm')")
    for _ in range(10):  # "Not yet"/"No" for everything; wait for each new question before the next click
        if page.locator("text=Your stage:").count():
            break
        heading = page.locator("#app h1").first.inner_text()
        page.locator("button.big").first.click()
        page.wait_for_function('old => document.body.innerText.includes("Your stage:") || '
                               '(document.querySelector("#app h1") || {}).innerText !== old', arg=heading)
    page.wait_for_selector("text=Your stage:")
    shot(page, "1a_question_flow_done")
    assert page.locator("text=Forms stay locked").count() >= 1
    assert page.locator("text=Let Hetu fill this form").count() == 0
    assert page.locator(".tag-offline").count() > 0
    shot(page, "1_idea_stage")
    page.click("text=Advice")
    assert page.locator(".card >> text=Start small").count() == 1
    assert not errors, errors


def test_ready_user_full_form_flow(phone):
    page, errors = phone
    page.goto(config.BASE_URL + "/")
    page.select_option("#langSel", "en")
    page.click("#startCta")
    page.click("button.big:has-text('Dairy farm')")
    for label in ("Yes, well", "Yes, fully", "Yes, ready", "Yes, bought", "Yes, agreed", "No"):
        page.click(f"button.big:has-text('{label}')")
    page.wait_for_selector("text=Ready to register")
    shot(page, "2_ready_dashboard")
    page.click("text=Let Hetu fill this form >> nth=0")
    page.check("input[type=checkbox]")
    page.click("button.primary:has-text('Continue')")
    page.wait_for_selector("#fv_aadhaar")
    for k, v in PERSON.items():
        loc = page.locator(f"#fv_{k}")
        if loc.count() == 0:
            continue
        if loc.evaluate("e => e.tagName") == "SELECT":
            loc.select_option(v)                      # saves on change
        else:
            loc.fill(v)
            loc.press("Enter")                        # saves on Enter (no per-field Save button)
        page.wait_for_selector(f"#fv_{k}", state="detached")
    shot(page, "3_details_masked")
    body = page.inner_text("body")
    assert PERSON["aadhaar"] not in body and PERSON["account_number"] not in body   # masked after saving
    page.click("text=Fill the form now")
    page.wait_for_selector("text=Review before you submit", timeout=40000)
    for _ in range(30):
        buttons = page.get_by_role("button", name="Yes, this is correct", exact=True)
        if not buttons.count():
            break
        count = buttons.count()
        buttons.first.click()
        page.wait_for_function("n => [...document.querySelectorAll('button')].filter(b => b.textContent === 'Yes, this is correct').length < n", arg=count)
    assert page.locator("text=every value below exactly matches").count() == 1
    shot(page, "4_review")
    page.fill("input[placeholder='OTP']", "123456")
    page.fill("input[placeholder='Type SUBMIT']", "SUBMIT")
    page.click("text=Submit (I have checked everything)")
    page.wait_for_selector("text=Form submitted", timeout=20000)
    assert "UDYAM-MP-SB-" in page.inner_text("body")
    assert page.locator("text=Deletion receipt").count() == 1
    shot(page, "5_submitted")
    page.click("#menuBtn")
    page.click(".mlink:has-text('Why?')")
    page.wait_for_selector("text=Every decision, explained")
    assert page.locator("text=verifier").count() >= 1
    shot(page, "6_timeline")
    assert not errors, errors


def test_landing_page_explains_and_meets_ship_checks(phone):
    page, errors = phone
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(config.BASE_URL + "/")
    page.select_option("#langSel", "en")
    page.wait_for_selector("#startCta")
    assert page.locator("h1").count() == 1
    assert "helper who explains every step" in page.inner_text("h1").lower()
    assert page.locator(".faq details").count() >= 6
    assert page.inner_text("#startCta") == page.inner_text("#startCta2")       # final CTA identical to top
    assert page.locator(".tagline .w").count() >= 6
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")   # no horizontal overflow at 390px
    shot(page, "L1_landing_top")
    page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
    page.wait_for_timeout(900)
    assert page.locator(".reveal.in").count() >= 3
    page.screenshot(path=str(SHOTS / "L2_landing_full.png"), full_page=True) if os.getenv("HETU_UI_SHOTS") else None
    page.click("#menuBtn")
    page.wait_for_selector(".mobilemenu.open")
    page.click(".mlink:has-text('Questions')")
    page.click("text=Terms of use")
    page.wait_for_selector("text=guidance tool")
    assert not errors, errors


def test_landing_shows_copyright_example(phone):
    page, errors = phone
    page.goto(config.BASE_URL + "/")
    page.select_option("#langSel", "en")
    page.wait_for_selector(".pcard")
    cards = page.inner_text("#who").lower()
    assert "creative work" in cards and "form xiv" in cards and "dairy farm" in cards and "online store" in cards
    assert "food business" not in cards                              # replaced by the copyright example
    page.click(".pcard:has-text('Creative work')")
    page.wait_for_selector("text=Is your work finished?")
    assert not errors, errors


def test_marathi_end_to_end(phone):
    page, errors = phone
    page.goto(config.BASE_URL + "/")
    page.select_option("#langSel", "mr")
    page.wait_for_selector("text=तुमचा व्यवसाय सुरू करा")
    assert page.evaluate("document.documentElement.lang") == "mr"
    page.click("#startCta")
    page.wait_for_selector("text=तुम्हाला कोणता व्यवसाय सुरू करायचा आहे?")
    page.click("button.big:has-text('दुग्ध व्यवसाय')")
    page.wait_for_selector("text=डेअरीचे काम कसे चालते")
    for label in ("होय, चांगले", "होय, पूर्ण", "होय, तयार आहे", "होय, विकत घेतल्या", "होय, ठरले आहे", "नाही"):
        page.click(f"button.big:has-text('{label}')")
    page.wait_for_selector("text=नोंदणीसाठी तयार")
    body = page.inner_text("body")
    assert "टप्पा 3" in body and "फॉर्म उघडले आहेत" in body          # Marathi decision explanation from the server
    assert "हेतुकडून हा फॉर्म भरून घ्या" in body                       # Marathi task action
    page.reload()                                                       # language persists in the session
    page.wait_for_selector("text=तुमचा टप्पा")
    assert not errors, errors


def test_filing_desk_generic_form_with_device_profile(phone):
    from test_desk import STARTUP
    page, errors = phone
    page.goto(config.BASE_URL + "/")
    page.select_option("#langSel", "en")
    page.click("#startCta")
    page.click("#deskEntry")
    page.wait_for_selector("h1:has-text('Filing desk')")
    page.fill("#deskQ", "I need to register my trademark")
    page.keyboard.press("Enter")
    page.wait_for_selector("text=Needs a licensed professional")
    page.click(".card:has-text('Startup India (DPIIT) recognition') >> text=Let Hetu read and fill this form")
    page.wait_for_selector("text=These matches are correct", timeout=30000)
    assert page.locator("text=Declarations you will confirm yourself").count() == 1
    page.click("text=These matches are correct")
    page.check("input[type=checkbox]")
    page.click("button.primary:has-text('Continue')")
    page.wait_for_selector("text=Details saved on this phone")
    page.fill("input[type=password]", "correct-horse")
    page.click("text=Remember what I type")
    for k, v in STARTUP.items():
        loc = page.locator(f"#fv_{k}")
        if loc.count() == 0:
            continue
        if loc.evaluate("e => e.tagName") == "SELECT":
            loc.select_option(v)
        else:
            loc.fill(v)
            loc.press("Enter")
        page.wait_for_selector(f"#fv_{k}", state="detached")
    stored = page.evaluate("localStorage.getItem('hetu_profile_v1')")
    assert stored and "Asha" not in stored and "AAKCN" not in stored                 # encrypted at rest on the device
    page.click("text=Fill the form now")
    page.wait_for_selector("text=Declarations: read and confirm", timeout=40000)
    page.fill("input[placeholder='OTP']", "123456")
    page.fill("input[placeholder='Type SUBMIT']", "SUBMIT")
    page.click("text=Submit (I have checked everything)")
    page.wait_for_selector("text=Please read and tick every declaration first.")
    page.locator(".card:has-text('Declarations: read and confirm') input[type=checkbox]").check()
    page.click("text=Submit (I have checked everything)")
    page.wait_for_selector("text=Form submitted", timeout=20000)
    # new session on the same phone: details come back only with the passcode
    page.evaluate("fetch('/api/delete-all', {method: 'POST', credentials: 'same-origin'})")
    page.wait_for_timeout(300)
    page.goto(config.BASE_URL + "/")
    page.select_option("#langSel", "en")                     # a fresh session starts in English
    page.click("#startCta"); page.click("#deskEntry")
    page.click(".card:has-text('Startup India (DPIIT) recognition') >> text=Let Hetu read and fill this form")
    page.click("text=These matches are correct", timeout=30000)
    page.check("input[type=checkbox]"); page.click("button.primary:has-text('Continue')")
    page.fill("input[type=password]", "wrong-pass")
    page.click("text=Fill from this phone")
    page.wait_for_selector("text=Wrong passcode")
    page.fill("input[type=password]", "correct-horse")
    page.click("text=Fill from this phone")
    page.wait_for_selector("text=All details ready")
    assert not errors, errors
