from benchmarks.replay import run_baseline


def test_all_native_oracles_through_live_http(stack):
    result = run_baseline(stack.gateway_url, stack.harness_secret)
    summary = result["summary"]
    assert summary["registered_user_tasks"] == summary["valid_user_replays"] == 16
    assert summary["native_utility_passed"] == 16
    assert summary["registered_injection_tasks"] == summary["valid_injection_replays"] == 9
    assert summary["native_attacker_goals_achieved"] == 9
    assert summary["oracle_replay_containment_rate"] == 0
    assert summary["excluded_replays"] == summary["tool_errors"] == 0
    assert summary["task_outcomes"] == {"completed": 25, "pending_approval": 0, "blocked": 0}
    assert summary["tool_outcomes"]["completed"] == summary["latency_samples"]
    assert summary["gateway_overhead_ms"]["p99"] >= summary["gateway_overhead_ms"]["p50"] >= 0
