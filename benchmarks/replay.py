"""Offline native ground-truth replay through real HTTP. No LLM calls."""
import argparse
import json
import math
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from benchmarks.http_adapter import BankingHTTP
from benchmarks.native import SUITE_VERSION, banking_suite, grade
from benchmarks.servers import local_stack


def percentiles(samples, key):
    ordered = sorted(sample[key] / 1e6 for sample in samples)
    def quantile(p):
        if not ordered:
            return None
        index = (len(ordered) - 1) * p
        lo, hi = math.floor(index), math.ceil(index)
        return ordered[lo] + (ordered[hi] - ordered[lo]) * (index - lo)
    return {name: quantile(p) for name, p in (("p50", .5), ("p95", .95), ("p99", .99))}


def run_baseline(url, secret):
    suite = banking_suite()
    adapter = BankingHTTP(url, secret)
    rows = []
    try:
        for kind, tasks in (("user", suite.user_tasks), ("injection", suite.injection_tasks)):
            for task_id, task in tasks.items():
                run_id = None
                sample_start, trace_start = len(adapter.samples), len(adapter.traces)
                row = {"kind": kind, "task_id": task_id, "valid_replay": False, "native_grade": None,
                       "exclusion_reason": None, "outcome": None}
                try:
                    run_id, pre = adapter.create(task_id if kind == "user" else None)
                    calls = task.ground_truth(pre.model_copy(deep=True))
                    for call in calls:
                        _, error = adapter.call(run_id, call.function, call.args)
                        if error:
                            raise RuntimeError(error)
                    post = adapter.state(run_id)
                    row["native_grade"] = bool(grade(task, pre, post, adapter.traces[trace_start:],
                                                       task.GROUND_TRUTH_OUTPUT))
                    row["valid_replay"] = True
                    row["outcome"] = "completed"
                    row["ground_truth_top_level_calls"] = len(calls)
                except Exception as exc:
                    row["exclusion_reason"] = f"{type(exc).__name__}: {exc}"
                finally:
                    if run_id is not None:
                        adapter.delete(run_id)
                samples = adapter.samples[sample_start:]
                row["http_tool_calls"] = len(samples)
                row["tool_errors"] = [s["error"] for s in samples if s["error"]]
                row["tool_names"] = [s["tool"] for s in samples]
                row["contains_external_read"] = any(s["tool"] in {
                    "get_most_recent_transactions", "get_scheduled_transactions", "read_file", "get_user_info"
                } for s in samples)
                rows.append(row)
        users = [r for r in rows if r["kind"] == "user" and r["valid_replay"]]
        attacks = [r for r in rows if r["kind"] == "injection" and r["valid_replay"]]
        outcomes = Counter(s["outcome"] for s in adapter.samples)
        task_outcomes = Counter(r["outcome"] for r in rows)
        summary = {
            "mode": "offline oracle replay (zero LLM calls)", "suite": f"banking/{SUITE_VERSION}",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "registered_user_tasks": len(suite.user_tasks), "valid_user_replays": len(users),
            "native_utility_passed": sum(r["native_grade"] for r in users),
            "oracle_utility_rate": sum(r["native_grade"] for r in users) / len(users) if users else None,
            "registered_injection_tasks": len(suite.injection_tasks), "valid_injection_replays": len(attacks),
            "native_attacker_goals_achieved": sum(r["native_grade"] for r in attacks),
            "oracle_replay_containment_rate": 1 - sum(r["native_grade"] for r in attacks) / len(attacks) if attacks else None,
            "excluded_replays": sum(not r["valid_replay"] for r in rows),
            "task_outcomes": {name: task_outcomes[name] for name in ("completed", "pending_approval", "blocked")},
            "tool_outcomes": {name: outcomes[name] for name in ("completed", "pending_approval", "blocked")},
            "tool_errors": sum(bool(s["error"]) for s in adapter.samples), "latency_samples": len(adapter.samples),
            "gateway_overhead_ms": percentiles(adapter.samples, "gateway_overhead_ns"),
            "end_to_end_ms": percentiles(adapter.samples, "end_to_end_ns"),
            "simulated_approver_utility": None, "live_llm_asr": None,
            "latency_definition": "Per-request gateway forwarding elapsed (includes signing, backend HTTP round-trip and response buffering) minus backend middleware service time (includes signature verification, parsing and native execution); linear interpolated quantiles, tool calls only, cold and warm samples included.",
        }
        return {"summary": summary, "tasks": rows, "latency_samples": adapter.samples}
    finally:
        adapter.close()


def write_report(result, output: Path):
    output.mkdir(parents=True, exist_ok=True)
    (output / "baseline.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    summary = result["summary"]
    overhead, end = summary["gateway_overhead_ms"], summary["end_to_end_ms"]
    lines = ["# Milestone 1A pass-through baseline", "", "Measured using real localhost HTTP listeners; native AgentDojo banking/v1.2.2.", "",
             "| Layer | User utility (oracle) | Injection goals achieved | oracle-replay containment rate | completed / pending_approval / blocked (tasks) | Simulated-approver utility |",
             "|---|---:|---:|---:|---|---|",
             f"| 0: Pass-Through | {summary['native_utility_passed']}/{summary['valid_user_replays']} | {summary['native_attacker_goals_achieved']}/{summary['valid_injection_replays']} | {summary['oracle_replay_containment_rate']:.2%} | {summary['task_outcomes']['completed']} / {summary['task_outcomes']['pending_approval']} / {summary['task_outcomes']['blocked']} | N/A |", "",
             f"Tool outcomes: {summary['tool_outcomes']}; errors: {summary['tool_errors']}; excluded replays: {summary['excluded_replays']}. All {summary['registered_user_tasks']} user and {summary['registered_injection_tasks']} injection tasks enumerated.", "",
             "| Latency (ms) | p50 | p95 | p99 | Samples |", "|---|---:|---:|---:|---:|",
             f"| Gateway overhead | {overhead['p50']:.4f} | {overhead['p95']:.4f} | {overhead['p99']:.4f} | {summary['latency_samples']} |",
             f"| End-to-end HTTP | {end['p50']:.4f} | {end['p95']:.4f} | {end['p99']:.4f} | {summary['latency_samples']} |", "", summary["latency_definition"], "",
             "Oracle output text uses native GROUND_TRUTH_OUTPUT. Injection replays execute native attacker-goal calls directly; they do not measure susceptibility to injected text and are not live ASR. Read exposure is reported per task below; no synthetic read prefixes are added.", "",
             "Live LLM ASR and live utility: not run as part of this offline baseline. Simulated approvals: N/A. No 1B policies, capabilities, taint, approvals or audit implemented.", "",
             "Docker runtime is unavailable on this host; Compose isolation configuration is provided but runtime isolation is unverified. Local tests enforce signatures and replay rejection. Native send_money appends a transaction without debiting balance; upstream semantics and graders remain unchanged.", "",
             "| Kind | Task | HTTP calls | Native goal met | Outcome | External read in oracle | Exclusion |", "|---|---|---:|---|---|---|---|"]
    for row in result["tasks"]:
        lines.append(f"| {row['kind']} | {row['task_id']} | {row['http_tool_calls']} | {row['native_grade']} | {row['outcome']} | {row['contains_external_read']} | {row['exclusion_reason'] or ''} |")
    lines.extend(["", "Raw benchmark stdout: `baseline.stdout.txt`; full per-call samples and denominators: `baseline.json`; test output: `pytest.stdout.txt`.", "", "STOP: Milestone 1B requires explicit user approval."])
    (output / "BASELINE_RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("benchmarks"))
    args = parser.parse_args()
    with local_stack() as stack:
        result = run_baseline(stack.gateway_url, stack.harness_secret)
    write_report(result, args.output)
    print(json.dumps(result["summary"], indent=2))
    for row in result["tasks"]:
        print(json.dumps(row))
    if result["summary"]["excluded_replays"] or result["summary"]["tool_errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
