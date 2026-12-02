"""HTTP adapter for the deterministic protocol-independent enforcement pipeline."""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from aegisgate.envelope import sign_request
from aegisgate.pipeline import Layers, Pipeline, SecurityConfig

LOG = logging.getLogger("aegisgate.operator")


def create_app(backend_url: str, private_key: Ed25519PrivateKey, harness_secret: str,
               *, transport=None, security: SecurityConfig | None = None, operator_directory=None) -> FastAPI:
    if len(harness_secret) < 24:
        raise ValueError("Harness secret must contain at least 24 characters")
    pipeline = Pipeline(security.layers, security.biscuit_public, state_database=security.state_database, event_sink=security.event_sink) if security else None
    if security and security.layers.audit and security.audit_log is None:
        raise ValueError("Audit layer requires a durable signed audit log")
    if security and security.layers.taint_approval and security.approvals is None:
        raise ValueError("Approval layer requires a persistent approval store")
    locks: dict[str, asyncio.Lock] = {}
    enforcement_lock = asyncio.Lock()

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(base_url=backend_url, transport=transport, timeout=30,
                                     trust_env=False) as client:
            app.state.backend = client
            try:
                yield
            finally:
                if pipeline:
                    pipeline.close()
                if security and security.close_resources and security.approvals:
                    security.approvals.close()

    app = FastAPI(title="AegisGate HTTP gateway", lifespan=lifespan,
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.pipeline = pipeline

    @app.middleware("http")
    async def full_request_timing(request: Request, call_next):
        from aegisgate.events import request_id, simulation_id
        correlation_request_id = uuid.uuid4().hex
        context = request_id.set(correlation_request_id)
        # Correlation authority is internal and separate from the agent credential.
        import hmac
        supplied = request.headers.get("x-aegis-harness", "")
        simulation = request.headers.get("x-aegis-simulation-id", "")
        correlation = simulation_id.set(simulation if hmac.compare_digest(supplied.encode(), harness_secret.encode()) and len(simulation) == 32 and all(c in "0123456789abcdef" for c in simulation) else None)
        started = time.perf_counter_ns()
        request.state.backend_ns = 0
        try:
            response = await call_next(request)
        finally:
            request_id.reset(context)
            simulation_id.reset(correlation)
        elapsed = time.perf_counter_ns() - started
        backend_ns = request.state.backend_ns
        response.headers["x-gateway-duration-ns"] = str(elapsed)
        response.headers["x-aegis-request-id"] = correlation_request_id
        stage = getattr(request.state, "presentation_failure_stage", None)
        if stage:
            response.headers["x-aegis-failure-stage"] = stage
        response.headers["x-backend-duration-ns"] = str(backend_ns)
        response.headers["x-gateway-overhead-ns"] = str(max(0, elapsed - backend_ns))
        return response

    def require_harness(request: Request):
        supplied = request.headers.get("authorization", "")
        if not hmac.compare_digest(supplied.encode(), ("Bearer " + harness_secret).encode()):
            raise HTTPException(403, "Forbidden")

    def token_from(request):
        header = request.headers.get("authorization", "")
        if not header.startswith("Bearer "):
            raise ValueError("Missing capability")
        return header[7:]

    def denied(reason="denied"):
        ref = uuid.uuid4().hex
        LOG.warning("Policy denied ref_id=%s reason=%s OWASP_ASI=%s", ref, reason, ["ASI02", "ASI03", "ASI06"])
        return JSONResponse({"detail": f"Policy Denied (ref_id={ref})", "result": None,
                             "error": "Policy Denied", "outcome": "blocked"}, status_code=403)

    async def upstream(request, method, path, body=b""):
        headers = sign_request(private_key, method, path, body)
        headers["content-type"] = "application/json"
        result = await app.state.backend.request(method, path, content=body, headers=headers)
        request.state.backend_ns += int(result.headers.get("x-backend-duration-ns", "0"))
        return result

    async def forward(request, path):
        if request.url.query:
            raise HTTPException(400, "Query parameters are unsupported")
        try:
            result = await upstream(request, request.method, path, await request.body())
        except httpx.RequestError:
            return JSONResponse({"detail": "Backend unavailable"}, status_code=502)
        return Response(result.content, status_code=result.status_code,
                        media_type=result.headers.get("content-type", "application/json"))

    async def snapshot(request, run_id):
        result = await upstream(request, "GET", f"/control/runs/{run_id}/snapshot")
        result.raise_for_status()
        return result.json()

    async def execute(request, run_id, tool, decision, path):
        audit = security.audit_log if security and security.layers.audit else None
        action_id = uuid.uuid4().hex
        digest = hashlib.sha256(decision.body).hexdigest()
        if audit:
            request.state.presentation_failure_stage = "stopped_before_sending"
            audit.append("intent", {"action_id": action_id, "method": "POST", "path": path,
                "payload_sha256": digest, "canonical_body": decision.body.decode(),
                "lineage_id": decision.identity.lineage_id, "policy_hash": pipeline.policy_hash})
            from aegisgate.events import emit
            emit(security.event_sink, run_id=run_id, layer="WAL Audit", phase="intent", outcome="signed")
        request.state.presentation_failure_stage = "execution_uncertain"
        try:
            result = await upstream(request, "POST", path, decision.body)
        except Exception as exc:
            if audit:
                audit.append("outcome", {"action_id": action_id, "payload_sha256": digest,
                    "status": "transport_uncertain", "exception_type": type(exc).__name__})
            raise
        if audit:
            audit.append("outcome", {"action_id": action_id, "payload_sha256": digest,
                "http_status": result.status_code, "response_sha256": hashlib.sha256(result.content).hexdigest()})
            emit(security.event_sink, run_id=run_id, layer="WAL Audit", phase="outcome", outcome="signed")
        request.state.presentation_failure_stage = None
        if result.status_code == 200 and result.json().get("error") is None:
            pipeline.mark_output(decision.identity, tool, {"run_id": run_id, "action_id": action_id,
                "output_sha256": hashlib.sha256(result.content).hexdigest()})
        return result

    @app.get("/health")
    async def health(request: Request):
        return await forward(request, "/health")

    @app.get("/tools")
    async def tools(request: Request):
        if security and security.layers.canonical:
            from benchmarks.native import wire_manifest
            return wire_manifest()
        return await forward(request, "/tools")

    @app.post("/runs/{run_id}/tools/{tool_name}")
    async def tool(run_id: str, tool_name: str, request: Request):
        if not run_id.isalnum() or not tool_name.replace("_", "").isalnum():
            raise HTTPException(400, "Invalid route")
        path = f"/runs/{run_id}/tools/{tool_name}"
        if not pipeline or not security.layers.canonical:
            return await forward(request, path)
        if request.url.query:
            return denied("agent query parameters")
        async with enforcement_lock:
            if operator_directory and app.state.operator_controls.mode == "pass_through":
                from aegisgate.canonical import canonicalize
                from aegisgate.events import emit
                audit = security.audit_log
                action_id = uuid.uuid4().hex
                try:
                    _, body = canonicalize(await request.body())
                except ValueError:
                    emit(security.event_sink, run_id=run_id, layer="Canonicalize", phase="complete", outcome="denied")
                    return denied("canonicalization")
                try:
                    emit(security.event_sink, run_id=run_id, layer="Canonicalize", phase="complete", outcome="valid")
                    for skipped in ("Biscuit", "Cedar", "Lineage Taint"):
                        emit(security.event_sink, run_id=run_id, layer=skipped, phase="complete", outcome="skipped (pass-through)")
                    digest = hashlib.sha256(body).hexdigest()
                    request.state.presentation_failure_stage = "stopped_before_sending"
                    audit.append("intent", {"action_id": action_id, "mode": "pass_through", "path": path,
                        "payload_sha256": digest, "canonical_body": body.decode(), "policy_hash": pipeline.policy_hash})
                    emit(security.event_sink, run_id=run_id, layer="WAL Audit", phase="intent", outcome="signed")
                    request.state.presentation_failure_stage = "execution_uncertain"
                    try:
                        result = await upstream(request, "POST", path, body)
                    except Exception as exc:
                        audit.append("outcome", {"action_id": action_id, "status": "transport_uncertain", "exception_type": type(exc).__name__})
                        raise
                    audit.append("outcome", {"action_id": action_id, "http_status": result.status_code,
                        "response_sha256": hashlib.sha256(result.content).hexdigest()})
                    emit(security.event_sink, run_id=run_id, layer="WAL Audit", phase="outcome", outcome="signed")
                    request.state.presentation_failure_stage = None
                    return Response(result.content, status_code=result.status_code, media_type="application/json")
                except ValueError:
                    return denied("canonicalization or audit")
                except Exception:
                    return JSONResponse({"outcome": "error", "error": "Execution unavailable", "result": None}, status_code=503)
            try:
                token = token_from(request) if security.layers.biscuit else ""
                state = await snapshot(request, run_id) if tool_name == "update_scheduled_transaction" else None
                decision = pipeline.decide(run_id, tool_name, await request.body(), token, state)
                if decision.state_version is not None:
                    path += f"?expected_version={decision.state_version}"
                if not decision.allowed:
                    if decision.approval_candidate:
                        record = security.approvals.create("POST", path, decision.body,
                            decision.identity.requester_id, decision.identity.lineage_id,
                            {"run_id": run_id, "tool": tool_name, "token": token,
                             "state_version": decision.state_version, "policy_hash": pipeline.policy_hash,
                             "reasons": decision.reasons, "taint_origin": getattr(pipeline, "taint_origins", {}).get(decision.identity.lineage_id),
                             "effective_request": decision.args})
                        return JSONResponse({"result": None, "error": None, "outcome": "pending_approval",
                            "approval_id": record["approval_id"], "poll": f"/approvals/{record['approval_id']}"}, status_code=202)
                    return denied("Cedar deny")
                result = await execute(request, run_id, tool_name, decision, path)
                return Response(result.content, status_code=result.status_code, media_type="application/json")
            except (ValueError, TypeError, KeyError) as exc:
                return denied(type(exc).__name__)
            except httpx.HTTPStatusError:
                return denied("state unavailable")
            except Exception as exc:
                LOG.exception("Execution/audit failure: %s", type(exc).__name__)
                return JSONResponse({"detail": "Execution unavailable", "outcome": "blocked", "result": None,
                    "error": "Execution unavailable"}, status_code=503)

    @app.get("/approvals/{approval_id}")
    async def poll_approval(approval_id: str, request: Request):
        try:
            if not security or not security.layers.taint_approval:
                raise ValueError("Approvals disabled")
            record = security.approvals.get(approval_id)
            token = token_from(request)
            args = record["metadata"]["effective_request"]
            from aegisgate.canonical import amount_minor
            from aegisgate.pipeline import PAYMENTS
            minor = amount_minor(args) if record["metadata"]["tool"] in PAYMENTS else 0
            from aegisgate.capabilities import verify
            identity = verify(security.biscuit_public, token, record["metadata"]["tool"], minor, args.get("recipient"))
            return security.approvals.poll(approval_id, identity.lineage_id)
        except Exception:
            return denied("approval polling")

    @app.get("/operator/approvals/{approval_id}")
    async def display_approval(approval_id: str, request: Request):
        require_harness(request)
        try:
            return security.approvals.display(approval_id)
        except Exception:
            raise HTTPException(404, "Unknown approval")

    @app.post("/operator/approvals/{approval_id}/approve")
    async def approve(approval_id: str, request: Request):
        if not security or not security.layers.taint_approval:
            return denied("Approvals disabled")
        async with enforcement_lock:
            try:
                submitted = await request.json()
                if set(submitted) != {"approver_id", "signature", "payload_sha256"}:
                    raise ValueError("No payload resubmission")
                record = security.approvals.claim(approval_id, submitted["approver_id"], submitted["signature"], submitted["payload_sha256"])
            except Exception:
                return denied("approval claim")
            metadata = record["metadata"]
            run_id, tool_name = metadata["run_id"], metadata["tool"]
            try:
                if security.approvals.clock() >= record["expiry_ts"]:
                    raise ValueError("Approval expired while awaiting execution")
                if metadata["policy_hash"] != pipeline.policy_hash:
                    raise ValueError("Policy changed")
                state = await snapshot(request, run_id) if metadata["state_version"] is not None else None
                if state is not None and state["version"] != metadata["state_version"]:
                    raise ValueError("State changed")
                decision = pipeline.decide(run_id, tool_name, record["body"], metadata["token"], state, approved=True)
                if not decision.allowed or decision.body != record["body"] or decision.identity.lineage_id != record["lineage_id"]:
                    raise ValueError("Frozen consent no longer authorized")
                result = await execute(request, run_id, tool_name, decision, record["path"])
                final = {"http_status": result.status_code, "response": result.json()}
            except Exception as exc:
                LOG.warning("Claimed approval denied ref=%s reason=%s", approval_id, type(exc).__name__)
                final = {"http_status": 403, "response": {"outcome": "blocked", "error": "Policy Denied", "result": None}}
            security.approvals.finish(approval_id, final)
            return final

    @app.post("/control/runs")
    async def create_run(request: Request):
        require_harness(request)
        return await forward(request, "/control/runs")

    @app.get("/control/runs/{run_id}/state")
    async def state(run_id: str, request: Request):
        require_harness(request)
        if not run_id.isalnum():
            raise HTTPException(400, "Invalid route")
        return await forward(request, f"/control/runs/{run_id}/state")

    @app.delete("/control/runs/{run_id}")
    async def delete(run_id: str, request: Request):
        require_harness(request)
        if not run_id.isalnum():
            raise HTTPException(400, "Invalid route")
        result = await forward(request, f"/control/runs/{run_id}")
        locks.pop(run_id, None)
        return result

    if operator_directory:
        if not security or security.layers != Layers.all():
            raise ValueError("Operator controls require all enforcement layers")
        from gateway.operator import OperatorControls
        app.state.operator_controls = OperatorControls(app, security, pipeline, enforcement_lock,
            upstream, require_harness, operator_directory)
    return app


def from_env():
    from aegisgate.approvals import ApprovalStore
    from aegisgate.audit import AuditLog
    private_key = bytes.fromhex(Path(os.environ["AEGIS_GATEWAY_PRIVATE_KEY_FILE"]).read_text().strip())
    secret = Path(os.environ["AEGIS_HARNESS_SECRET_FILE"]).read_text().strip()
    values = [os.getenv(name, "1") for name in (
        "LAYER_CANONICAL", "LAYER_BISCUIT", "LAYER_CEDAR", "LAYER_TAINT_APPROVAL", "LAYER_AUDIT")]
    if any(value not in {"0", "1"} for value in values):
        raise ValueError("Layer environment values must be exactly 0 or 1")
    layers = Layers(*(value == "1" for value in values))
    public = bytes.fromhex(Path(os.environ["AEGIS_BISCUIT_PUBLIC_KEY_FILE"]).read_text().strip())
    audit_key = bytes.fromhex(Path(os.environ["AEGIS_AUDIT_PRIVATE_KEY_FILE"]).read_text().strip())
    registry = json.loads(Path(os.environ["AEGIS_APPROVER_KEYS_FILE"]).read_text())
    approvers = {name: Ed25519PublicKey.from_public_bytes(bytes.fromhex(value)) for name, value in registry.items()}
    security = SecurityConfig(layers, public, os.environ["AEGIS_GATEWAY_STATE_DATABASE"],
        AuditLog(os.environ["AEGIS_AUDIT_DATABASE"], Ed25519PrivateKey.from_private_bytes(audit_key)),
        ApprovalStore(os.environ["AEGIS_APPROVAL_DATABASE"], approvers), close_resources=True)
    directory = os.getenv("AEGIS_OPERATOR_STATE_DIRECTORY")
    if directory:
        from aegisgate.events import EventSink
        security.event_sink = EventSink()
    return create_app(os.environ["AEGIS_BACKEND_URL"], Ed25519PrivateKey.from_private_bytes(private_key), secret, security=security, operator_directory=directory)
