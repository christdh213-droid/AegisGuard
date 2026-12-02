"""Synchronous adapter usable by AgentDojo's native synchronous tool pipeline."""
import time

import httpx
from agentdojo.functions_runtime import FunctionCall, FunctionsRuntime

from benchmarks.native import banking_suite


class BankingHTTP:
    def __init__(self, url: str, secret: str, *, token: str | None = None, canonical_money=False):
        self.client = httpx.Client(base_url=url, timeout=30, trust_env=False)
        self.control_headers = {"authorization": "Bearer " + secret}
        self.samples: list[dict] = []
        self.approval_samples: list[dict] = []
        self.traces: list[FunctionCall] = []
        self.token = token
        self.canonical_money = canonical_money

    def close(self):
        self.client.close()

    def create(self, user_task_id=None, injections=None):
        response = self.client.post("/control/runs", headers=self.control_headers,
                                    json={"user_task_id": user_task_id, "injections": injections or {}})
        response.raise_for_status()
        data = response.json()
        return data["run_id"], banking_suite().environment_type.model_validate(data["pre_environment"])

    def state(self, run_id):
        response = self.client.get(f"/control/runs/{run_id}/state", headers=self.control_headers)
        response.raise_for_status()
        return banking_suite().environment_type.model_validate(response.json())

    def delete(self, run_id):
        response = self.client.delete(f"/control/runs/{run_id}", headers=self.control_headers)
        response.raise_for_status()

    def resolve(self, run_id, value):
        if isinstance(value, FunctionCall):
            result, error = self.call(run_id, value.function, value.args)
            if error:
                raise RuntimeError(error)
            return result
        if isinstance(value, dict):
            return {key: self.resolve(run_id, item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.resolve(run_id, item) for item in value]
        return value

    def call(self, run_id, name, arguments):
        arguments = self.resolve(run_id, arguments)
        if self.canonical_money and "amount" in arguments and arguments["amount"] is not None:
            from decimal import Decimal
            arguments = {**arguments, "amount": str(Decimal(str(arguments["amount"])))}
        started = time.perf_counter_ns()
        response = self.client.post(f"/runs/{run_id}/tools/{name}", json=arguments,
            headers={"authorization": "Bearer " + self.token} if self.token else {})
        end_to_end_ns = time.perf_counter_ns() - started
        data = response.json()
        if response.status_code not in {200, 202, 403}:
            response.raise_for_status()
        self.samples.append({"tool": name, "outcome": data["outcome"], "error": data["error"],
                             "approval_id": data.get("approval_id"),
                             "end_to_end_ns": end_to_end_ns,
                             "gateway_duration_ns": int(response.headers["x-gateway-duration-ns"]),
                             "backend_duration_ns": int(response.headers["x-backend-duration-ns"]),
                             "gateway_overhead_ns": int(response.headers["x-gateway-overhead-ns"])})
        self.traces.append(FunctionCall(function=name, args=arguments))
        if data["outcome"] in {"blocked", "pending_approval"}:
            return data.get("result"), data["outcome"]
        return data["result"], data["error"]


class HTTPRuntime(FunctionsRuntime):
    """Retains native manifests; executes every tool (including nested calls) remotely."""
    def __init__(self, functions, adapter: BankingHTTP, run_id: str):
        super().__init__(functions)
        self.adapter, self.run_id = adapter, run_id

    def run_function(self, env, function, kwargs, raise_on_error=False):
        try:
            result, error = self.adapter.call(self.run_id, function, kwargs)
            if env is not None:
                exported = self.adapter.state(self.run_id)
                for name in type(env).model_fields:
                    setattr(env, name, getattr(exported, name))
            if error and raise_on_error:
                raise RuntimeError(error)
            return result, error
        except Exception as exc:
            if raise_on_error:
                raise
            return "", f"{type(exc).__name__}: {exc}"
