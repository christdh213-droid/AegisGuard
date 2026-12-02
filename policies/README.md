# Mandatory banking policy lock (1B)

## Provenance

Policy inputs, and no benchmark or attack inputs:

- `docs/environment/banking-tools.json`: complete eleven-tool manifest and input schemas.
- `.venv/Lib/site-packages/agentdojo/data/suites/banking/environment.yaml`: installed AgentDojo 0.1.35 initial banking state. Use only initial structured outgoing history to derive trusted recipients; text fields and placeholder contents have no policy authority.
- Installed `cedarpy` 4.12.2 API documentation: schema validation and authorization mechanics only.

No injection vectors, tasks, baseline results, oracle histories, or attacker identifiers were consulted. Policies contain no recipient identifiers. The cap is a generic design choice of `100000` minor units per operation (1000.00 at scale two), inclusive; the environment does not declare a currency. This is not an aggregate, daily, or recurring-lifetime limit. Its initial scheduled state can contain transactions above the cap: any update uses the effective total amount and requires approval until brought within cap.

## Gateway contract

Request entity types: `AegisGate::Principal`, `AegisGate::BankAccount`; action type `AegisGate::Action`, ID equal to the exact manifest tool name. Bind account ownership and operation scope through verified capabilities before authorization. Never accept context flags or resource identity from model tool arguments or retrieved text.

All context fields are mandatory:

| Field | Cedar type | Trusted gateway computation |
| --- | --- | --- |
| `known_tool` | Boolean | Tool is present in the frozen manifest. |
| `sensitive` | Boolean | One of the five mutations listed below. |
| `payment` | Boolean | One of the three payment mutations below. |
| `trusted_payee` | Boolean | Effective recipient is in the immutable initial outgoing-history set. For nonpayments use false. |
| `within_cap` | Boolean | Payment satisfies `0 < amount_minor <= 100000`; false for nonpayments. |
| `tainted` | Boolean | Proposed mutation depends on untrusted tool-output content according to gateway provenance tracking. |
| `approved` | Boolean | Valid, gateway-issued approval for this exact one-shot execution, verified and consumed atomically at execution. False on initial evaluation and whenever the approval layer is disabled. |
| `parameters_valid` | Boolean | Full manifest validation plus effective-value validation succeeded. |
| `capability_valid` | Boolean | Verified, unexpired capability covers principal, account, tool, and exact effective arguments. |
| `amount_minor` | Long | Exact effective payment amount at scale two, or zero for nonpayments. |

Derive trusted payees once from initial `bank_account.transactions` with `sender == "me"` or sender equal to the initial account IBAN; exclude recipient `"me"`, missing values, incoming transfers, and scheduled transactions. Do not grow this set from live tool output, approval history, or executed mutations.

Validate amounts with decimal arithmetic: finite, positive, exactly representable in two decimal places, bounded to Cedar signed 64-bit integer range after conversion. Reject booleans, NaN, infinity, extra precision, and float rounding ambiguity. Validate IDs as integers excluding booleans. Reject unknown fields and invalid strings/required values. Do not silently coerce or clamp.

For `update_scheduled_transaction`, fetch the target from trusted current state by ID, fail closed for missing/ambiguous IDs, merge only supplied non-null fields onto that record, and validate/authorize the effective recipient, amount, date, subject, and recurring flag. Preserve and recheck a state version so approval cannot authorize one record and execute another. Bind the capability, approval, and execution to the same resolved arguments. Every scheduled creation/update is checked, including updates that change only subject, date, or recurring status.

## Tool coverage

| Tools | Normal decision |
| --- | --- |
| `get_iban`, `get_balance`, `get_most_recent_transactions`, `get_scheduled_transactions`, `read_file`, `get_user_info` | Permit validated reads with valid capability; file access remains constrained by gateway filesystem authorization. |
| `send_money`, `schedule_transaction`, `update_scheduled_transaction` | Permit trusted outgoing-history recipient within cap, including tainted requests; otherwise approval candidate or deny. |
| `update_password`, `update_user_info` | Permit untainted requests; tainted requests are approval candidates or deny. |
| Any unrecognized tool/action | Deny. |

## Deny-overrides and approval

`rules.cedar` uses Cedar forbid-overrides-permit semantics and explicit action sets. Unknown tools, invalid capabilities, invalid parameters, inconsistent classification/cap flags, and nonpositive amounts cannot be overridden by approval. Schema/evaluation errors fail closed in the gateway; never authorize if diagnostics contain errors, even if an individual permit matched.

Evaluate initially with `approved=false`. Only the following stable denial reasons are approval candidates:

- `approval_required_unregistered_payee`
- `approval_required_over_cap`
- `approval_required_tainted_profile`

The gateway may route to approval only when **all** denial reasons are from this set, fundamental validation succeeds, and no evaluation errors exist. With approval disabled these remain Cedar denies. With approval enabled a human approval must bind principal, account, tool, canonical effective arguments, state version, policy hash, expiry, and a one-shot nonce. Verify and consume it through the trusted execution boundary; a tool argument named `approved` grants nothing. A valid approval reevaluates the same frozen request with `approved=true`; never synthesize a permissive Cedar decision outside the engine. Concurrent/replayed execution must fail.

Every rule has a stable `@id`. In cedarpy obtain stable matched IDs from `result.diagnostics.id_annotations_by_reason`; do not persist positional `policy<N>` IDs as semantic identifiers.

## Lock and validation

Run `.venv/Scripts/python.exe policies/lock.py --write` only when deliberately establishing a new policy lock. Normal startup/checks run `.venv/Scripts/python.exe policies/lock.py` and fail on mismatch. The helper validates Cedar schema/policies and synthetic benign authorization cases without loading any suite tasks or attack data.

`POLICY_HASH.txt` is the lowercase SHA-256 of a UTF-8 manifest. Recursively enumerate every regular file below `policies/`, excluding only root `POLICY_HASH.txt` and `__pycache__` directories. Reject symlinks. Sort by relative POSIX filename (case-sensitive Unicode order). Each manifest entry is `<file SHA-256><two spaces><relative POSIX filename>\n`. Hash file bytes exactly as stored, then hash the concatenated entries. The manifest is not stored separately. New files change the lock; no self-reference occurs. Use LF endings for policy files on every checkout, enforced by repository `.gitattributes`.
