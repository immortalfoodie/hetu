# Hetu — explainable, privacy-first AI helper for starting a business

Hetu checks how ready a person is to start a business, builds a step-by-step roadmap, and, once they are ready, fills government registration forms in a secure browser. **The user always enters the OTP and presses Submit.**

Security and explainable AI are the two core requirements. The full spec is in [docs/SECURITY_AND_XAI.md](docs/SECURITY_AND_XAI.md).

## Platform: an installable mobile website (PWA)

The target users range from dairy farmers to online sellers, so Hetu is a **mobile-first web app**:

| Option | Why / why not |
|---|---|
| ✅ **Website / PWA** (chosen) | Opens from a link shared on WhatsApp or SMS, with no install and no app-store account. It can be added to the home screen and then looks and behaves like an app. Works on cheap Android phones. |
| ❌ Browser extension | Most people don't know how to install one, and extensions don't work in mobile Chrome. |
| ⏭️ Native app | More install friction. It could come later as a wrapper around the same web app. |
| ⏭️ WhatsApp bot | Good for reminders, but a poor fit for reviewing a form. A good next step. |
| ✅ Kiosk mode | A CSC (Common Service Centre) operator can run it on a laptop with a visible browser (`HETU_HEADLESS=0`) to help many citizens. |

Form filling runs **on the server** in an isolated, guarded browser, so the user's phone needs nothing extra. The app works in English (default), Hindi and Marathi, chosen from a language picker, voice input, read-aloud buttons, large touch targets, and one question per screen.

## Run it

```powershell
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m playwright install chromium
cd backend
..\.venv\Scripts\python -m uvicorn app.main:app --port 8000
```
Open http://127.0.0.1:8000. For a demo where judges can watch the browser fill the form, set `$env:HETU_HEADLESS="0"` before starting.

**On a real phone:** the camera, voice input and "install app" features need HTTPS. Put an HTTPS tunnel in front of port 8000 (for example `cloudflared tunnel --url http://localhost:8000`) and open the tunnel URL on the phone. Keep `HETU_BASE_URL` at its default: the browser agent runs on the laptop and reaches the sandbox locally.

**Optional settings**

| Variable | Effect |
|---|---|
| `GEMINI_API_KEYS` | Comma-separated Google Gemini keys (also `GEMINI_API_KEY`, `GEMINI_API_KEY_2` … `_20`). Rate-limited or failing keys rest and the next key is used; if all are busy, `HETU_GEMINI_FALLBACK_MODELS` is tried. Used only to extract a business profile, answer from curated sources, map form labels and write text (menus, launch copy). Without keys, guidance uses rules and built-in tips. Download prose outside the local translation catalogue needs AI translation. |
| `HETU_LLM=off` | Never call the LLM. |
| `HETU_ONLINE_LOOKUPS=0` | Disable IFSC, pincode and domain lookups. |
| `HETU_UIDAI_CERT=path` | UIDAI public certificate, used to verify Aadhaar Secure QR signatures. Without it, QR data is labelled "signature not checked" and never "verified". |
| `HETU_DEV=0` | Hide the demo "simulate tampering" button. |

## Test it

```powershell
cd backend
..\.venv\Scripts\python -m pytest -q
```
The test suite covers: PII redaction, the LLM payload guard (with a forced redaction bug, the call is hard-blocked), vault encryption, consent enforcement and crypto-shredding, the click, fill and domain guards, prompt-injection and data-exfiltration resistance against a hostile sandbox page, readiness and scheme rules, the Verhoeff check, the Aadhaar QR decoder, an end-to-end fill → verify → tamper → block → user submit → deletion run with real Chromium, a PII scan of the audit log, and two phone-sized UI walkthroughs.

For network-free frontend persistence and export checks, run `node backend/tests/frontend_journey.cjs` from the project root.

## Demo script (3 minutes)
1. **Dairy, idea stage:** say "मुझे डेयरी शुरू करनी है" and answer "Not yet" to everything. You get Stage 0, locked forms, offline steps marked 🔴, advice with sources, and a hint showing what would move you to the next stage.
2. **Dairy, ready:** update the answers to reach Stage 3. Tap *Let Hetu fill this form* → give consent → enter details (or scan the Aadhaar QR, or photograph the PAN card or a cheque; the photos are read on the phone).
3. Watch the agent's trace (`{{PAN}}` tokens, never values). The review report shows where each value came from, and the Verifier gives a ✅.
4. Tap **Demo: simulate tampering** → the Verifier blocks Submit and names the field.
5. Re-check or re-fill → enter OTP `123456` → type `SUBMIT` → you get an acknowledgment and a **deletion receipt**.
6. Open 🧾 to see every decision explained. Open 🔒 to see consents, the retention schedule, audit-chain integrity and **Delete everything**.

The forms are **sandbox replicas** (`/sandbox/`), clearly marked as not government sites. Pointing the agent at real portals means adding their domains to `HETU_ALLOWED_ORIGINS` and writing a form spec. It also needs legal review of each portal's terms of use.

## Layout
```
backend/app/
  security/  pii.py (redaction) · vault.py (AES-GCM, consent-gated, crypto-shred) · consent.py · guards.py
  xai/       decision.py (DecisionRecord + hash-chained PII-free audit log)
  rules/     catalog.py (ventures, questions, tasks, sources) · engine.py (readiness, tags, schemes)
  agents/    form_agent.py · verifier.py · report.py · user_actions.py · advisor.py · generators.py
  forms/     specs.py (field → selector maps)
  aadhaar_qr.py · validators.py · llm.py · sessions.py · main.py
frontend/    PWA (index.html, app.js, ocr.js – on-device OCR/QR, sw.js)
sandbox/     replica Udyam / GST / FSSAI forms + a prompt-injection test page
```

## Known limits (be upfront with judges)
- Scheme rules are **simplified**. The bank or agency makes the final decision, and the app says so.
- On-device OCR quality depends on the photo. Every OCR value must be confirmed by the user.
- Sessions live in memory. Restarting the server deletes them, which is intentional.
- Voice input uses the browser's speech service (Chrome sends audio to Google). The app tells users to describe only their idea, never ID numbers. Bhashini is the planned replacement.
- The Verifier checks rendered values through the browser (selected text, visibility, overlap). It does not run OCR on screenshots.

## Saved journey
Back buttons are available on app pages and dialogs. Planning answers, the current question/dashboard tab, generated tool results and exported documents are saved with AES-GCM on this browser/device and restored on return, including after a server restart. Open **Saved information** to review results or **Download my journey** to export them. This is not account sync; clearing browser site data loses the saved journey. Anyone using the same browser profile can open it. Identity documents, OTPs and form sessions are excluded. **Delete everything** removes the saved journey too.

## Languages
Downloads follow the selected language. Known labels translate locally; missing prose requires cloud AI consent and a configured provider. Failed or declined translation displays an error instead of an English substitute. Names, values and identifiers stay as entered. Rebuild the download catalogue with `python backend/tools_export_i18n.py` after changing strings.

Hindi, Marathi and English. Marathi strings live in `frontend/i18n/mr.json`, keyed by the English text, and are shared by the page and the server. Key decision explanations (readiness stage, plan summary, schemes) are written in Marathi on the server; anything not yet translated falls back to Hindi. Voice input and read aloud use `mr-IN`. After adding UI text, run `python backend/tools_extract_i18n.py` to list strings missing Marathi; `tests/test_i18n.py` fails if any are missing.

## Filing desk (existing businesses)
- **Filing router:** every filing is classified by fixed rules with a legal basis and source. It is *self-file* (Hetu fills, you submit), *guide* (steps and reminders), *handoff* (licensed professional; Hetu prepares a dossier), or *not allowed* (e.g. filing for someone else, forging records).
- **Fill any form:** Hetu discovers fields on an allowlisted page and matches them **by label only** (the AI, if used, never sees your values). You confirm every match. Hidden fields, OTP/password/CAPTCHA fields and **declarations are never filled by Hetu**; you tick declarations yourself at submit time.
- **Compliance calendar:** shows typical statutory due dates, explains each, and exports an `.ics` file built on your device.
- **Saved on this phone:** your business profile is encrypted in the browser (PBKDF2 + AES-GCM) with your passcode. The server never sees the passcode, and Aadhaar is never saved.

## Deployment
See [DEPLOY.md](DEPLOY.md). Dependencies are pinned in `requirements.txt` (runtime) and `requirements-dev.txt` (tests).

## AI and voice providers
- **LLM:** Google Gemini only (`GEMINI_API_KEYS`, model `HETU_GEMINI_MODEL`, fallback `HETU_GEMINI_FALLBACK_MODELS`), or none. Calls require session-scoped cloud AI consent and pass through the PII guard. Free-text redaction is best effort; identifying information can remain. Note: on Gemini's **unpaid** tier Google may use prompts to improve its products and may have them reviewed by people; redaction cannot guarantee removal of all personal information in free text (see DEPLOY.md), and enable billing on the Google Cloud project for production if you want the paid-tier data terms.
- **Voice:** Gnani Vachana (`GNANI_API_KEY`) for speech-to-text and read-aloud in Hindi, Marathi and English, proxied by the server so the key never reaches the browser. Audio is forwarded once and never stored. Without the key, the browser's built-in speech is used.
