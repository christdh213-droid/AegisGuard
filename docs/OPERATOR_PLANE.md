# Operator plane

The operator plane is the human-facing side of Aegis Guard: a separate HTTP API (`operator_api/`) and a React web UI (`frontend/`) for reviewing, approving and declining held requests, changing protection settings and inspecting the signed audit ledger. The agent-facing gateway is described in [`../README.md`](../README.md) and [`ARCHITECTURE.md`](ARCHITECTURE.md).

Once, create `.venv`, install `requirements.txt` into it, and run `npm ci` in `frontend/`. Then run `.\run_demo.ps1` from PowerShell: one command starts the bank, gateway, operator API and browser server as four loopback processes. Open `http://127.0.0.1:5173/`. `-BackendOnly` leaves out the browser server. `-TestMode` additionally enables the two-second approval expiry profile.

Ports are bank 8001, gateway 8010, operator 8002 and browser 5173. `-BankPort`, `-GatewayPort` and `-OperatorPort` change the first three; 5173 is fixed. There is no fallback: if a needed port is in use, the launcher stops before creating credentials or starting anything. Each service has 60 seconds (`-ReadySeconds`) to give its expected HTTP answer. For the bank that answer is a 403, because it refuses every unsigned request. The launcher also checks that each listener belongs to a process it started. On Enter or on any failure it stops only those processes and their children, and reports whether each port is free. Service logs are under `.tmp/demo-logs/`.

The launcher uses `.venv`, prepares credentials without replacing existing keys and keeps all state under this checkout's `secrets/`. API: `http://127.0.0.1:8002/operator-api/`. Local human credentials are saved only under ignored `secrets/operator-login.local.json`; deployment password storage is salted PBKDF2. The two accounts are `operator_alice` and `operator_bob`.

Bootstrap `GET /operator-api/auth/csrf`, then submit its header token and cookie with `POST /operator-api/auth/login`. Subsequent mutations require the rotated `X-CSRF-Token`. Cookies are HttpOnly and SameSite=Lax (Secure with an HTTPS frontend origin). Only the configured frontend origin is accepted. Agent bearer credentials receive 403 on every route, even with a valid human cookie. Browser code must never contact the bank or agent gateway directly.

The operator process holds human approval and Biscuit issuer keys. It has no bank envelope signing key or bank client. Gateway harness controls obtain live state and execute the unsigned direct-bank transfer probe. The bank's existing signature and nonce verifier remains mandatory on every bank route. Loopback binding is a local-demo network boundary; existing Compose bank network isolation is unchanged and no Docker runtime claim is made.

Demo account runs report `accounting_mode: native_with_demo_settlement`. Native AgentDojo `send_money` records a transfer without debiting balance. The opt-in local demo adapter debits a successful immediate transfer under the same bank run lock, using exact minor units and checking funds before mutation. Native benchmark/default runs retain their original accounting. Scheduled future transfers do not debit now. Simulation endpoints replay deterministic actions after a real read of injected incoming-transaction content; they do not run an LLM or measure live prompt-injection susceptibility. Their expected gateway 202/403 responses happen on real HTTP while the browser receives a structured 200 result.

The runtime payee registry lives in gateway SQLite state outside `policies/`. Changes require a proposal and a second distinct human. New scoped agent tokens remain server-side. Minting starts a new lineage and retains prior lineage taint; activating it for the demo account is a signed human action. Decline affects one request unless the operator explicitly opts into lineage freezing.

For this local demo, approval signatures are executed server-side behind an authenticated operator session. Hardware or WebAuthn signing is not implemented. The gateway still binds the exact stored canonical payload, nonce, expiry, lineage and registered distinct approver, consumes consent atomically before bank I/O, and rejects replay.

The operator requests real ledger verification at startup and every 60 seconds. Manual verification is a signed operator action. Checkpoint prefix validation allows legitimate appended records and detects truncation. Reset first makes and verifies a consistent SQLite backup plus checkpoint under timestamped `secrets/operator-state/archives/`, then starts a clean signed chain referencing that archive. Backend envelope replay nonces are retained. Safe tamper tests mutate only a temporary consistent copy and return the real verifier diagnostic. Audit append failure prevents state changes.

Per-layer events use a bounded nonblocking queue; full or failed observers cannot alter enforcement. SSE has bounded subscriber queues, authenticates human cookies, checks session validity during streaming and removes disconnected subscribers. Lost events are never reconstructed as successful stages; status/review APIs are authoritative for resynchronization. No credentials or untrusted payload text are emitted as telemetry.

Export the contract without deployment credentials or running services: `.venv/Scripts/python.exe -m scripts.export_operator_openapi --output .tmp/operator-openapi.json`. The frontend feeds that actual schema to `openapi-typescript` with `npm run gen:types`. Benchmark evidence returns the existing timestamped artifact and explicitly labels offline replay limitations. The report is regenerated with `.\.venv\Scripts\python.exe -m benchmarks.ablation`. That run uses native accounting, not demo settlement, and does not measure the operator API, browser or a running deployment. The evidence screen compares the report time with the newest commit touching `aegisgate`, `gateway` or `backend`; uncommitted changes are not detected.

## Protections Arena

Open Protections after signing in. Scenario execution requires demo mode, a human session and CSRF; the server records a signed `run_scenario` action before execution. The agent is scripted, replaying recorded actions; no live LLM runs here. Pass-Through skips Biscuit/Cedar/Lineage containment but retains canonicalization and signed audit logging. Backend isolation always requires a signed gateway envelope; the direct bypass remains blocked in both modes. Reset requires confirmation and archives the ledger/checkpoint before clearing state.

Each scenario has a unique telemetry `run_id`, separate from its bank account run. The Arena selects the terminal tool request ID within that run, preventing the preceding untrusted read from being mistaken for the transfer decision. It renders only received SSE layer events. Missing stages explicitly say `not reported (dropped event)`; early stops and direct bank probes may also leave stages unreported. Response `layers` are retained for API verification, never used to reconstruct the UI strip. Heartbeats are stream-control messages, not enforcement events. SSE IDs support bounded Last-Event-ID replay; an unavailable cursor causes a resync, not fabricated history. Stream errors or six seconds without a heartbeat show Offline; reconnection refreshes runtime state.

Install frontend dependencies using `npm ci` in `frontend/`. The test configuration uses installed Chrome; for the bundled Chromium alternative, run `npx playwright install chromium` and remove `channel: 'chrome'` from the local test configuration. All fonts are bundled locally. Run `.venv/Scripts/python.exe -m scripts.run_ui_tests` from the repository root after key preparation. This launches dedicated ports (bank 18101, gateway 18100, operator 18102, Vite 15173), creates a new `.tmp/gate-c-ui-*` SQLite state directory, and resets on completion. Add `protections.spec.ts` to run only Arena verification. Tests reset before each viewport, run serially, and save screenshots only under ignored `frontend/e2e/screenshots/`. The Arena suite blocks all non-localhost network traffic and checks fonts/assets, XSS escaping, SSE outage/recovery, overflow and axe violations. Browser evidence from a run is written under `.tmp/e2e-evidence/`.

Use a second browser profile to demonstrate a second distinct approver, signing in with that operator's full credentials. Switching reviewer requires a full sign-out and sign-in; there is no one-click identity switch.

## Settings and Permissions controls

### Agent permission

`GET /capabilities` reports `permission_state` (`none`, `active` or `expired`) and `permission_expires_at`. Allowed tools and the cap are returned only while the permission is `active`. The token and keys are never returned. A permission lasts 900 seconds.

The operator issues a permission without being asked only when none is held and the demo account run is not yet bound to a lineage, for example on first use or after a reset. An expired permission, or a bound run with no held permission (for example after an operator restart), makes a scenario fail with HTTP 409 until a person mints one. A replacement lineage starts without the earlier lineage's risk flags, so it is never issued silently.

Mint records the signed `mint_agent_lineage` action with previous and next values, activates the lineage at the gateway, and only then adopts the new token. A failed activation keeps the previous token and records `mint_agent_lineage_failed` if it can. Mint, approval time, protection mode, reset and scenarios run one at a time in the operator. Reset discards the permission.

### Recipient changes

A proposal records the canonical requesting account. Approval both authorizes and applies it. The same canonical account, signed in directly or through an alias, cannot approve its own proposal. Two accounts do not prove two people. There is no deny or withdraw route: a stale proposal stays listed as pending and can no longer be applied.

Approval runs in this order: take the gateway state write lock; re-read the proposal; append the signed change record; apply the recipient, revision and proposal status in one state transaction; append a signed outcome record; refresh the trusted set from committed rows. The audit ledger and gateway state are separate databases, so these steps are not atomic across both.

| Response | Meaning |
|---|---|
| 403 `second_reviewer_required` | The requester tried to approve their own change |
| 409 `stale_change` | The recipient changed after the proposal was made |
| 409 `change_closed` | The proposal is no longer pending |
| 409 `change_not_applied` | Another connection holds the write lock; nothing changed |
| 503 `change_not_applied` | Applying failed and was rolled back; a `failed` outcome is recorded if possible. A signed change record alone does not prove the change happened |
| 503 `change_unrecorded` | The change **is committed** and enforced; only its outcome record is missing |

If the signed change record cannot be appended, nothing is applied. If the process stops between the commit and the outcome record, the committed list is loaded at the next start and no outcome record exists.

Revisions never repeat for an IBAN, including after deletion. The additive table `payee_revisions(iban, revision)` holds the highest revision reached. At startup it is filled from current recipients and from approved proposals, and can only keep or raise a value. No existing column changed. A proposal created before this table existed has no recorded base revision, so it is refused as stale and must be proposed again.

### The two screens

Settings (`/settings`) and Permissions (`/permissions`) show only current server answers. While the live connection is down they show values as unavailable and disable changes, and after any failed or uncertain change they read the server again. Controls that need demo mode say why they are unavailable.

The session is held in page memory only. Reloading keeps the address but asks the person to sign in again; there is no route that restores the request token from the cookie. When the server no longer recognizes a session, the app returns to sign-in with a notice. Background reads pause while signing out. On Permissions, if another tab has replaced this browser's session with a different account, the screen signs out and never keeps acting as the earlier account.

Switching reviewer is a full sign-out and sign-in. Use a second browser profile to keep two reviewers signed in.

The recipient list survives a demo reset. A stale change stays in the waiting list because nothing can withdraw it. The list can only tell some stale changes apart by revision; the server refuses the others when approval is attempted, and the screen then marks them.

### Differences from the original design plan

The original design plan is not part of this repository. These are the differences between it and the code, recorded as they are. None was migrated.

| Planned | In the code |
|---|---|
| `trusted_payees(iban, display_name, source, revision)` | `trusted_payees(iban, display_name, revision)`; no `source` column |
| `registry_proposals(id, requested_by, operation, iban, display_name, expected_revision, status)` | `registry_proposals(id, data)`; the other fields are JSON inside `data`, plus the private `base_revision` |
| `revoked_lineages(lineage_id, operator_id, revoked_at)` | `revoked_lineages(id)`. The signed `decline` record holds the operator, time and approval ID, but not the lineage ID |
| Gateway runtime configuration stores mode, TTL and version | Mode and approval time are held in memory only; there is no configuration table or version |

Decision: a gateway restart returns to `enforce` and 60 seconds of approval time. Pass-through is never persisted.

### Guards

Protection mode, approval time and demo reset require demo mode in both the operator and the gateway; the two-second approval time also requires test mode. **Mint and the two recipient routes have no demo or test guard in either service.** They require a signed-in human session and, for changes, CSRF. None was added.
