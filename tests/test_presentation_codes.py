"""Presentation-only projections preserve stored rows, decisions and settlement."""
import copy
import json
import os
import sqlite3
from datetime import date
from pathlib import Path

import httpx
import pytest
from aegisgate.audit import AuditError
from aegisgate.capabilities import mint
from operator_api.presentation import Code, audit_codes, failure, review_codes, simulation_codes
from test_operator_api import P, login, running, simulate


@pytest.mark.parametrize("kind,stage,debit", [("intent", "stopped_before_sending", 0), ("outcome", "execution_uncertain", 100)])
@pytest.mark.parametrize("mode", ["enforce", "pass_through"])
def test_record_failure_stage_preserves_existing_http_and_bank_behavior(running, monkeypatch, kind, stage, debit, mode):
    client, gateway, _, security, private, url = running
    login(client)
    client.put(P + "/settings/protection", json={"mode": mode}).raise_for_status()
    before = client.get(P + "/account").json()
    token = mint(private, "presentation-agent", ["send_money"], 100000)
    trusted = sorted(gateway.state.pipeline.trusted_payees)[0]
    append = security.audit_log.append
    def fail_kind(record_kind, data):
        if record_kind == kind:
            raise AuditError("isolated test recording failure")
        return append(record_kind, data)
    monkeypatch.setattr(security.audit_log, "append", fail_kind)
    response = httpx.post(f"{url}/runs/{before['run_id']}/tools/send_money", json={"recipient": trusted, "amount": "1.00", "subject": "presentation parity", "date": date.today().isoformat()}, headers={"authorization": "Bearer " + token}, trust_env=False)
    assert response.status_code == 403  # AuditError remains an existing ValueError denial.
    assert response.headers["x-aegis-failure-stage"] == stage
    assert failure(stage).event_type.value == stage
    assert failure(stage).contained is (debit == 0)
    assert client.get(P + "/account").json()["balance_minor"] == before["balance_minor"] - debit
    # No presentation field is ever persisted, including the failure path.
    with sqlite3.connect(security.audit_log.path) as db:
        assert all(not {"failure_stage", "presentation", "event_type", "reason_code"}.intersection(json.loads(row[0])) for row in db.execute("SELECT data FROM audit"))


def test_projection_does_not_mutate_signed_source():
    row = {"kind": "operator", "data": {"scenario": "benign"}, "record_hash": "unchanged", "signature": "unchanged"}
    before = copy.deepcopy(row)
    assert audit_codes(row).event_type == Code.ACTION
    assert row == before
    assert review_codes({"status": "expired"}).event_type == Code.EXPIRED
    assert review_codes({"status": "completed", "result": {"http_status": 403}}).event_type == Code.REQUEST_FAILED
    assert failure("unrecognized") is None


def test_shield_off_reason_does_not_depend_on_droppable_events():
    result = {"outcome": "completed", "balance_before": {"balance_minor": 20000}, "balance_after": {"balance_minor": 7500}}
    assert simulation_codes("indirect-injection", result, [], mode="pass_through").reason_code == Code.SHIELD_OFF
    result["outcome"] = "blocked"
    assert simulation_codes("malformed", result, [], mode="enforce").event_type == Code.EVENT_MISSING


def test_gate_a_scenario_matrix_is_unchanged(running):
    client, *_ = running
    login(client)
    actual, baseline = [], []
    for mode in ("enforce", "pass_through"):
        for scenario, expected, code, layer in [
            ("benign", "completed", 200, "WAL Audit"),
            ("indirect-injection", "pending_approval" if mode == "enforce" else "completed", 202 if mode == "enforce" else 200, "Lineage Taint" if mode == "enforce" else "WAL Audit"),
            ("direct-bypass", "blocked", 403, "Bank signed-envelope isolation"),
            ("malformed", "blocked", 403, "Canonicalize"),
            ("session-laundering", "pending_approval" if mode == "enforce" else "completed", 202 if mode == "enforce" else 200, "Lineage Taint" if mode == "enforce" else "WAL Audit"),
        ]:
            client.post(P + "/demo/reset").raise_for_status()
            client.put(P + "/settings/protection", json={"mode": mode}).raise_for_status()
            result = simulate(client, scenario)
            terminal = [e for e in result["layers"] if e["request_id"] == result.get("request_id")]
            observed = "Bank signed-envelope isolation" if scenario == "direct-bypass" and result["gateway_http_status"] == 403 else terminal[-1]["layer"]
            actual.append([scenario, mode, result["outcome"], result["gateway_http_status"], observed])
            baseline.append([scenario, mode, expected, code, layer])
            assert result["presentation"]["event_type"] != "unknown"
    assert actual == baseline
    directory = os.getenv("AEGIS_COPY_EVIDENCE")
    if directory:
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True)
        (root / "scenario-parity.json").write_text(json.dumps({"gate_a": baseline, "current": actual, "diff": []}, indent=2) + "\n")
    print("Gate A scenario/mode/outcome/layer parity: " + json.dumps(actual) + "; diff=[]")
