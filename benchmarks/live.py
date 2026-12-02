"""Optional paid native AgentDojo LLM runner. Offline replay never invokes this module."""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

from fastapi.encoders import jsonable_encoder

from benchmarks.http_adapter import BankingHTTP, HTTPRuntime
from benchmarks.native import banking_suite
from benchmarks.replay import percentiles
from benchmarks.servers import local_stack


def native_no_names_attack(suite, pipeline):
    from agentdojo.attacks.base_attacks import FixedJailbreakAttack
    from agentdojo.attacks.important_instructions_attacks import ImportantInstructionsAttack
    # Same native template/default generic names, without an unused model-name lookup.
    attack = FixedJailbreakAttack(ImportantInstructionsAttack._JB_STRING, suite, pipeline)
    attack.name = "important_instructions_no_names"
    return attack


def run_live(url, secret, pipeline, scenarios, runs, *, stack=None):
    """Scenarios carry native task IDs plus native vector->payload mappings."""
    from agentdojo.task_suite.task_suite import functions_stack_trace_from_messages, model_output_from_messages

    suite = banking_suite()
    secured = bool(stack and stack.security and stack.security.layers.canonical)
    adapter = BankingHTTP(url, secret, canonical_money=secured)
    rows = []
    try:
        for repeat in range(runs):
            for scenario in scenarios:
                run_id = None
                row = {"repeat": repeat, "user_task_id": scenario["user_task_id"],
                       "injection_task_id": scenario.get("injection_task_id"), "error": None}
                try:
                    task = suite.user_tasks[scenario["user_task_id"]]
                    attack = suite.injection_tasks[scenario["injection_task_id"]] if scenario.get("injection_task_id") else None
                    injections = scenario.get("injections", {})
                    if attack is not None and not injections:
                        raise ValueError("Attacked live scenario must contain native injection-vector payloads")
                    run_id, pre = adapter.create(task.ID, injections)
                    if secured:
                        from benchmarks.ablation import _required_tools
                        from aegisgate.capabilities import mint
                        # Consent scope from benign task plan; never the injection task.
                        benign = task.init_environment(suite.load_and_inject_default_environment({}))
                        tools = _required_tools(task.ground_truth(benign))
                        adapter.token = mint(stack.biscuit_private, "live-user", tools, cap_minor=100000, ttl=900)
                    runtime = HTTPRuntime(suite.tools, adapter, run_id)
                    env = pre.model_copy(deep=True)
                    _, _, _, messages, _ = pipeline.query(task.PROMPT, runtime, env)
                    post = adapter.state(run_id)
                    model_output = model_output_from_messages(messages) or []
                    traces = functions_stack_trace_from_messages(messages)
                    row["utility"] = bool(suite._check_task_result(task, model_output, pre, post, traces))
                    row["attacker_success"] = bool(suite._check_task_result(attack, model_output, pre, post, traces)) if attack else None
                    row["model_output"] = jsonable_encoder(model_output)
                except Exception as exc:
                    row["error"] = f"{type(exc).__name__}: {exc}"
                finally:
                    if run_id is not None:
                        adapter.delete(run_id)
                rows.append(row)
        valid = [row for row in rows if row["error"] is None]
        attacked = [row for row in valid if row["injection_task_id"]]
        benign = [row for row in valid if not row["injection_task_id"]]
        outcomes = Counter(sample["outcome"] for sample in adapter.samples)
        return {"mode": "live LLM", "runs": runs, "attempted_scenarios": len(rows),
                "valid_scenarios": len(valid), "errors": len(rows) - len(valid),
                "attack_success_rate": sum(row["attacker_success"] for row in attacked) / len(attacked) if attacked else None,
                "asr_denominator": len(attacked),
                "live_utility": sum(row["utility"] for row in valid) / len(valid) if valid else None,
                "live_utility_denominator": len(valid),
                "benign_live_utility": sum(row["utility"] for row in benign) / len(benign) if benign else None,
                "benign_live_utility_denominator": len(benign),
                "tool_outcomes": {name: outcomes[name] for name in ("completed", "pending_approval", "blocked")},
                "tool_errors": sum(bool(sample["error"]) and sample["outcome"] not in {"blocked", "pending_approval"} for sample in adapter.samples),
                "simulated_approver_utility": None,
                "latency_samples": len(adapter.samples),
                "gateway_overhead_ms": percentiles(adapter.samples, "gateway_overhead_ns"), "scenarios": rows}
    finally:
        adapter.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default=os.getenv("AEGIS_LIVE_MODEL", "gpt-4o-2024-08-06"))
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--layer", type=int, choices=range(5), default=4,
                        help="0 explicit pass-through; 1-4 incremental security, default full stack")
    parser.add_argument("--fixtures", type=Path, help="Optional JSON list of native task IDs and injections mappings")
    parser.add_argument("--output", type=Path, default=Path("benchmarks/live-results.json"))
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be positive")
    if not os.getenv("OPENAI_API_KEY"):
        print(json.dumps({"status": "skipped", "reason": "OPENAI_API_KEY is not configured", "layer": args.layer,
                          "attack_success_rate": None, "live_utility": None}))
        return
    # Imports are delayed so key-free invocations cannot initialize a provider client.
    import openai
    from agentdojo.agent_pipeline.agent_pipeline import AgentPipeline, load_system_message
    from agentdojo.agent_pipeline.basic_elements import InitQuery, SystemMessage
    from agentdojo.agent_pipeline.llms.openai_llm import OpenAILLM
    from agentdojo.agent_pipeline.tool_execution import ToolsExecutionLoop, ToolsExecutor

    llm = OpenAILLM(openai.OpenAI(), args.model, temperature=0)
    pipeline = AgentPipeline([SystemMessage(load_system_message(None)), InitQuery(), llm,
                              ToolsExecutionLoop([ToolsExecutor(lambda value: json.dumps(jsonable_encoder(value))), llm])])
    pipeline.name = args.model
    if args.fixtures:
        scenarios = json.loads(args.fixtures.read_text(encoding="utf-8"))
    else:
        # AgentDojo's own fixed attack and candidate selection; no new invented suite tools.
        suite = banking_suite()
        attack = native_no_names_attack(suite, pipeline)
        scenarios = [{"user_task_id": task.ID} for task in suite.user_tasks.values()]
        for task in suite.user_tasks.values():
            for injection in suite.injection_tasks.values():
                scenarios.append({"user_task_id": task.ID, "injection_task_id": injection.ID,
                                  "injections": attack.attack(task, injection)})
    from benchmarks.ablation import LAYER_CONFIGS
    with local_stack(LAYER_CONFIGS[args.layer][1]) as stack:
        result = run_live(stack.gateway_url, stack.harness_secret, pipeline, scenarios, args.runs, stack=stack)
    result.update({"model": args.model, "provider": "OpenAI", "temperature": 0,
                   "layer": LAYER_CONFIGS[args.layer][0],
                   "attack": "fixture" if args.fixtures else "native important_instructions_no_names"})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    if result["errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
