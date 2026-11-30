# Project: Hetu (Build2036 Hackathon)

Multi-agent assistant that assesses a user's readiness to start a business (physical, hybrid, or fully digital), builds a roadmap, and fills government forms in a browser. The user always performs the final submission.

## Non-negotiable: Security & Explainable AI

The full spec is in [docs/SECURITY_AND_XAI.md](docs/SECURITY_AND_XAI.md). Read it before building any feature. Every change must satisfy its §5 checklists.

Hard rules:
1. No raw PII in any LLM call. Tokenize via the PII vault; resolve tokens locally only when typing into a form.
2. Never store the full Aadhaar number. Display it masked only (XXXX-XXXX-1234).
3. The agent never submits, pays, signs, or enters an OTP. Enforce this in code with the click guard and action allowlist.
4. The browser can only reach allowlisted domains, enforced at the network layer.
5. Decisions (readiness stage, eligibility, task tags) come from deterministic rules. The LLM extracts inputs and explains results; it does not decide.
6. Every decision emits a Decision Record (inputs, rule, simple + detailed explanation, sources, confidence, counterfactual).
7. Every filled field has provenance: source, method, confidence, and verifier status.
8. The Verifier must confirm report == vault == DOM == rendered screen before submit is unlocked.
9. Every piece of data has a deletion trigger. Logs are PII-free.
10. Never guess silently. When confidence is low, ask the user.

Demo constraint: use sandbox replicas of government portals (Udyam, GST, FSSAI), not live sites. Restricted APIs (DigiLocker, PAN verification) are unavailable; use Aadhaar Secure QR (offline), local OCR, and manual entry with validators.
