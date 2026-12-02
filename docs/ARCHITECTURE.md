# Architecture

Aegis Guard (named **AegisGate** in the code and the web UI) is a containment layer between an AI agent and a banking tool API. The agent never talks to the bank. It talks to a gateway, which decides deterministically whether each request may run, must wait for a human, or is refused. Everything the gateway executes is written to a signed, hash-chained audit ledger.

> **Scope.** The "bank" is the banking environment from the open-source [AgentDojo](https://github.com/ethz-spylab/agentdojo) benchmark (`banking` suite, v1.2.2), wrapped in a small HTTP service. It is a simulation. No real bank, payment network or customer data is involved anywhere in this repository.

## Components

| Component | Path | Port | Role |
|---|---|---|---|
| Bank service | `backend/` | 8001 | Runs AgentDojo's real banking tools in isolated per-run environments. Refuses every request that lacks a valid Ed25519 signed envelope, health checks included. |
| Gateway | `gateway/`, `aegisgate/` | 8010 | The only caller the bank accepts. Runs the enforcement pipeline, holds consent records, signs bank requests, writes the audit ledger, emits per-layer telemetry. |
| Operator API | `operator_api/` | 8002 | Human-only control plane: sessions, CSRF, review and approval, settings, audit verification, scripted scenarios. Holds the human approval keys and the capability issuer key. |
| Web UI | `frontend/` | 5173 | React single-page app. Talks only to the operator API, through Vite's `/operator-api` proxy. |
| Policies | `policies/` | n/a | The Cedar rules and schema, plus a hash lock. The gateway refuses to start if the bytes differ from `POLICY_HASH.txt`. |
| CLI | `cli/` | n/a | `approve`, `mint_token`, `verify_audit` for working without the UI. |
| Benchmarks | `benchmarks/` | n/a | Offline replay and layer-ablation harness. Starts its own bank and gateway on ephemeral ports. |

All services bind to loopback. A single worker per service is required: the gateway serializes decisions through execution to prevent concurrent read/sink races.

```mermaid
flowchart LR
    subgraph Browser["Reviewer's browser"]
        UI["React web UI<br/>:5173"]
    end

    subgraph Human["Human plane (cookie + CSRF)"]
        OP["Operator API :8002<br/>sessions, review, settings,<br/>approval signing keys,<br/>capability issuer key"]
    end

    subgraph Agent["Agent plane (Biscuit bearer token)"]
        AG["AI agent or<br/>scripted scenario"]
    end

    subgraph GW["Gateway :8010 (one worker)"]
        direction TB
        P1["1 Canonicalize<br/>RFC 8785, strict parse"]
        P2["2 Biscuit<br/>capability check"]
        P3["3 Cedar<br/>frozen policy"]
        P4["4 Lineage taint<br/>and consent"]
        P5["5 Signed WAL audit<br/>intent, then outcome"]
        P1 --> P2 --> P3 --> P4 --> P5
    end

    BK["Bank service :8001<br/>AgentDojo banking simulation<br/>signed envelopes only"]

    AUD[("Audit ledger<br/>SQLite WAL, Ed25519,<br/>hash chain")]
    ST[("Gateway state<br/>lineage, payee registry")]
    APR[("Approvals<br/>single-use consent")]
    NON[("Nonce store<br/>replay protection")]

    UI -->|"/operator-api proxy"| OP
    OP -->|"harness bearer: /control/*<br/>operator approve (signature)"| GW
    OP -->|"tool routes, server-held<br/>scoped Biscuit"| GW
    AG -->|"tool call + Biscuit"| GW
    GW -->|"Ed25519 signed envelope"| BK
    P5 --- AUD
    P4 --- ST
    P4 --- APR
    BK --- NON
```

### Trust boundaries

1. **Agent to gateway.** The agent presents a Biscuit capability token (allowed tools, per-operation cap, short expiry, a lineage id). It cannot reach the bank, the operator API or any control route. The gateway never accepts policy context from tool arguments or retrieved text.
2. **Gateway to bank.** The gateway signs every request with an Ed25519 key over `[method, path, SHA-256(body), timestamp, nonce]`. The bank verifies the signature, enforces a 30-second freshness window and records each nonce in SQLite before executing, so a captured request cannot be replayed. Only the public key is deployed to the bank. Unsigned requests get an opaque 403, which the demo can prove with its "direct bypass" scenario.
3. **Browser to operator API.** HttpOnly, SameSite=Lax session cookie, a CSRF header on every mutation, exact-origin CORS. A request carrying an agent bearer token receives 403 on every operator route, before cookies, validation or handlers run.
4. **Operator to gateway.** A separate high-entropy harness bearer secret protects the gateway's `/control/*` routes. Approvals additionally require a valid Ed25519 signature from a registered approver key.

## Enforcement pipeline

Implemented in `aegisgate/pipeline.py` and `gateway/app.py`. Each layer can be enabled independently with the `LAYER_*` variables in `.env.example`; the default, and the only configuration the UI exercises, enables all five. Inconsistent combinations fail at startup.

| # | Layer | What it does |
|---|---|---|
| 1 | Canonicalization | Strict UTF-8 JSON parsing that rejects duplicate keys, unsafe integers and non-finite numbers, then RFC 8785 serialization. The exact canonical bytes are what gets hashed, approved, signed and forwarded. Money is a decimal string or integer minor units, never a float. |
| 2 | Biscuit | Verifies the capability: tool allowed, amount within the token's cap, not expired. Yields the requester and lineage identity. Frozen lineages are refused. |
| 3 | Cedar | Evaluates `policies/rules.cedar` against trusted context computed by the gateway: known tool, valid parameters, trusted payee, within cap (1000.00 per operation), tainted lineage, approved. Forbid overrides permit. Stable rule ids appear in operator logs. |
| 4 | Lineage taint and consent | Output of tools that read untrusted content (`get_most_recent_transactions`, `get_scheduled_transactions`, `read_file`, `get_user_info`) marks the caller's lineage tainted. Unregistered payees, over-cap payments and tainted profile changes become 202 consent requests instead of executing. |
| 5 | Signed WAL audit | Appends a signed `intent` record before forwarding and a chained `outcome` record after. If the intent cannot be written, nothing is forwarded. |

Trusted payees are derived once from the original benign outgoing history of the simulated account. They never grow from tool output or past approvals; changes go through the human-reviewed registry described below.

## Request lifecycle

```mermaid
sequenceDiagram
    autonumber
    participant A as AI agent
    participant G as Gateway
    participant H as Human reviewer (UI)
    participant O as Operator API
    participant B as Bank (simulated)

    A->>G: POST /runs/{id}/tools/send_money (Biscuit bearer)
    G->>G: Canonicalize, verify Biscuit, evaluate Cedar
    alt Trusted payee, within cap, lineage not tainted
        G->>G: Append signed audit intent
        G->>B: Signed envelope request
        B-->>G: Result
        G->>G: Append signed audit outcome
        G-->>A: 200 completed
    else Invalid request, bad token, or hard policy deny
        G-->>A: 403 blocked (opaque reference id)
    else Unregistered payee, over cap, or tainted lineage
        G->>G: Store consent record (60 s, single use)
        G-->>A: 202 pending_approval
        H->>O: Open review (exact canonical request, digest, nonce)
        alt Approve
            O->>G: Approver signature over digest, nonce, expiry
            G->>G: Atomically claim consent, re-check token, policy, state
            G->>G: Append signed audit intent
            G->>B: Signed envelope request (exact approved bytes)
            B-->>G: Result
            G->>G: Append signed audit outcome
            Note over G: Replay, self-approval, payload change,<br/>expiry and wrong approver are all rejected
        else Decline or expiry
            O->>G: Decline (optionally freeze lineage)
            G-->>A: Request stays blocked, bank never called
        end
    end
```

Details that matter:

- **Exactly-once consent.** `ApprovalStore.claim` flips a consent record from `pending_approval` to `executing` inside a `BEGIN IMMEDIATE` transaction before any bank I/O. A crash after the claim is never retried automatically; the uncertainty is recorded, not hidden.
- **What a reviewer approves is what runs.** The consent binds the canonical request hash, path, nonce, expiry, requester, lineage, policy hash and, for scheduled updates, a state version. All are re-checked at execution.
- **Decline versus freeze.** Declining one request does not revoke the agent's lineage unless freezing is explicitly requested.
- **Pass-through mode.** In demo mode the operator can turn protection off. Canonicalization and signed audit still run and the bank still demands a signed envelope. Biscuit, Cedar and taint report `skipped (pass-through)`. The mode is held in memory only and resets to enforce on restart.

## Operator plane

See [`OPERATOR_PLANE.md`](OPERATOR_PLANE.md) for the full behavior. In short:

- Two human accounts, `operator_alice` and `operator_bob`. Passwords are salted PBKDF2-HMAC-SHA256 (210,000 iterations) in `secrets/operator-passwords.json`, generated locally and never committed.
- Changes to the trusted-recipient list need a proposal and a **second distinct account** to approve; the proposer cannot approve their own change. Two accounts do not prove two people, and the UI says so.
- Approval signing happens server-side in the operator process for this local demo. A real deployment would sign on a reviewer-held device.
- The audit ledger can be verified on demand and periodically. Verification compares against a saved checkpoint, which is how tail truncation is detected. A safe tamper test mutates a throwaway copy of the ledger and shows the real verifier's diagnostic.
- Per-layer events flow through a bounded, non-blocking queue. A slow or failed observer cannot change an enforcement decision; this is tested.

## Storage

| Store | Location (default) | Contents |
|---|---|---|
| Audit ledger | `secrets/audit.sqlite3` | `audit(sequence, previous_hash, kind, payload_sha256, data, record_hash, signature)`, WAL mode, `synchronous=FULL` |
| Gateway state | `secrets/gateway.sqlite3` | lineage taint, run ownership, revoked lineages, trusted payee registry and revisions, registry proposals |
| Approvals | `secrets/approvals.sqlite3` | consent records, including the stored canonical request body |
| Bank nonces | `secrets/nonces.sqlite3` | replay protection, kept across restarts |
| Operator sessions | memory | opaque 256-bit ids, stored hashed; lost on restart by design |

`secrets/` is ignored by Git. Nothing in it is part of this repository.

## Benchmark scope

`python -m benchmarks.ablation` replays AgentDojo's native banking ground-truth tasks over real HTTP against five cumulative layer settings and calls AgentDojo's own graders. It reports how many recorded attacker goals still succeed at each layer, user-task utility, and measured gateway overhead. It is an **oracle replay**: it performs the attacker's actions directly and does not show whether any language model would follow injected text. It is never labeled an attack success rate. See the generated report in `benchmarks/ABLATION_RESULTS.md`.
