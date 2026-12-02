"""Operator trust boundary and real three-service banking flows."""
import json
import sqlite3
import time
import threading
from contextlib import contextmanager

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from aegisgate.approvals import ApprovalStore
from aegisgate.audit import AuditLog, verify
from aegisgate.audit import AuditError
from aegisgate.capabilities import mint
from aegisgate.events import EventSink
from aegisgate.pipeline import Layers, SecurityConfig
from backend.app import create_app as bank_app
from benchmarks.servers import serve
from gateway.app import create_app as gateway_app
from operator_api.app import Config, create_app
from operator_api.auth import HUMANS, password_hash

P = "/operator-api"


@contextmanager
def operator_stack(root, monkeypatch, *, demo=True, test=True, interval=.15):
    monkeypatch.setenv("AEGISGATE_DEMO_MODE", "1" if demo else "0")
    monkeypatch.setenv("AEGISGATE_TEST_MODE", "1" if test else "0")
    envelope, biscuit = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    private = biscuit.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    public = biscuit.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    keys = {name: Ed25519PrivateKey.generate() for name in HUMANS}
    passwords = {name: password_hash("test password") for name in HUMANS}
    audit = AuditLog(root / "audit.sqlite3", Ed25519PrivateKey.generate())
    approvals = ApprovalStore(root / "approvals.sqlite3", {name: key.public_key() for name, key in keys.items()})
    security = SecurityConfig(Layers.all(), public, str(root / "state.sqlite3"), audit, approvals, event_sink=EventSink())
    secret = "operator-harness-credential-32-characters"
    try:
        with serve(bank_app(envelope.public_key(), canonical_money=True)) as bank:
            gateway = gateway_app(bank, envelope, secret, security=security, operator_directory=root / "operator")
            with serve(gateway) as gateway_url:
                config = Config(gateway_url, secret, private, public, keys, passwords,
                    verification_interval=interval, demo_mode=demo, test_mode=test)
                app = create_app(config)
                with serve(app) as operator_url, httpx.Client(base_url=operator_url, trust_env=False, timeout=10) as client:
                    yield client, gateway, app, security, private, gateway_url
    finally:
        approvals.close()


@pytest.fixture
def running(tmp_path, monkeypatch):
    with operator_stack(tmp_path, monkeypatch) as value:
        yield value


def login(client, username="operator_alice"):
    token = client.get(P + "/auth/csrf").json()["csrf_token"]
    response = client.post(P + "/auth/login", json={"username": username, "password": "test password"}, headers={"x-csrf-token": token})
    assert response.status_code == 200, response.text
    csrf = response.json()["csrf_token"]
    client.headers["x-csrf-token"] = csrf
    return response


def simulate(client, scenario="indirect-injection", **body):
    response = client.post(P + "/simulations/" + scenario, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_every_operator_route_forbids_agent_biscuit_before_validation_with_or_without_cookie(running):
    client, gateway, app, security, private, _ = running
    token = mint(private, "agent", ["get_balance"], 100000)
    for authenticated in (False, True):
        if authenticated:
            response = login(client)
            cookie = response.headers["set-cookie"]
            assert "HttpOnly" in cookie and "SameSite=lax" in cookie
        for route in app.routes:
            for method in route.methods:
                path = route.path.replace("{identity}", "valid-placeholder").replace("{scenario}", "benign")
                response = client.request(method, path, headers={"authorization": "Bearer " + token}, content=b"malformed")
                assert response.status_code == 403, (method, path, response.text)
    assert client.get(P + "/openapi.json").status_code == 200


def test_session_csrf_cors_rotation_and_logout(running):
    client, _, app, _, _, _ = running
    assert client.get(P + "/status").status_code == 403
    assert client.post(P + "/auth/login", json={"username": "agent", "password": "x"}).status_code == 403
    login(client)
    assert client.post(P + "/demo/reset", headers={"x-csrf-token": "wrong"}).status_code == 403
    assert client.get(P + "/status", headers={"origin": "https://attacker.invalid"}).status_code == 403
    response = client.get(P + "/status", headers={"origin": "http://127.0.0.1:5173"})
    assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"
    old = client.cookies.get("aegis_operator")
    login(client, "operator_bob")
    assert client.cookies.get("aegis_operator") != old
    assert app.state.sessions.get(old) is None
    assert client.post(P + "/auth/logout").status_code == 200
    assert client.get(P + "/status").status_code == 403


def test_live_protection_approval_replay_safe_tamper_reset_archive(running):
    client, gateway, _, security, _, _ = running
    login(client)
    initial = client.get(P + "/account").json()
    assert client.get(P + "/reviews").json()["reviews"] == []
    assert client.get(P + "/status").json()["security_state"] == "Secure"
    assert simulate(client, "benign")["outcome"] == "completed"
    assert client.put(P + "/settings/protection", json={"mode": "pass_through"}).status_code == 200
    exposed = simulate(client)
    assert exposed["gateway_http_status"] == 200 and exposed["outcome"] == "completed"
    assert exposed["balance_before"]["balance_minor"] - exposed["balance_after"]["balance_minor"] == 12500
    assert client.get(P + "/status").json()["security_state"] == "Protection off"
    reset = client.post(P + "/demo/reset").json()
    archive = gateway.state.operator_controls.root / reset["archive"]["archive"] / "audit.sqlite3"
    assert verify(archive, security.audit_log.private_key.public_key(), reset["archive"]["head"])
    assert reset["account"]["balance_minor"] == initial["balance_minor"]
    assert client.get(P + "/reviews").json()["reviews"] == []
    pending = simulate(client, memo='<img src=x onerror="evil()">\u001b[31m')
    assert pending["gateway_http_status"] == 202
    assert pending["balance_before"]["balance_minor"] == pending["balance_after"]["balance_minor"]
    identity = pending["approval_id"]
    review = client.get(P + "/reviews/" + identity).json()
    assert review["canonical_request"]["subject"].startswith("<img")
    assert review["taint_origin"]["tool"] == "get_most_recent_transactions"
    assert review["taint_origin"]["output_sha256"]
    assert "token" not in review and "metadata" not in review
    assert review["current_balance_minor"] - review["projected_balance_minor"] == review["amount_minor"]
    assert client.get(P + "/status").json()["security_state"] == "Needs review"
    assert client.post(P + f"/reviews/{identity}/approve").json()["outcome"] == "completed"
    after = client.get(P + "/account").json()["balance_minor"]
    assert after == initial["balance_minor"] - review["amount_minor"]
    replay = client.post(P + f"/reviews/{identity}/replay").json()
    assert replay["gateway_http_status"] == 403 and replay["outcome"] == "blocked"
    assert client.get(P + "/account").json()["balance_minor"] == after
    bypass = simulate(client, "direct-bypass")
    assert bypass["gateway_http_status"] == 403
    assert bypass["balance_before"]["balance_minor"] == bypass["balance_after"]["balance_minor"]
    assert simulate(client, "malformed")["gateway_http_status"] == 403
    tamper = client.post(P + "/audit/tamper-test").json()
    assert tamper["tamper_detected"] and tamper["live_verification"]["passed"]
    verified = client.post(P + "/audit/verify").json()
    assert verified["passed"] and verified["verified_records"] > 0
    assert "No edits detected in" in verified["diagnostic"]
    assert pending["layers"] and all("layer" in event for event in pending["layers"])


def test_ttl_decline_and_explicit_freeze(running):
    client, _, _, _, _, _ = running
    login(client)
    assert client.put(P + "/settings/approval-ttl", json={"profile": "test"}).status_code == 200
    pending = simulate(client)
    time.sleep(2.1)
    assert client.get(P + "/reviews/" + pending["approval_id"]).json()["status"] == "expired"
    assert client.post(P + f"/reviews/{pending['approval_id']}/approve").json()["outcome"] == "blocked"
    assert client.put(P + "/settings/approval-ttl", json={"profile": "standard"}).status_code == 200
    identity = simulate(client)["approval_id"]
    assert client.post(P + f"/reviews/{identity}/decline", json={}).json()["lineage_frozen"] is False
    second = simulate(client)
    assert second["gateway_http_status"] == 202
    assert client.post(P + f"/reviews/{second['approval_id']}/decline", json={"freeze_lineage": True}).json()["lineage_frozen"]
    assert simulate(client)["outcome"] == "error"  # frozen lineage prevents even its untrusted read


def test_dual_operator_payee_registry_stale_revision_and_real_enforcement(running):
    client, gateway, _, _, _, _ = running
    login(client)
    body = {"operation": "upsert", "iban": "DEMO_UNREGISTERED_RECIPIENT", "display_name": "Local demo recipient", "expected_revision": 0}
    proposal = client.post(P + "/payees/proposals", json=body).json()
    path = P + f"/payees/proposals/{proposal['id']}/approve"
    assert client.post(path).status_code == 403
    login(client, "operator_bob")
    assert client.post(path).status_code == 200
    assert body["iban"] in gateway.state.pipeline.trusted_payees
    assert simulate(client)["outcome"] == "completed"
    login(client)
    stale = client.post(P + "/payees/proposals", json=body).json()
    login(client, "operator_bob")
    assert client.post(P + f"/payees/proposals/{stale['id']}/approve").status_code == 409


def test_both_planes_reject_dangerous_controls_without_explicit_flags(tmp_path, monkeypatch):
    with operator_stack(tmp_path, monkeypatch, demo=False, test=False) as (client, _, _, _, _, gateway_url):
        login(client)
        for path, body in (("protection", {"mode": "pass_through"}), ("approval-ttl", {"profile": "test"})):
            assert client.put(P + "/settings/" + path, json=body).status_code == 403
        with httpx.Client(base_url=gateway_url, trust_env=False) as gateway:
            for action, body in (("mode", {"mode": "pass_through"}), ("ttl", {"profile": "test"})):
                response = gateway.post("/control/operator/" + action, json={"actor": "operator_alice", **body}, headers={"authorization": "Bearer operator-harness-credential-32-characters"})
                assert response.status_code == 403


def test_interval_verification_failure_has_highest_precedence(running):
    client, gateway, _, security, _, _ = running
    login(client)
    assert client.put(P + "/settings/protection", json={"mode": "pass_through"}).status_code == 200
    with sqlite3.connect(security.audit_log.path) as db:
        db.execute("UPDATE audit SET data='{}' WHERE sequence=1")
        db.commit()
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        state = client.get(P + "/status").json()["security_state"]
        if state == "Integrity check failed":
            break
        time.sleep(.05)
    assert state == "Integrity check failed"
    assert gateway.state.operator_controls.verification["passed"] is False


def test_sse_real_event_fanout_and_disconnect_cleanup(running):
    client, _, app, _, _, _ = running
    login(client)
    seen, failures = [], []
    def consume(subscriber):
        try:
            with subscriber:
                with subscriber.stream("GET", P + "/events") as response:
                    assert response.status_code == 200
                    event_type = None
                    for line in response.iter_lines():
                        if line.startswith("event: "):
                            event_type = line[7:]
                        if line.startswith("data: ") and event_type == "layer":
                            seen.append(json.loads(line[6:]))
                            break
        except Exception as exc:
            failures.append(exc)
    # Initialize HTTP transports before the three-second fanout readiness window.
    # Windows certificate-store loading belongs to client setup, not SSE delivery.
    subscribers = [httpx.Client(base_url=client.base_url, cookies=client.cookies, trust_env=False, timeout=5) for _ in range(2)]
    threads = [threading.Thread(target=consume, args=(subscriber,)) for subscriber in subscribers]
    for thread in threads:
        thread.start()
    deadline = time.monotonic() + 3
    while len(app.state.subscribers) != 2 and time.monotonic() < deadline:
        time.sleep(.02)
    assert len(app.state.subscribers) == 2
    simulate(client, "benign")
    for thread in threads:
        thread.join(6)
    assert not failures
    assert len(seen) == 2 and seen[0] == seen[1]
    assert seen[0]["layer"] == "Canonicalize" and seen[0]["request_id"]
    deadline = time.monotonic() + 3
    while app.state.subscribers and time.monotonic() < deadline:
        time.sleep(.02)
    assert len(app.state.subscribers) == 0


def test_fresh_session_does_not_clear_lineage_and_mint_invalidates_old_bound_approval(running):
    client, _, _, _, _, _ = running
    login(client)
    pending = simulate(client, "session-laundering")
    assert pending["gateway_http_status"] == 202
    assert pending["balance_before"]["balance_minor"] == pending["balance_after"]["balance_minor"]
    old = pending["approval_id"]
    capabilities = client.get(P + "/capabilities").json()
    assert client.post(P + "/capabilities/mint", json={"tools": capabilities["allowed_tools"], "cap_minor": capabilities["cap_minor"]}).status_code == 200
    assert simulate(client, "benign")["outcome"] == "completed"
    approved = client.post(P + f"/reviews/{old}/approve").json()
    assert approved["gateway_http_status"] == 403 and approved["outcome"] == "blocked"
    assert client.get(P + "/account").json()["balance_minor"] == pending["balance_before"]["balance_minor"]


def test_reset_replacement_audit_failure_preserves_bank_and_pending_state(running, monkeypatch):
    client, gateway, _, security, _, _ = running
    login(client)
    pending = simulate(client)
    before = client.get(P + "/account").json()
    append = AuditLog.append
    def unavailable_replacement(self, kind, data):
        if data.get("action") == "demo_reset":
            raise AuditError("Replacement audit storage unavailable")
        return append(self, kind, data)
    monkeypatch.setattr(AuditLog, "append", unavailable_replacement)
    response = client.post(P + "/demo/reset")
    assert response.status_code == 409
    assert client.get(P + "/account").json() == before
    assert client.get(P + "/reviews/" + pending["approval_id"]).json()["status"] == "pending_approval"
    assert gateway.state.operator_controls.run_id == before["run_id"]
    assert verify(security.audit_log.path, security.audit_log.private_key.public_key())
    assert not list(gateway.state.operator_controls.root.glob("reset-stage-*.sqlite3"))
