# Deploying Hetu on a public domain

## Architecture

```
Internet ──HTTPS──▶ Caddy / Nginx (TLS, port 443) ──HTTP──▶ Hetu (uvicorn, 127.0.0.1:8000, ONE worker)
                                                              └─ headless Chromium (server-side form agent → /sandbox/ on itself)
```

## Steps

1. **Server.** Use a Linux VM with at least **2 vCPU and 2 GB RAM** (e.g. AWS Lightsail \$12 plan, DigitalOcean Droplet Bangalore, Azure Central India, or Oracle Cloud Free Tier Mumbai/Hyderabad). On 2 GB RAM hosts, add a 2 GB swap file (`fallocate -l 2G /swapfile`) so Chromium and Docker builds have headroom; on 4 GB+ hosts you can raise `HETU_MAX_BROWSERS=3`. Serverless platforms such as Vercel or Netlify cannot run Hetu (it needs a long-running process, in-memory sessions and Chromium). On AWS Lightsail, attach a Static IP and open **HTTPS (TCP 443)** in the instance's IPv4 Firewall (keep port 8000 closed).
2. **Build and run.**
   ```bash
   docker build -t hetu .
   docker run -d --name hetu --restart unless-stopped --init --shm-size=512m \
     -p 127.0.0.1:8000:8000 --env-file .env -v hetu-data:/app/data hetu
   ```
   Copy `.env.example` to `.env`, and keep `HETU_FORCE_HTTPS=1` and `HETU_DEV=0`. The app does **not** read `.env` by itself; Docker's `--env-file` passes the values in.
3. **HTTPS.** Point `hetu-ai.me` and `www.hetu-ai.me` (DNS A records) at the server, then run `sudo cp deploy/Caddyfile /etc/caddy/Caddyfile && sudo cp deploy/security.txt /etc/caddy/.well-known/security.txt && sudo systemctl reload caddy`. (Create the `/etc/caddy/.well-known` folder first.) Caddy gets the certificate automatically and redirects www to the main domain.
4. **security.txt.** `deploy/security.txt` is ready for hetu-ai.me. Renew its `Expires` date every year.
5. **Verify.** On a development machine, run `pytest -q` in `backend/`; it includes `tests/test_prod_readiness.py`. Then check the live site at https://securityheaders.com and confirm it scores A.

## Must-know constraints

| Item | Why |
|---|---|
| **Exactly one worker** | Sessions and the encrypted PII vault live in memory by design (nothing personal touches disk). More workers would split sessions. To scale, run more instances behind sticky sessions. |
| **Restart = all sessions wiped** | This is intentional. Every session is crypto-shredded when the server restarts. |
| **`--forwarded-allow-ips`** | Trust `X-Forwarded-*` only from your proxy. If the app port is exposed directly, client IPs can be spoofed and rate limiting bypassed. Bind to `127.0.0.1` as shown. |
| **Sandbox forms only** | The agent can only reach `/sandbox/` on its own origin (`HETU_ALLOWED_ORIGINS`). Connecting real government portals needs (a) each portal's terms to allow assisted filling, (b) legal review, and (c) adding the origin to the allowlist plus a form spec. |
| **Audit log** | `data/audit.jsonl` grows forever and is hash-chained and PII-free. Rotate it monthly (archive and start a new chain) and keep the archives. |
| **Backups** | There is nothing personal to back up. Back up only `data/audit.jsonl` archives. |

## Go-live checklist

### Privacy boundary

The text filter removes known vault values, common ID/phone patterns and some
self-identifying phrases. It is **not a general personal-data detector**: names,
addresses and other identifying information in arbitrary free text can survive.
Do not promise that cloud AI or voice receives zero personal data. For deployments
requiring that guarantee, keep `HETU_LLM=off`, leave `GNANI_API_KEY` unset, and
disable browser speech services as well. Cloud AI and voice now require separate,
session-scoped opt-in consent. Declining AI keeps deterministic guidance;
declining voice leaves typing available. Consent does not guarantee redaction or
recall data already sent. Audio transcription forwards the recording to its provider.

Planning progress, generated results and downloaded documents are automatically
saved encrypted in the user's browser, separately from server form sessions.
The device key is stored in IndexedDB: this protects raw storage contents but is
not a password lock against someone using the same browser profile. Clearing site
data loses this journey. There is no account sync or server backup. Users can export
their journey, and **Delete everything** removes its encrypted data and device key.
Identity documents, OTPs and active form sessions are excluded from this automatic save.

Downloads use the selected language. Local translation dictionaries cover known
labels; uncatalogued prose requires the configured AI provider and cloud consent.
If translation fails or is declined, the app shows an error instead of downloading
an English substitute. User-entered names, amounts and identifiers are preserved.
Review translated documents before relying on them. Refresh the local catalogue
after changing export/UI strings with `python backend/tools_export_i18n.py`.

Docker builds exclude environment files via `.dockerignore`. Never distribute an
older image built with `backend/.env` present without checking it for credentials;
rotate affected credentials if such an image was shared.

Deletion now cancels pending fills, closes associated form contexts and clears
reports/screenshots. Low-confidence field values require user confirmation and
cross-document mismatches block submission. The browser context limit includes
forms left open for review; users must finish or withdraw a form to free capacity.

Remaining release checks include provider privacy/retention settings, load tests,
offline startup, and jurisdiction-specific calendar validation. Passing the local
suite is not a certification of regulatory accuracy or absence of all data leaks.

- [ ] `HETU_DEV=0` (the tamper demo endpoint returns 404)
- [ ] `HETU_FORCE_HTTPS=1` (HSTS and Secure cookie)
- [ ] TLS certificate valid; HTTP redirects to HTTPS (Caddy does this)
- [ ] Port 8000 not reachable from the internet
- [ ] `GEMINI_API_KEYS` set as a secret (or `HETU_LLM=off`); on the free tier Google may use prompts to improve its products — review the free-text privacy boundary above
- [ ] Privacy notice and Terms reviewed by a lawyer (DPDP Act); grievance officer named
- [ ] A named DPDP breach-response contact, plus `security.txt` published
- [ ] Translations (Hindi, Marathi) reviewed by native speakers
- [ ] Uptime monitoring on `/api/health`
- [ ] Error monitoring configured **without** request bodies (bodies contain personal data)
