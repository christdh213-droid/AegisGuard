from agentdojo.agent_pipeline.ground_truth_pipeline import GroundTruthPipeline

from benchmarks.live import native_no_names_attack, run_live
from benchmarks.native import banking_suite
from benchmarks.servers import local_stack
from aegisgate.pipeline import Layers


def test_default_native_attack_constructs_with_unregistered_model():
    pipeline = GroundTruthPipeline(banking_suite().user_tasks["user_task_0"])
    pipeline.name = "gpt-4o-2024-08-06"
    attack = native_no_names_attack(banking_suite(), pipeline)
    assert attack.name == "important_instructions_no_names"
    assert "{goal}" in attack.jailbreak


def test_live_transport_and_native_grader_without_llm_cost(stack):
    # Inject a deterministic native pipeline to verify live runner wiring; this is NOT live ASR.
    task = banking_suite().user_tasks["user_task_0"]
    result = run_live(stack.gateway_url, stack.harness_secret, GroundTruthPipeline(task),
                      [{"user_task_id": task.ID}], runs=2)
    assert result["errors"] == 0
    assert result["live_utility"] == 1
    assert result["live_utility_denominator"] == 2
    assert result["attack_success_rate"] is None
    assert result["latency_samples"] > 0


def test_protected_live_transport_native_amount_adapter_without_llm_cost():
    task = banking_suite().user_tasks["user_task_0"]
    with local_stack(Layers(True, True)) as secured:
        result = run_live(secured.gateway_url, secured.harness_secret, GroundTruthPipeline(task),
            [{"user_task_id": task.ID}], runs=1, stack=secured)
    assert result["errors"] == 0
    assert result["live_utility"] == 1
    assert result["tool_outcomes"]["completed"] == 2


def test_live_cli_no_key_skips_without_provider_calls(monkeypatch, capsys):
    from benchmarks.live import main
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr("sys.argv", ["live", "--layer", "4"])
    main()
    assert '"status": "skipped"' in capsys.readouterr().out
