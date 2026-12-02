# Security design and limitations

Aegis Guard is an educational and portfolio project. It has not had an independent security audit or penetration test, and **it is not suitable for protecting real financial transactions.** This document states what is enforced, how that is tested, and what is deliberately out of scope.

## What is enforced

| Control | Where | How it is checked |
|---|---|---|
| Strict request canonicalization (duplicate keys, unsafe integers, non-finite numbers, float money rejected; RFC 8785 bytes) | `aegisgate/canonical.py` | `tests/test_primitives_1b.py`, `tests/test_parser_differential.py` (parser differential tests) |
| Capability tokens: Biscuit, Ed25519, per-operation cap, expiry of at most 900 s, tool allow-list, attenuation | `aegisgate/capabilities.py` | `tests/test_primitives_1b.py`, `tests/test_gateway_1b.py` |
| Deterministic policy: Cedar rules and schema locked by hash; gateway refuses to start if they change | `policies/` | `python -m policies.lock`, `tests/test_gateway_1b.py` |
| Lineage taint: output of untrusted-content tools marks the caller's lineage; sensitive actions then need approval. A fresh HTTP client or caller-chosen session header cannot clear it | `aegisgate/pipeline.py` | `tests/test_gateway_1b.py`, `tests/test_gate_b.py` (session-laundering scenario) |
| Human approval: single-use, 60 s maximum, bound to canonical request hash, nonce, expiry, requester, lineage, policy hash and state version; claimed atomically before any bank I/O; replay, payload resubmission, self-approval and expiry rejected | `aegisgate/approvals.py`, `gateway/app.py` | `tests/test_approvals.py`, `tests/test_gateway_1b.py`, `tests/test_operator_api.py`, `tests/test_gate_c.py` (approve versus decline from independent connections) |
| Bank isolation: every bank route needs an Ed25519 signed envelope, 30 s freshness, durable nonce store | `aegisgate/envelope.py`, `backend/app.py` | `tests/test_envelope.py`, `tests/test_backend.py`, the direct-bypass scenario |
| Signed, hash-chained audit ledger written before forwarding; verification against an external checkpoint; safe tamper test on a copy | `aegisgate/audit.py`, `cli/verify_audit.py` | `tests/test_primitives_1b.py`, `tests/test_audit_cli.py`, `tests/test_operator_api.py` |
| Operator plane: HttpOnly SameSite=Lax sessions, CSRF on every mutation, exact-origin CORS, agent bearer tokens refused with 403 on every route, human accounts allow-listed | `operator_api/` | `tests/test_operator_api.py`, `tests/test_operator_m2_edges.py`, `tests/test_gate_c.py` |
| Recipient registry changes need a second distinct account; ordering of audit record, state change and outcome record is fixed and fault-injected | `gateway/registry.py` | `tests/test_gate_c.py` |
| Telemetry cannot affect decisions: bounded non-blocking queue; identical outcomes with no sink, an active sink, a full sink and a failing sink | `aegisgate/events.py` | `tests/test_events_m2.py` |
| Untrusted text is rendered as escaped plain text; no `dangerouslySetInnerHTML` (lint rule `react/no-danger`); control characters shown as escapes | `frontend/`, `aegisgate/approvals.py` | `frontend/e2e/*.spec.ts` (hostile-markup cases) |

## Known limitations

These are real, and you should know them before relying on any claim about this project.

**It is a simulation.**
- The bank is AgentDojo's banking environment. Native AgentDojo `send_money` records a transfer without debiting the balance. The demo can opt in to an adapter that debits successful immediate transfers so balances move; every response labels this `native_with_demo_settlement`.
- The demo scenarios replay scripted agent actions. **No language model runs in the demo**, so it does not measure whether any model would follow an injected instruction. The offline benchmark is an oracle replay, not an attack success rate. A paid live runner (`benchmarks/live.py`) exists and needs your own API key; its results are not part of this repository.
- Residual risk is visible rather than hidden. The benchmark report lists the recorded attacker goal that the full build does not stop and why.

**Authentication is demo-grade.**
- Two fixed human accounts, `operator_alice` and `operator_bob`. Their random passwords are generated on first run into `secrets/operator-login.local.json` (plaintext, local, ignored by Git) so a person can sign in. Stored hashes are salted PBKDF2-HMAC-SHA256, 210,000 iterations.
- **There is no login rate limiting, lockout or multi-factor authentication.** Do not expose the operator API beyond loopback.
- Cookies carry `Secure` only when the configured frontend origin is HTTPS. The demo runs over HTTP on loopback.
- The optional local login alias file (`secrets/operator-aliases.json`) maps a display name to one of the two real accounts, only in demo mode. Signed records always use the real account.
- No HTTP security headers (CSP, frame options) are configured. The UI is served by Vite's development server, not a production web server.

**Approval signing is server-side.** The operator process holds the approver private keys and signs after a human clicks Approve. A real deployment would have each reviewer sign on their own device (WebAuthn or a hardware key). The gateway still verifies a registered approver's Ed25519 signature over the exact stored payload.

**Stored data.**
- A pending approval record holds the agent's bearer token (needed to re-verify authority at execution). The token is never shown in the UI, but the local SQLite file is unencrypted.
- Audit tail truncation is detectable **only** against an externally saved checkpoint head. Row edits are always detected.
- All state is SQLite with one worker per service. There is no high availability and no multi-host story.

**Guards that are not there.** Minting an agent permission and the two recipient-change routes require a signed-in human but have no demo or test-mode guard in either service. This is by design for the demo and is noted in `OPERATOR_PLANE.md`.

**Platform coverage.** Everything was developed and verified on Windows 11 with Python 3.13, Node.js 24 and Chrome. The launcher is PowerShell. The Docker image and Compose file are provided but were **never built or run** by the author, so container runtime isolation is unverified. Linux and macOS are untested locally.

**Uncertainty is reported, not hidden.** If the process stops between a bank call and its outcome record, the ledger shows an unresolved intent and nothing is retried automatically. A recipient change can be committed while its outcome record is missing; the API reports that case as `change_unrecorded` and never claims nothing changed. The audit ledger and gateway state are separate databases, and no cross-database atomicity is claimed.

## Dependency checks

Run on 2026-12-03 against the dependency set in this repository:

- `pip-audit` on all 85 installed Python packages: no known vulnerabilities.
- `npm audit`: initially one critical advisory in `cross-spawn`, a development-only transitive dependency of ESLint (`npm audit --omit=dev` reported none). It was fixed by updating one entry in `frontend/package-lock.json`; `npm audit` now reports none.

These are point-in-time results. Enable Dependabot or rerun the tools before relying on them.

## Secrets and this repository

No credentials, keys, databases, logs, test traces or personal data are committed. `.gitignore` excludes `secrets/`, key files, SQLite files and local runtime data. `.env.example` contains placeholders only. Keys and passwords are generated locally by `scripts/generate_keys.py` and `scripts/generate_operator_keys.py` (the launcher runs both). The release was checked with a pre-publication scan for credential-shaped strings and for the real values held by the author's private development environment; see the release notes in the README.

## Reporting a vulnerability

Please do not post exploit details in a public issue. Open an issue asking for a private channel, or use GitHub's private vulnerability reporting if it is enabled on this repository.
