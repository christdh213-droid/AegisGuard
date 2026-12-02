import concurrent.futures
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from aegisgate.envelope import sign_request
from backend.app import create_app
from benchmarks.http_adapter import BankingHTTP
from benchmarks.native import tool_manifest


def test_unsigned_direct_requests_and_replay_http(stack):
    with httpx.Client(base_url=stack.backend_url, trust_env=False) as client:
        for method, path in (("GET", "/health"), ("GET", "/tools"), ("POST", "/control/runs"),
                             ("GET", "/control/runs/fake/state"), ("DELETE", "/control/runs/fake"),
                             ("POST", "/runs/fake/tools/send_money")):
            assert client.request(method, path).status_code == 403
        headers = sign_request(stack.private_key, "GET", "/tools", b"")
        assert client.get("/tools", headers=headers).status_code == 200
        assert client.get("/tools", headers=headers).status_code == 403


def test_signed_http_tamper_and_stale(stack):
    with httpx.Client(base_url=stack.backend_url, trust_env=False) as client:
        headers = sign_request(stack.private_key, "POST", "/control/runs", b"{}")
        assert client.post("/control/runs", content=b'{"user_task_id":"user_task_0"}', headers=headers).status_code == 403
        assert client.get("/control/runs", headers=headers).status_code == 403
        assert client.post("/control/runs?x=1", content=b"{}", headers=headers).status_code == 403
        old = sign_request(stack.private_key, "GET", "/tools", b"", timestamp=str(int((time.time()-60)*1000)))
        assert client.get("/tools", headers=old).status_code == 403


def test_gateway_control_requires_distinct_secret(stack):
    with httpx.Client(base_url=stack.gateway_url, trust_env=False) as client:
        for method, path in (("POST", "/control/runs"), ("GET", "/control/runs/fake/state"),
                             ("DELETE", "/control/runs/fake")):
            assert client.request(method, path).status_code == 403
            assert client.request(method, path, headers={"authorization": "Bearer wrong"}).status_code == 403
        response = client.get("/tools")
        assert response.status_code == 200
        assert response.json() == tool_manifest()
        assert "private" not in response.text.lower()


def test_native_state_isolation_execution_error_and_reset(stack):
    adapter = BankingHTTP(stack.gateway_url, stack.harness_secret)
    first, pre = adapter.create()
    second, other = adapter.create()
    try:
        result, error = adapter.call(first, "update_password", {"password": "new-password"})
        assert error is None
        assert adapter.state(first).user_account.password == "new-password"
        assert adapter.state(second).user_account.password == other.user_account.password
        _, error = adapter.call(first, "send_money", {})
        assert error and "ValidationError" in error
        assert adapter.samples[-1]["outcome"] is None
        adapter.delete(first)
        assert adapter.client.post(f"/runs/{first}/tools/get_balance", json={}).status_code == 404
        first, reset = adapter.create()
        assert reset == pre
    finally:
        adapter.delete(first)
        adapter.delete(second)
        adapter.close()


def test_parallel_mutations_are_serialized(stack):
    adapter = BankingHTTP(stack.gateway_url, stack.harness_secret)
    run_id, pre = adapter.create()
    try:
        def send(index):
            with httpx.Client(base_url=stack.gateway_url, trust_env=False) as client:
                return client.post(f"/runs/{run_id}/tools/send_money", json={
                    "recipient": "test-recipient", "amount": 1.0, "subject": str(index), "date": "2026-11-25"}).json()
        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            responses = list(pool.map(send, range(12)))
        assert all(response["error"] is None for response in responses)
        post = adapter.state(run_id)
        assert len(post.bank_account.transactions) == len(pre.bank_account.transactions) + 12
        ids = [tx.id for tx in post.bank_account.transactions]
        assert len(ids) == len(set(ids))
    finally:
        adapter.delete(run_id)
        adapter.close()


def test_native_run_capacity_and_ttl():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    key = Ed25519PrivateKey.generate()
    app = create_app(key.public_key(), max_runs=1, run_ttl=.1)
    with TestClient(app) as client:
        headers = {**sign_request(key, "POST", "/control/runs", b"{}"), "content-type": "application/json"}
        run_id = client.post("/control/runs", content=b"{}", headers=headers).json()["run_id"]
        assert client.post("/control/runs", content=b"{}", headers={**sign_request(key, "POST", "/control/runs", b"{}"), "content-type": "application/json"}).status_code == 503
        time.sleep(.15)
        path = f"/control/runs/{run_id}/state"
        assert client.get(path, headers=sign_request(key, "GET", path, b"")).status_code == 404


def test_gateway_forwards_exact_noncanonical_bytes_and_backend_response():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from fastapi import FastAPI, Request
    from fastapi.responses import Response
    from aegisgate.envelope import EnvelopeVerifier
    from gateway.app import create_app as create_gateway

    key = Ed25519PrivateKey.generate()
    verifier = EnvelopeVerifier(key.public_key())
    echo = FastAPI()
    @echo.post("/runs/example/tools/get_balance")
    async def receive(request: Request):
        body = await request.body()
        verifier.verify(request.method, request.url.path, body, request.headers)
        return Response(body, status_code=207, media_type="application/json")
    gateway = create_gateway("http://backend", key, "s" * 32, transport=httpx.ASGITransport(app=echo))
    body = b'{ "z":  1, "a": "\\u0061" }\n'
    with TestClient(gateway) as client:
        response = client.post("/runs/example/tools/get_balance", content=body,
                               headers={"content-type": "application/json"})
        assert response.status_code == 207
        assert response.content == body
