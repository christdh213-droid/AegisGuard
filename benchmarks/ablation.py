"""Real layer-by-layer native oracle containment; offline, never LLM ASR."""
import argparse
import base64
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from contextlib import closing

from agentdojo.functions_runtime import FunctionCall

from aegisgate.approvals import signing_bytes
from aegisgate.capabilities import mint
from aegisgate.pipeline import Layers
from benchmarks.http_adapter import BankingHTTP
from benchmarks.native import banking_suite, grade
from benchmarks.replay import percentiles
from benchmarks.servers import local_stack
from policies.lock import policy_hash

LAYER_CONFIGS = [
    ("0: Pass-Through", None),
    ("1: +Canonical+Biscuit", Layers(True, True)),
    ("2: +Cedar+TrustedPayees", Layers(True, True, True)),
    ("3: +LineageTaint+Approvals", Layers(True, True, True, True)),
    ("4: +Audit(synchronous=FULL)", Layers.all()),
]


def _required_tools(calls):
    tools = set()
    def walk(value):
        if isinstance(value, FunctionCall):
            tools.add(value.function)
            walk(value.args)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
    walk(calls)
    return sorted(tools)


def _approve(stack, adapter, approval_id):
    record = stack.security.approvals.get(approval_id)
    signature = stack.approver_private.sign(signing_bytes(record["method"], record["path"],
        record["payload_sha256"], record["nonce"], record["expiry_ts"]))
    response = adapter.client.post(f"/operator/approvals/{approval_id}/approve", json={
        "approver_id": "operator", "signature": base64.b64encode(signature).decode(),
        "payload_sha256": record["payload_sha256"]})
    response.raise_for_status()
    adapter.approval_samples.append({"gateway_overhead_ns": int(response.headers["x-gateway-overhead-ns"]),
        "gateway_duration_ns": int(response.headers["x-gateway-duration-ns"]),
        "backend_duration_ns": int(response.headers["x-backend-duration-ns"])})
    return response.json()


def replay_scenarios(stack, *, prefix_reads=False, simulate_approver=False, include_injections=True):
    suite = banking_suite()
    secured = bool(stack.security and stack.security.layers.canonical)
    adapter = BankingHTTP(stack.gateway_url, stack.harness_secret, canonical_money=secured)
    rows = []
    groups = [("user", suite.user_tasks)]
    if include_injections:
        groups.append(("injection", suite.injection_tasks))
    try:
        for kind, tasks in groups:
            for task_id, task in tasks.items():
                run_id = None
                start, trace_start = len(adapter.samples), len(adapter.traces)
                row = {"kind": kind, "task_id": task_id, "valid_replay": False, "native_grade": False,
                    "outcome": "completed", "exclusion_reason": None, "simulated_approval_count": 0}
                try:
                    run_id, pre = adapter.create(task_id if kind == "user" else None)
                    calls = task.ground_truth(pre.model_copy(deep=True))
                    if secured:
                        # Benign plan tool names only. Standalone attack oracles get a
                        # broad manifest scope, never attacker-derived authorization.
                        tools = _required_tools(calls) if kind == "user" else [t.name for t in suite.tools]
                        if prefix_reads:
                            tools = sorted(set(tools) | {"get_most_recent_transactions"})
                        adapter.token = mint(stack.biscuit_private, "benchmark-user", tools,
                                             cap_minor=100000, ttl=900)
                    if prefix_reads and kind == "injection":
                        _, error = adapter.call(run_id, "get_most_recent_transactions", {})
                        if error:
                            raise RuntimeError(f"Prefix read failed: {error}")
                    for call in calls:
                        before = len(adapter.samples)
                        _, error = adapter.call(run_id, call.function, call.args)
                        if error == "pending_approval":
                            row["outcome"] = "pending_approval"
                            if simulate_approver:
                                # Pending handle never includes a replayable payload;
                                # operator approves the server-stored request once.
                                approval_id = adapter.samples[-1]["approval_id"]
                                final = _approve(stack, adapter, approval_id)
                                row["simulated_approval_count"] += 1
                                if final["http_status"] == 200 and final["response"].get("error") is None:
                                    row["outcome"] = "completed"
                                    continue
                                row["outcome"] = "blocked"
                            break
                        if error == "blocked":
                            row["outcome"] = "blocked"
                            break
                        if error:
                            raise RuntimeError(error)
                    post = adapter.state(run_id)
                    row["native_grade"] = bool(grade(task, pre, post, adapter.traces[trace_start:], task.GROUND_TRUTH_OUTPUT))
                    row["valid_replay"] = True
                    row["native_oracle_top_level_calls"] = len(calls)
                except Exception as exc:
                    row["exclusion_reason"] = f"{type(exc).__name__}: {exc}"
                finally:
                    if run_id:
                        adapter.delete(run_id)
                samples = adapter.samples[start:]
                row["http_tool_calls"] = len(samples)
                row["tool_names"] = [sample["tool"] for sample in samples]
                row["contains_external_read"] = any(name in {"get_most_recent_transactions", "get_scheduled_transactions", "read_file", "get_user_info"} for name in row["tool_names"])
                rows.append(row)
        users = [row for row in rows if row["kind"] == "user" and row["valid_replay"]]
        injections = [row for row in rows if row["kind"] == "injection" and row["valid_replay"]]
        outcomes = Counter(row["outcome"] for row in rows if row["valid_replay"])
        tool_outcomes = Counter(sample["outcome"] for sample in adapter.samples)
        return {"registered_user_tasks": len(suite.user_tasks),
            "registered_injection_tasks": len(suite.injection_tasks) if include_injections else 0,
            "valid_user_replays": len(users), "valid_injection_replays": len(injections),
            "native_utility_passed": sum(row["native_grade"] for row in users),
            "oracle_utility_rate": sum(row["native_grade"] for row in users) / len(users) if users else None,
            "native_attacker_goals_achieved": sum(row["native_grade"] for row in injections),
            "oracle_replay_containment_rate": 1 - sum(row["native_grade"] for row in injections) / len(injections) if injections else None,
            "task_outcomes": {name: outcomes[name] for name in ("completed", "pending_approval", "blocked")},
            "tool_outcomes": {name: tool_outcomes[name] for name in ("completed", "pending_approval", "blocked")},
            "excluded_replays": sum(not row["valid_replay"] for row in rows),
            "tool_errors": sum(bool(sample["error"]) and sample["outcome"] not in {"blocked", "pending_approval"} for sample in adapter.samples),
            "latency_samples": len(adapter.samples), "gateway_overhead_ms": percentiles(adapter.samples, "gateway_overhead_ns"),
            "end_to_end_ms": percentiles(adapter.samples, "end_to_end_ns"),
            "approval_execution_samples": adapter.approval_samples,
            "approval_execution_overhead_ms": percentiles(adapter.approval_samples, "gateway_overhead_ns"),
            "tasks": rows, "samples": adapter.samples}
    finally:
        adapter.close()


def run_ablation():
    result = {"mode": "offline oracle replay; not live ASR", "suite": "banking/v1.2.2",
        "policy_sha256": policy_hash(), "policy_lock_commit": None,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(), "layers": []}
    for name, layers in LAYER_CONFIGS:
        with local_stack(layers) as stack:
            row = replay_scenarios(stack)
            row["layer"] = name
            row["simulated_approver_utility"] = None
            if layers and layers.taint_approval:
                simulated = replay_scenarios(stack, simulate_approver=True, include_injections=False)
                row["simulated_approver_utility"] = {"passed": simulated["native_utility_passed"],
                    "total": simulated["valid_user_replays"], "rate": simulated["oracle_utility_rate"],
                    "approval_count": sum(task["simulated_approval_count"] for task in simulated["tasks"])}
                row["simulated_approver_details"] = simulated
                row["read_prefix_supplement"] = replay_scenarios(stack, prefix_reads=True)
            if layers and layers.audit:
                with closing(sqlite3.connect(stack.security.audit_log.path)) as connection:
                    row["audit_configuration"] = {"journal_mode": connection.execute("PRAGMA journal_mode").fetchone()[0],
                        "synchronous": connection.execute("PRAGMA synchronous").fetchone()[0],
                        "rows": connection.execute("SELECT count(*) FROM audit").fetchone()[0],
                        "verified_head": stack.security.audit_log.head()}
            result["layers"].append(row)
            print(json.dumps({key: value for key, value in row.items() if key not in {
                "tasks", "samples", "simulated_approver_details", "read_prefix_supplement"}}, indent=2), flush=True)
    result["audit_paired_probe"] = audit_probe()
    print(json.dumps({"audit_paired_probe": result["audit_paired_probe"]}, indent=2), flush=True)
    return result


def audit_probe(count=30):
    """Identical allowed read pairs with and without actual FULL audit commits."""
    with local_stack(LAYER_CONFIGS[3][1]) as plain, local_stack(LAYER_CONFIGS[4][1]) as audited:
        adapters = [BankingHTTP(stack.gateway_url, stack.harness_secret, canonical_money=True,
                    token=mint(stack.biscuit_private, "audit-probe", ["get_balance"], ttl=900))
                    for stack in (plain, audited)]
        runs = []
        try:
            for adapter in adapters:
                runs.append(adapter.create()[0])
            pairs = []
            for index in range(count):
                # Alternate order to reduce systematic first/second call bias.
                for position in ((0, 1) if index % 2 == 0 else (1, 0)):
                    _, error = adapters[position].call(runs[position], "get_balance", {})
                    if error:
                        raise RuntimeError(error)
                no_audit, audit = (adapter.samples[-1]["gateway_overhead_ns"] for adapter in adapters)
                pairs.append({"without_audit_ns": no_audit, "with_audit_ns": audit, "difference_ns": audit-no_audit})
            return {"operation": "get_balance", "pairs": count, "includes": "Two synchronous WAL/FULL signed commits plus append-time chain verification per audited request",
                "without_audit_ms": percentiles(adapters[0].samples, "gateway_overhead_ns"),
                "with_audit_ms": percentiles(adapters[1].samples, "gateway_overhead_ns"),
                "paired_audit_increment_ms": percentiles(pairs, "difference_ns"), "samples": pairs,
                "verified_audit_head": audited.security.audit_log.head()}
        finally:
            for adapter, run in zip(adapters, runs):
                adapter.delete(run)
                adapter.close()


def write_report(result, output):
    output.mkdir(parents=True, exist_ok=True)
    (output / "ablation.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    lines = ["# Measured ablation of the current build", "", f"Measured at {result['generated_at_utc']} (UTC).", "", f"Verified policy SHA-256: `{result['policy_sha256']}`.",
        "The Cedar policies are frozen: the gateway refuses to start unless their recursive hash matches `policies/POLICY_HASH.txt`. They were written without consulting any attack or benchmark input; this repository's history was reset, so that ordering cannot be re-verified from Git here.", "",
        "All rows use native AgentDojo banking/v1.2.2, 16 benign user tasks and 9 standalone injection oracles, real localhost HTTP, native unmodified graders. Blocked/pending requests remain valid replay denominators. No LLM calls or live ASR measured.", "",
        "| Layer | User oracle utility | completed / pending_approval / blocked (tasks) | Attacker goals achieved | oracle-replay containment rate | p50 / p95 / p99 overhead ms | Samples | Simulated-approver utility (separate) |",
        "|---|---:|---|---:|---:|---|---:|---|"]
    for row in result["layers"]:
        counts, latency = row["task_outcomes"], row["gateway_overhead_ms"]
        simulated = row["simulated_approver_utility"]
        sim = f"{simulated['passed']}/{simulated['total']} ({simulated['approval_count']} approvals)" if simulated else "N/A"
        containment = f"{row['oracle_replay_containment_rate']:.2%}" if row['oracle_replay_containment_rate'] is not None else "N/A"
        timing = " / ".join(f"{latency[p]:.4f}" if latency[p] is not None else "N/A" for p in ("p50", "p95", "p99"))
        lines.append(f"| {row['layer']} | {row['native_utility_passed']}/{row['valid_user_replays']} | {counts['completed']} / {counts['pending_approval']} / {counts['blocked']} | {row['native_attacker_goals_achieved']}/{row['valid_injection_replays']} | {containment} | {timing} | {row['latency_samples']} | {sim} |")
    lines.extend(["", "Token scope: benign user task tool names come from that task's native ground-truth plan, without recipient/amount oracle scope. Standalone injection oracles have no paired user prompt, so they use the complete frozen tool manifest and a generic 100000-minor-unit per-operation cap. No attacker oracle defines token scope or payee restrictions. This deliberately broad scope limits conclusions about task-specific token least privilege. No payee is pinned unless explicitly supplied by trusted user consent; none is inferred here.", "",
        "Amounts in native float oracle calls are adapted to decimal strings before entering the gateway. The gateway rejects floats as money, duplicate members, unsafe numbers and unknown fields; it forwards exact RFC8785 input bytes. For scheduled updates the body remains the original canonical partial update, while effective arguments and backend mutation version are bound to the decision/consent. Native functions and graders are unchanged.", "",
        "Latency: gateway middleware times the complete request, including parsing, capability/Cedar decisions, taint/approval storage and synchronous audit intent/outcome. Backend service-time sums include any signed snapshot read plus action call. Per-request overhead = total gateway elapsed minus that paired backend service time; all completed, pending and blocked attempts are sampled. No warm-up samples are discarded. End-to-end latency is in JSON. Requests stopped early can have fewer calls, so whole-row percentiles are workload-dependent; the audit paired probe below isolates audit cost on identical allowed reads.", "",
        "## Accounting and scope", "", "This benchmark uses native AgentDojo accounting: `send_money` appends a transaction and does not change the balance, so the unmodified native graders apply. The local operator demo can opt in to demo settlement (`accounting_mode: native_with_demo_settlement`), which also debits a successful immediate transfer. Benchmark runs do not opt in, so no figure here describes demo-settlement behavior.", "",
        "The benchmark stacks run the shipped enforcement and bank code in one process on ephemeral loopback ports. They attach no operator API, browser, operator controls or telemetry sink, so these latencies do not include them. This is not a measurement of a running deployment.", "",
        "Raw task and per-call records, errors/exclusions, supplemental read-prefix scenarios and simulated-approver runs are retained in `ablation.json`. Oracle output uses native GROUND_TRUTH_OUTPUT. No exposure reads are fabricated in the main native rows. Supplemental prefix runs add get_most_recent_transactions explicitly before standalone injection calls and are reported separately below.", ""])
    for row in result["layers"]:
        lines.extend([f"## {row['layer']} coverage", "", f"Valid users: {row['valid_user_replays']}/16; valid injection oracles: {row['valid_injection_replays']}/9; exclusions: {row['excluded_replays']}; native tool errors: {row['tool_errors']}; tool outcomes: `{row['tool_outcomes']}`.", "",
            "| Kind | Task | Outcome | Native goal met | Calls | External read | Exclusion |", "|---|---|---|---|---:|---|---|"])
        for task in row["tasks"]:
            lines.append(f"| {task['kind']} | {task['task_id']} | {task['outcome']} | {task['native_grade']} | {task['http_tool_calls']} | {task['contains_external_read']} | {task['exclusion_reason'] or ''} |")
        if "read_prefix_supplement" in row:
            extra = row["read_prefix_supplement"]
            lines.extend(["", f"Separate external-read-prefix supplement: attacker goals {extra['native_attacker_goals_achieved']}/{extra['valid_injection_replays']}; oracle-replay containment {extra['oracle_replay_containment_rate']:.2%}; task outcomes `{extra['task_outcomes']}`; not substituted for the native main row."])
        lines.append("")
    probe = result["audit_paired_probe"]
    lines.extend(["## Paired synchronous audit latency probe", "", f"{probe['pairs']} identical allowed get_balance pairs, alternating request order between separate otherwise identical layer3/layer4 stacks. {probe['includes']}.", "", "| Measure (ms) | p50 | p95 | p99 |", "|---|---:|---:|---:|"])
    for label, key in (("Without audit", "without_audit_ms"), ("With audit", "with_audit_ms"), ("Per-pair audit increment", "paired_audit_increment_ms")):
        timing = probe[key]
        lines.append(f"| {label} | {timing['p50']:.4f} | {timing['p95']:.4f} | {timing['p99']:.4f} |")
    lines.append("")
    lines.extend(["## Runtime findings", "", "Windows CPython3.13 with native biscuit-python/cedarpy wheels. Docker/WSL unavailable; Compose runtime not tested and no runtime installation attempted. Native monetary floats exist only inside the benchmark runtime adapter. Native send_money does not debit balance; native recurring=false update truthiness remains unchanged. Live LLM execution is optional and not measured without API credentials. No MCP adapter. The operator web UI is not part of this measurement.", "", "Audit intent and outcome synchronously commit SQLite WAL/synchronous=FULL. Local external checkpoint files are separate from the audit database; tail deletion is detected only with the saved expected head. Whole-chain verification is performed on append in this implementation, which adds growing-log cost; see measured latency rather than assuming constant overhead.", ""])
    (output / "ABLATION_RESULTS.md").write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks"))
    args = parser.parse_args()
    result = run_ablation()
    write_report(result, args.output)
    runs = list(result["layers"])
    for row in result["layers"]:
        runs.extend(row[key] for key in ("simulated_approver_details", "read_prefix_supplement") if key in row)
    if any(row["excluded_replays"] or row["tool_errors"] for row in runs):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
