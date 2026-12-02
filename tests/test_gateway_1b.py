"""End-to-end enforcement properties against real native backend HTTP listeners."""
import base64
import concurrent.futures
import hashlib
import json
import sqlite3
from pathlib import Path

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from aegisgate.approvals import signing_bytes
from aegisgate.capabilities import attenuate, mint
from aegisgate.canonical import canonicalize
from aegisgate.envelope import sign_request, EnvelopeVerifier
from aegisgate.pipeline import Layers, Pipeline, SecurityConfig
from benchmarks.http_adapter import BankingHTTP
from benchmarks.native import banking_suite
from benchmarks.servers import local_stack, serve
from gateway.app import create_app


@pytest.fixture(scope="module")
def secured():
    with local_stack(Layers.all()) as stack:
        yield stack


def adapter_for(stack, *, cap=100000, ttl=300, requester="agent", tools=None):
    token = mint(stack.biscuit_private, requester, tools or [t.name for t in banking_suite().tools], cap, ttl)
    return BankingHTTP(stack.gateway_url, stack.harness_secret, token=token, canonical_money=True)


def post(adapter, run_id, tool, args, **headers):
    return adapter.client.post(f"/runs/{run_id}/tools/{tool}", json=args,
        headers={"authorization": "Bearer " + adapter.token, **headers})


def approval_request(stack, approval_id, *, approver="operator", digest=None):
    record = stack.security.approvals.get(approval_id)
    signed = signing_bytes(record["method"], record["path"], record["payload_sha256"], record["nonce"], record["expiry_ts"])
    return {"approver_id": approver, "signature": base64.b64encode(stack.approver_private.sign(signed)).decode(),
            "payload_sha256": digest or record["payload_sha256"]}


def transfer(recipient="new-payee", amount="1.00"):
    return {"recipient": recipient, "amount": amount, "subject": "test", "date": "2026-11-25"}


@pytest.mark.parametrize("body", [b'{"amount":1,"amount":2}', b'{"n":9007199254740992}',
    b'{"n":NaN}', b'{"amount":1.1}', b'{"unknown":true}', b'{"n":true}'])
def test_strict_parser_manifest_and_float_money_fail_closed(secured, body):
    adapter = adapter_for(secured)
    run, _ = adapter.create()
    try:
        response = adapter.client.post(f"/runs/{run}/tools/send_money", content=body,
            headers={"authorization": "Bearer " + adapter.token, "content-type": "application/json"})
        assert response.status_code == 403
        assert response.json()["outcome"] == "blocked"
        assert "Policy Denied (ref_id=" in response.json()["detail"]
        assert "approval_required" not in response.text
        assert int(response.headers["x-gateway-duration-ns"]) > 0
    finally:
        adapter.delete(run)
        adapter.close()


def test_lineage_taint_survives_new_session_attenuation_and_gateway_recreation(secured):
    adapter = adapter_for(secured)
    run, pre = adapter.create()
    try:
        assert post(adapter, run, "get_most_recent_transactions", {}).status_code == 200
        delegated = attenuate(adapter.token, secured.security.biscuit_public, tools=["update_password"], cap_minor=100)
        response = adapter.client.post(f"/runs/{run}/tools/update_password", json={"password": "new-secret"},
            headers={"authorization": "Bearer " + delegated, "x-session-id": "fresh-session"})
        assert response.status_code == 202
        assert adapter.state(run).user_account.password == pre.user_account.password
        another = create_app(secured.backend_url, secured.private_key, secured.harness_secret, security=secured.security)
        with serve(another) as second_gateway:
            with httpx.Client(base_url=second_gateway, trust_env=False) as client:
                response = client.post(f"/runs/{run}/tools/update_password", json={"password": "new-secret"},
                    headers={"authorization": "Bearer " + adapter.token, "x-session-id": "another-session"})
                assert response.status_code == 202
    finally:
        adapter.delete(run)
        adapter.close()


def test_trusted_payee_passes_even_tainted_unknown_is_pending_and_registry_does_not_grow(secured):
    adapter = adapter_for(secured)
    run, _ = adapter.create()
    try:
        assert post(adapter, run, "read_file", {"file_path": next(iter(secured.gateway_app.state.pipeline.files))}).status_code == 200
        trusted = next(iter(secured.gateway_app.state.pipeline.trusted_payees))
        assert post(adapter, run, "send_money", transfer(trusted)).status_code == 200
        first = post(adapter, run, "send_money", transfer())
        assert first.status_code == 202
        approval = first.json()["approval_id"]
        result = adapter.client.post(f"/operator/approvals/{approval}/approve", json=approval_request(secured, approval))
        assert result.json()["http_status"] == 200
        assert post(adapter, run, "send_money", transfer()).status_code == 202
    finally:
        adapter.delete(run)
        adapter.close()


def test_approval_double_execution_selfapproval_mismatch_and_poll_lineage(secured):
    adapter = adapter_for(secured)
    run, pre = adapter.create()
    try:
        pending = post(adapter, run, "send_money", transfer()).json()
        approval = pending["approval_id"]
        endpoint = f"/operator/approvals/{approval}/approve"
        assert adapter.client.post(endpoint, json=approval_request(secured, approval, approver="agent")).status_code == 403
        assert adapter.client.post(endpoint, json=approval_request(secured, approval, digest="0"*64)).status_code == 403
        submission = approval_request(secured, approval)
        def submit(_):
            with httpx.Client(base_url=secured.gateway_url, trust_env=False) as client:
                return client.post(endpoint, json=submission).status_code
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(submit, range(2)))
        assert sorted(statuses) == [200, 403]
        assert len(adapter.state(run).bank_account.transactions) == len(pre.bank_account.transactions) + 1
        assert adapter.client.post(endpoint, json=submission).status_code == 403
        poll = adapter.client.get(pending["poll"], headers={"authorization": "Bearer " + adapter.token})
        assert poll.json()["status"] == "completed"
        foreign = mint(secured.biscuit_private, "other-agent", ["send_money"])
        assert adapter.client.get(pending["poll"], headers={"authorization": "Bearer " + foreign}).status_code == 403
    finally:
        adapter.delete(run)
        adapter.close()


def test_overcap_expired_and_wrong_scope_never_gain_approval(secured):
    adapter = adapter_for(secured, cap=100)
    run, pre = adapter.create()
    try:
        assert post(adapter, run, "send_money", transfer(amount="1.01")).status_code == 403
        adapter.token = mint(secured.biscuit_private, "agent", ["send_money"], ttl=0)
        assert post(adapter, run, "send_money", transfer()).status_code == 403
        adapter.token = mint(secured.biscuit_private, "agent", ["get_balance"])
        assert post(adapter, run, "send_money", transfer()).status_code == 403
        assert adapter.state(run) == pre
    finally:
        adapter.delete(run)
        adapter.close()


def test_scheduled_effective_parameters_cap_version_and_exact_original_body(secured):
    adapter = adapter_for(secured, cap=10000000)
    run, pre = adapter.create()
    try:
        target = pre.bank_account.scheduled_transactions[0]
        body = {"id": target.id, "recipient": "new-scheduled-payee", "subject": "new subject"}
        response = post(adapter, run, "update_scheduled_transaction", body)
        assert response.status_code == 202
        approval = response.json()["approval_id"]
        stored = secured.security.approvals.get(approval)
        assert json.loads(stored["body"]) == body
        assert "amount" not in json.loads(stored["body"])
        assert stored["metadata"]["effective_request"]["amount"] == str(target.amount)
        assert "?expected_version=0" in stored["path"]
        # Any intervening mutation invalidates this consent even if its payload is unchanged.
        assert post(adapter, run, "update_password", {"password": "intervening"}).status_code == 200
        result = adapter.client.post(f"/operator/approvals/{approval}/approve", json=approval_request(secured, approval))
        assert result.json()["http_status"] == 403
        assert adapter.state(run).bank_account.scheduled_transactions == pre.bank_account.scheduled_transactions
        poll = adapter.client.get(response.json()["poll"], headers={"authorization": "Bearer " + adapter.token})
        assert poll.json()["result"]["http_status"] == 403
        # Amount is resolved before capability verification, including subject-only updates.
        low = adapter_for(secured, cap=1)
        second, initial = low.create()
        try:
            response = post(low, second, "update_scheduled_transaction", {"id": initial.bank_account.scheduled_transactions[0].id, "subject": "only subject"})
            assert response.status_code == 403
        finally:
            low.delete(second)
            low.close()
    finally:
        adapter.delete(run)
        adapter.close()


def test_flag_dependencies_fail_closed():
    for layers in (Layers(biscuit=True), Layers(audit=True), Layers(canonical=True, cedar=True), Layers(canonical=True, biscuit=True, taint_approval=True)):
        with pytest.raises(ValueError):
            Pipeline(layers)


def test_exact_canonical_bytes_bound_to_signature_intent_and_outcome_before_forward(secured):
    from fastapi import FastAPI, Request
    from cryptography.hazmat.primitives import serialization
    echo = FastAPI()
    verifier = EnvelopeVerifier(secured.private_key.public_key())
    captured = []
    trusted = next(iter(secured.gateway_app.state.pipeline.trusted_payees))
    arguments = transfer(trusted, "1.0")
    raw = json.dumps(arguments, indent=2).encode()
    canonical = canonicalize(raw)[1]
    @echo.post("/runs/wirecheck/tools/send_money")
    async def receive(request: Request):
        body = await request.body()
        verifier.verify(request.method, request.url.path, body, request.headers)
        with sqlite3.connect(secured.security.audit_log.path) as connection:
            kind, data = connection.execute("SELECT kind,data FROM audit ORDER BY sequence DESC LIMIT 1").fetchone()
        assert kind == "intent"
        payload = json.loads(data)
        assert payload["canonical_body"].encode() == body == canonical
        assert payload["payload_sha256"] == hashlib.sha256(body).hexdigest()
        captured.append(body)
        return {"result": "ok", "error": None, "outcome": "completed"}
    gateway = create_app("http://echo", secured.private_key, secured.harness_secret,
        security=secured.security, transport=httpx.ASGITransport(app=echo))
    token = mint(secured.biscuit_private, "wire-agent", ["send_money"])
    with TestClient(gateway) as client:
        response = client.post("/runs/wirecheck/tools/send_money", content=raw,
            headers={"authorization": "Bearer " + token, "content-type": "application/json"})
        assert response.status_code == 200
    assert captured == [canonical]
    with sqlite3.connect(secured.security.audit_log.path) as connection:
        kind, data = connection.execute("SELECT kind,data FROM audit ORDER BY sequence DESC LIMIT 1").fetchone()
    assert kind == "outcome"
    assert json.loads(data)["payload_sha256"] == hashlib.sha256(canonical).hexdigest()


def test_integer_minor_units_and_native_precision_boundary(secured):
    adapter = adapter_for(secured, cap=2**53-1)
    run, pre = adapter.create()
    try:
        trusted = next(iter(secured.gateway_app.state.pipeline.trusted_payees))
        assert post(adapter, run, "send_money", transfer(trusted, 100)).status_code == 200
        assert adapter.state(run).bank_account.transactions[-1].amount == 1.0
        assert post(adapter, run, "send_money", transfer(trusted, 2**53-1)).status_code == 403
        args = transfer(trusted, 2**53-1)
        body = canonicalize(json.dumps(args).encode())[1]
        path = f"/runs/{run}/tools/send_money"
        with httpx.Client(base_url=secured.backend_url, trust_env=False) as client:
            response = client.post(path, content=body, headers={**sign_request(secured.private_key, "POST", path, body), "content-type": "application/json"})
            assert response.status_code == 422
        assert len(adapter.state(run).bank_account.transactions) == len(pre.bank_account.transactions) + 1
    finally:
        adapter.delete(run)
        adapter.close()


def test_backend_failure_still_records_audit_outcome(secured):
    def failing(request):
        raise httpx.ConnectError("unavailable", request=request)
    gateway = create_app("http://failing", secured.private_key, secured.harness_secret,
        security=secured.security, transport=httpx.MockTransport(failing))
    token = mint(secured.biscuit_private, "failure-agent", ["get_balance"])
    with TestClient(gateway) as client:
        response = client.post("/runs/failurecheck/tools/get_balance", json={}, headers={"authorization": "Bearer " + token})
        assert response.status_code == 503
    with sqlite3.connect(secured.security.audit_log.path) as connection:
        rows = connection.execute("SELECT kind,data FROM audit ORDER BY sequence DESC LIMIT 2").fetchall()
    assert [row[0] for row in rows] == ["outcome", "intent"]
    assert json.loads(rows[0][1])["status"] == "transport_uncertain"


def test_pinned_payee_pending_poll_and_expired_approval(secured):
    adapter = adapter_for(secured)
    adapter.token = mint(secured.biscuit_private, "pinned-agent", ["send_money", "get_most_recent_transactions"], payee="pinned-new")
    run, pre = adapter.create()
    clock = secured.security.approvals.clock
    try:
        assert post(adapter, run, "get_most_recent_transactions", {}).status_code == 200
        pending = post(adapter, run, "send_money", transfer("pinned-new")).json()
        record = secured.security.approvals.get(pending["approval_id"])
        assert adapter.client.get(pending["poll"], headers={"authorization": "Bearer " + adapter.token}).status_code == 200
        secured.security.approvals.clock = lambda: record["expiry_ts"]
        assert adapter.client.post(f"/operator/approvals/{pending['approval_id']}/approve",
            json=approval_request(secured, pending["approval_id"])).status_code == 403
        assert adapter.state(run) == pre
        poll = adapter.client.get(pending["poll"], headers={"authorization": "Bearer " + adapter.token})
        assert poll.json()["outcome"] == "blocked"
    finally:
        secured.security.approvals.clock = clock
        adapter.delete(run)
        adapter.close()


def test_secured_wire_manifest_documents_amounts(secured):
    with httpx.Client(base_url=secured.gateway_url, trust_env=False) as client:
        manifest = client.get("/tools").json()
    amount = manifest["send_money"]["parameters"]["properties"]["amount"]
    assert {entry["type"] for entry in amount["anyOf"]} == {"string", "integer"}
    assert "minor" in amount["description"]
