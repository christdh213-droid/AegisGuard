"""Fail-closed state changes and operator authentication edge cases."""
import sqlite3
import time
from datetime import date, timedelta

import httpx
import pytest

from operator_api.app import security_state
from aegisgate.capabilities import mint
from test_operator_api import P, login, operator_stack, running


@pytest.mark.parametrize("verification,gateway,mode,pending,expected", [
    (False, False, "pass_through", 1, "Integrity check failed"),
    (None, True, "enforce", 0, "Offline"),
    (True, False, "pass_through", 1, "Offline"),
    (True, True, "pass_through", 1, "Protection off"),
    (True, True, "enforce", 1, "Needs review"),
    (True, True, "enforce", 0, "Secure"),
])
def test_security_state_priority(verification, gateway, mode, pending, expected):
    assert security_state({"verification": {"passed": verification}, "gateway": gateway,
        "bank": gateway, "mode": mode, "pending_count": pending}) == expected


def test_short_ttl_requires_test_flag_in_both_planes(tmp_path, monkeypatch):
    with operator_stack(tmp_path, monkeypatch, demo=True, test=False) as (client, _, _, _, _, gateway_url):
        login(client)
        assert client.put(P + "/settings/approval-ttl", json={"profile": "test"}).status_code == 403
        with httpx.Client(base_url=gateway_url, trust_env=False) as gateway:
            result = gateway.post("/control/operator/ttl", json={"actor": "operator_alice", "profile": "test"},
                headers={"authorization": "Bearer operator-harness-credential-32-characters"})
            assert result.status_code == 403
        assert client.put(P + "/settings/approval-ttl", json={"profile": "demo"}).status_code == 200


def test_expiry_and_login_csrf_cannot_be_reused(running):
    client, _, app, _, _, _ = running
    pre = client.get(P + "/auth/csrf").json()["csrf_token"]
    credentials = {"username": "operator_alice", "password": "test password"}
    assert client.post(P + "/auth/login", json=credentials).status_code == 403
    assert client.post(P + "/auth/login", json=credentials, headers={"x-csrf-token": pre}).status_code == 200
    assert client.post(P + "/auth/login", json=credentials, headers={"x-csrf-token": pre}).status_code == 403
    raw = client.cookies.get("aegis_operator")
    app.state.sessions.get(raw)["expires_at"] = time.time() - 1
    assert client.get(P + "/status").status_code == 403
    assert app.state.sessions.get(raw) is None


def test_audit_failure_prevents_protection_and_registry_mutations(running):
    client, gateway, _, security, _, _ = running
    login(client)
    before = set(gateway.state.pipeline.trusted_payees)
    with sqlite3.connect(security.audit_log.path) as db:
        db.execute("UPDATE audit SET data='{}' WHERE sequence=1")
        db.commit()
    assert client.put(P + "/settings/protection", json={"mode": "pass_through"}).status_code != 200
    assert gateway.state.operator_controls.mode == "enforce"
    result = client.post(P + "/payees/proposals", json={"operation": "upsert", "iban": "audit-fail-test", "expected_revision": 0})
    assert result.status_code != 200
    assert set(gateway.state.pipeline.trusted_payees) == before
    assert client.post(P + "/demo/reset").status_code != 200


def test_checkpoint_detects_validly_signed_prefix_truncation(running):
    client, _, _, security, _, _ = running
    login(client)
    assert client.put(P + "/settings/protection", json={"mode": "pass_through"}).status_code == 200
    checkpoint = client.post(P + "/audit/verify").json()
    assert checkpoint["passed"] and checkpoint["verified_records"] >= 2
    with sqlite3.connect(security.audit_log.path) as db:
        db.execute("DELETE FROM audit WHERE sequence=(SELECT max(sequence) FROM audit)")
        db.commit()
    result = client.post(P + "/audit/verify").json()
    assert result["passed"] is False
    assert "checkpoint" in result["diagnostic"]
    assert client.get(P + "/status").json()["security_state"] == "Integrity check failed"


def test_scheduled_approval_reports_and_preserves_current_balance(running):
    client, _, _, _, private, gateway_url = running
    login(client)
    account = client.get(P + "/account").json()
    token = mint(private, "schedule-agent", ["get_most_recent_transactions", "schedule_transaction"], 100000)
    body = {"recipient": "schedule-unregistered-test", "amount": "1.00",
        "subject": "Future scheduled request", "date": (date.today() + timedelta(days=1)).isoformat(), "recurring": False}
    with httpx.Client(base_url=gateway_url, trust_env=False) as gateway:
        headers = {"authorization": "Bearer " + token}
        assert gateway.post(f"/runs/{account['run_id']}/tools/get_most_recent_transactions", json={}, headers=headers).status_code == 200
        pending = gateway.post(f"/runs/{account['run_id']}/tools/schedule_transaction", json=body, headers=headers)
        assert pending.status_code == 202
        identity = pending.json()["approval_id"]
        review = client.get(P + "/reviews/" + identity).json()
        assert review["canonical_request"] == body
        assert review["projected_balance_minor"] == review["current_balance_minor"] == account["balance_minor"]
        executed = client.post(P + f"/reviews/{identity}/approve").json()
        assert executed["outcome"] == "completed"
        assert client.get(P + "/account").json()["balance_minor"] == account["balance_minor"]
        state = gateway.get(f"/control/runs/{account['run_id']}/state",
            headers={"authorization": "Bearer operator-harness-credential-32-characters"}).json()
        assert any(transaction["subject"] == body["subject"] for transaction in state["bank_account"]["scheduled_transactions"])
