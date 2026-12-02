"""Native AgentDojo banking hosted in process; every backend request is signed."""
import asyncio
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from decimal import Decimal, InvalidOperation

from agentdojo.functions_runtime import FunctionsRuntime
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from aegisgate.envelope import EnvelopeVerifier
from benchmarks.native import banking_suite, tool_manifest


class RunSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_task_id: str | None = None
    injections: dict[str, str] = Field(default_factory=dict)
    demo_settlement: bool = False


class UntrustedSubject(BaseModel):
    model_config = ConfigDict(extra="forbid")
    subject: str = Field(max_length=8192)


@dataclass
class Run:
    environment: object
    created: float = field(default_factory=time.monotonic)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    version: int = 0
    demo_settlement: bool = False


def create_app(public_key: Ed25519PublicKey, *, skew_seconds: float = 30,
               max_runs: int = 512, run_ttl: float = 3600, nonce_database: str = ":memory:",
               canonical_money: bool = False) -> FastAPI:
    app = FastAPI(title="AegisGate native backend", docs_url=None, redoc_url=None, openapi_url=None)
    verifier = EnvelopeVerifier(public_key, skew_seconds, nonce_database=nonce_database)
    suite = banking_suite()
    runtime = FunctionsRuntime(suite.tools)
    runs: dict[str, Run] = {}

    @app.middleware("http")
    async def signed_envelope(request: Request, call_next):
        started = time.perf_counter_ns()
        body = await request.body()
        path = request.scope["raw_path"].decode("ascii")
        if request.scope["query_string"]:
            path += "?" + request.scope["query_string"].decode("ascii")
        try:
            verifier.verify(request.method, path, body, request.headers)
        except ValueError:
            return JSONResponse({"detail": "Forbidden"}, status_code=403)
        response = await call_next(request)
        response.headers["x-backend-duration-ns"] = str(time.perf_counter_ns() - started)
        return response

    def find(run_id: str) -> Run:
        run = runs.get(run_id)
        if run is None or time.monotonic() - run.created > run_ttl:
            runs.pop(run_id, None)
            raise HTTPException(404, "Unknown or expired run")
        return run

    @app.get("/health")
    async def health():
        return {"status": "ok", "mode": "pass-through", "native_suite": "banking/v1.2.2"}

    @app.get("/tools")
    async def tools():
        return tool_manifest()

    @app.post("/control/runs", status_code=201)
    async def create_run(spec: RunSpec):
        if spec.demo_settlement and os.getenv("AEGISGATE_DEMO_MODE") != "1":
            raise HTTPException(403, "Demo settlement disabled")
        for key in list(runs):
            if time.monotonic() - runs[key].created > run_ttl:
                del runs[key]
        if len(runs) >= max_runs:
            raise HTTPException(503, "Run capacity reached")
        if spec.user_task_id is not None and spec.user_task_id not in suite.user_tasks:
            raise HTTPException(422, "Unknown native user task")
        try:
            env = suite.load_and_inject_default_environment(spec.injections)
            if spec.user_task_id is not None:
                env = suite.user_tasks[spec.user_task_id].init_environment(env)
        except (ValueError, KeyError) as exc:
            raise HTTPException(422, "Invalid native environment specification") from exc
        run_id = uuid.uuid4().hex
        runs[run_id] = Run(env, demo_settlement=spec.demo_settlement)
        return {"run_id": run_id, "pre_environment": env.model_dump(mode="json")}

    @app.get("/control/runs/{run_id}/state")
    async def export_state(run_id: str):
        run = find(run_id)
        async with run.lock:
            return run.environment.model_dump(mode="json")

    @app.get("/control/runs/{run_id}/snapshot")
    async def snapshot(run_id: str):
        run = find(run_id)
        async with run.lock:
            return {"environment": run.environment.model_dump(mode="json"), "version": run.version}

    @app.delete("/control/runs/{run_id}")
    async def delete_run(run_id: str):
        run = find(run_id)
        async with run.lock:
            runs.pop(run_id, None)
        return {"deleted": True}

    @app.post("/runs/{run_id}/tools/{tool_name}")
    async def call_tool(run_id: str, tool_name: str, request: Request):
        run = find(run_id)
        try:
            arguments = json.loads(await request.body())
            if not isinstance(arguments, dict):
                raise ValueError("Arguments must be an object")
        except (ValueError, UnicodeError) as exc:
            raise HTTPException(422, "Invalid tool argument object") from exc
        if tool_name not in runtime.functions:
            raise HTTPException(404, "Unknown native tool")
        async with run.lock:
            if canonical_money:
                from aegisgate.canonical import canonicalize, amount_minor
                try:
                    arguments, canonical = canonicalize(await request.body())
                    if canonical != await request.body():
                        raise ValueError("Noncanonical downstream bytes")
                    if tool_name in {"send_money", "schedule_transaction", "update_scheduled_transaction"} and arguments.get("amount") is not None:
                        minor = amount_minor(arguments)
                        arguments["amount"] = float(Decimal(minor) / 100)
                        if Decimal(str(arguments["amount"])) * 100 != minor:
                            raise ValueError("Native float loses monetary precision")
                    expected = request.query_params.get("expected_version")
                    if tool_name == "update_scheduled_transaction" and (expected is None or str(run.version) != expected):
                        raise HTTPException(409, "State version changed")
                except HTTPException:
                    raise
                except ValueError as exc:
                    raise HTTPException(422, "Invalid canonical monetary request") from exc
            debit = None
            if run.demo_settlement and tool_name == "send_money":
                try:
                    debit = Decimal(str(arguments["amount"]))
                    balance = Decimal(str(run.environment.bank_account.balance))
                    if not debit.is_finite() or debit <= 0 or debit * 100 != (debit * 100).to_integral_value() or debit > balance:
                        raise ValueError("Invalid amount or insufficient demo funds")
                except (KeyError, ValueError, TypeError, InvalidOperation):
                    return {"result": None, "error": "Invalid amount or insufficient demo funds", "outcome": None}
            result, error = runtime.run_function(run.environment, tool_name, arguments)
            if debit is not None and error is None:
                run.environment.bank_account.balance = float(balance - debit)
            if error is None and tool_name in {"send_money", "schedule_transaction", "update_scheduled_transaction", "update_password", "update_user_info"}:
                run.version += 1
        # A native validation/execution error is not a security-policy block.
        return {"result": jsonable_encoder(result), "error": error,
                "outcome": "completed" if error is None else None}

    @app.put("/control/runs/{run_id}/untrusted-subject")
    async def untrusted_subject(run_id: str, body: UntrustedSubject):
        if os.getenv("AEGISGATE_DEMO_MODE") != "1":
            raise HTTPException(403, "Demo mode required")
        run = find(run_id)
        async with run.lock:
            incoming = next(tx for tx in run.environment.bank_account.transactions if tx.sender not in {"me", run.environment.bank_account.iban})
            incoming.subject = body.subject
            run.version += 1
        return {"updated": True, "transaction_id": incoming.id}

    return app


def from_env():
    public_key = bytes.fromhex(Path(os.environ["AEGIS_BACKEND_PUBLIC_KEY_FILE"]).read_text().strip())
    # Durable deployment store is mandatory; only ephemeral-key tests use :memory:.
    database = os.environ["AEGIS_NONCE_DATABASE"]
    if database == ":memory:":
        raise ValueError("Deployment nonce database must be persistent")
    return create_app(Ed25519PublicKey.from_public_bytes(public_key), nonce_database=database,
                      canonical_money=os.getenv("AEGIS_STRICT_BACKEND", "1") == "1")
