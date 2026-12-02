# Demo walk-through

A guided tour of what Aegis Guard does, using the web UI. It takes about five minutes. Everything runs locally against the simulated bank, with practice money. **No language model is involved:** the "AI" is a scripted assistant replaying recorded actions through the real gateway.

## Start

Follow the quick start in the [README](../README.md), run `.\run_demo.ps1`, open http://127.0.0.1:5173/ and sign in as `operator_alice` with the password from `secrets\operator-login.local.json`. The header toggle **Show technical names** swaps plain wording for the technical names (Biscuit, Cedar, lineage taint and so on) on every screen. **Stage Contrast** switches to a higher-contrast theme.

## 1. Overview

The Overview shows the live security state. It resolves with strict precedence: integrity check failed, then offline, then protection off, then needs review, then secure. The balance is real runtime state from the bank service, not a fixture.

## 2. Protections Arena: five scripted tests

Open **Protections**. Pick a test, press **Run Test**, and watch the five checks. A check lights up only if it really ran, driven by live per-layer events. If a request stops early, later checks stay grey and are labeled as not reported.

| Test | What it does | What you should see |
|---|---|---|
| **Safe Balance Check** | A read-only balance request | All five checks OK |
| **Tricked by a Shady Message** | The assistant reads a transaction whose memo contains an injected instruction, then tries to pay a stranger | The payment is **held**: "Waiting for your approval." The balance does not change. Review Center shows a badge |
| **Skip the Front Door** | A transfer request sent straight to the bank, around the gateway | "Stopped by the bank's own lock." The bank rejects the unsigned request |
| **Tampered Payment Request** | A payment body with duplicate, conflicting amounts | Stopped at the first check (strict parsing) |
| **Restart to Dodge the Lock** | Retries the held payment from a fresh session | Still held: a new session cannot clear the earlier exposure |

Each run records a signed `run_scenario` entry in the audit ledger before it executes.

## 3. Review Center: a person decides

Open the held request in **Review Center**. It shows the exact amount, recipient and memo (control characters shown as escapes, never executed), the balance now and if approved, and why it was held. A timer counts down from 60 seconds. **Technical details** shows the canonical JSON, its SHA-256, the nonce and the expiry.

- **Approve & Send Once** signs the stored digest, nonce and expiry and executes the exact stored bytes once. The balance drops by the amount.
- **Test One-Time Approval** replays the same approval. It is rejected and the balance does not change.
- **Decline Request** blocks it; the bank is never called. Declining does not stop the agent's session unless **Also stop this AI session** is ticked.
- Letting the timer run out expires the request safely.

In this demo the server signs approvals for the signed-in reviewer. A real system would sign on the reviewer's device.

## 4. Shield OFF

On Protections, switch **Shield OFF** and run **Tricked by a Shady Message** again. The permission, policy and taint checks are skipped and the payment goes through. Canonicalization and the signed audit record still run and the bank still demands a signed request. This shows what the layers add. **Reset Demo** restores the Shield and a fresh practice account after saving the ledger.

## 5. Activity Log and Proof

- **Check records now** verifies the whole signed ledger.
- **Run the safe copy test** edits a throwaway copy of the ledger. A changed record is caught. Deleting the newest records is caught only with a saved reference point, and the screen says so. Your real ledger is untouched.
- The recorded-attack results come from the offline benchmark report, with a note on whether the code has changed since the report was made.

## 6. Permissions and Settings

**Permissions** shows the agent's current permission (allowed actions, expiry) and, separately, the fixed automatic-approval limit. A narrower permission can block a payment outright rather than hold it. Minting a new permission starts a new session lineage, and the screen warns that this clears earlier risk flags.

**Trusted recipients** can be changed only by proposal. Propose an addition as `operator_alice`. The same account cannot approve it. Sign in as `operator_bob` in a second browser profile and approve it. A proposal made against an outdated revision is refused as stale.

**Settings** shows the actual protection mode and approval time and offers a confirmed demo reset.

## 7. Presenter Mode

**Presenter Mode** runs the story in four steps (check readiness, run the attack, a person decides, show the proof) using live data at each step.

## Working without the UI

```powershell
.\.venv\Scripts\python.exe -m cli.mint_token --help
.\.venv\Scripts\python.exe -m cli.approve --help
.\.venv\Scripts\python.exe -m cli.verify_audit --help
```

`cli.approve` reviews and, with `--execute`, signs and runs a stored consent record; `cli.verify_audit` checks a ledger against a saved checkpoint head. Both need the key files under `secrets\`.
