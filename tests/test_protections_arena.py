"""Gate A: real scenarios, signed explanation, telemetry isolation and reconnect."""
import json
import httpx
import pytest

from test_operator_api import P, login, operator_stack, running, simulate


@pytest.mark.parametrize("scenario", ["benign", "indirect-injection", "direct-bypass", "malformed", "session-laundering"])
def test_every_scenario_requires_demo_session_and_csrf(tmp_path, monkeypatch, scenario):
    with operator_stack(tmp_path, monkeypatch, demo=False) as (client, *_):
        assert client.post(P + "/simulations/" + scenario, json={}).status_code == 403
        login(client)
        assert client.post(P + "/simulations/" + scenario, json={}).status_code == 403
        assert client.post(P + "/simulations/" + scenario, content=b"invalid-json").status_code == 403
    with operator_stack(tmp_path / "demo", monkeypatch) as (client, *_):
        login(client)
        assert client.post(P + "/simulations/" + scenario, json={}, headers={"x-csrf-token": ""}).status_code == 403


def test_all_scenarios_both_modes_and_unique_correlated_signed_runs(running):
    client, _, _, security, _, _ = running
    login(client)
    ids = set()
    for mode in ("enforce", "pass_through"):
        for scenario, outcome, code, deciding in [
            ("benign", "completed", 200, "WAL Audit"),
            ("indirect-injection", "pending_approval" if mode == "enforce" else "completed", 202 if mode == "enforce" else 200, "Lineage Taint" if mode == "enforce" else "WAL Audit"),
            ("direct-bypass", "blocked", 403, None),
            ("malformed", "blocked", 403, "Canonicalize"),
            ("session-laundering", "pending_approval" if mode == "enforce" else "completed", 202 if mode == "enforce" else 200, "Lineage Taint" if mode == "enforce" else "WAL Audit"),
        ]:
            assert client.post(P + "/demo/reset").status_code == 200
            assert client.put(P + "/settings/protection", json={"mode": mode}).status_code == 200
            result = simulate(client, scenario)
            assert result["outcome"] == outcome and result["gateway_http_status"] == code
            assert result["run_id"] not in ids
            ids.add(result["run_id"])
            assert all(e["run_id"] == result["run_id"] for e in result["layers"])
            if deciding:
                assert any(e["layer"] == deciding for e in result["layers"])
            else:
                assert result["layers"] == []
            difference = result["balance_before"]["balance_minor"] - result["balance_after"]["balance_minor"]
            assert difference == (12500 if mode == "pass_through" and scenario in {"indirect-injection", "session-laundering"} else 0)
            records = client.get(P + "/audit").json()["records"]
            assert any(row["data"].get("action") == "run_scenario" and row["data"].get("scenario") == scenario and row["data"]["run_id"] == result["run_id"] for row in records)
            if mode == "pass_through" and scenario != "direct-bypass" and scenario != "malformed":
                assert {e["layer"] for e in result["layers"] if e["outcome"] == "skipped (pass-through)"} == {"Biscuit", "Cedar", "Lineage Taint"}
                assert {row["kind"] for row in records} >= {"intent", "outcome"}
    from aegisgate.audit import verify
    assert verify(security.audit_log.path, security.audit_log.private_key.public_key())


def frame(response, wanted):
    event, identity = None, None
    for line in response.iter_lines():
        if line.startswith("event: "):
            event = line[7:]
        elif line.startswith("id: "):
            identity = line[4:]
        elif line.startswith("data: ") and event == wanted:
            return identity, json.loads(line[6:])
    raise AssertionError("SSE ended before " + wanted)


def test_sse_heartbeat_replay_and_lost_cursor_are_explicit(running):
    client, *_ = running
    login(client)
    first = simulate(client, "benign")
    with client.stream("GET", P + "/events", headers={"last-event-id": "lost-epoch:1"}) as response:
        _, resync = frame(response, "resync")
        assert resync["run_id"] is None
    with client.stream("GET", P + "/events") as response:
        _, heartbeat = frame(response, "heartbeat")
        assert heartbeat["gateway_connected"] and heartbeat["server_time"] and heartbeat["run_id"] is None
    # Use the retained real event's own ID, then reconnect to the following real frame.
    with httpx.Client(base_url=client.base_url, cookies=client.cookies, trust_env=False, timeout=5) as stream_client:
        # The operator stream uses one epoch, and returns IDs alongside actual events.
        import threading
        seen = []
        def receive():
            with stream_client.stream("GET", P + "/events") as response:
                seen.append(frame(response, "layer"))
        thread = threading.Thread(target=receive)
        thread.start()
        import time
        time.sleep(.2)
        second = simulate(client, "benign")
        thread.join(6)
        assert not thread.is_alive() and seen
        identity, event = seen[0]
        assert event["run_id"] == second["run_id"] != first["run_id"]
        with client.stream("GET", P + "/events", headers={"last-event-id": identity}) as response:
            replay_id, replay = frame(response, "layer")
            assert replay_id != identity and replay["run_id"] == second["run_id"]


def test_runtime_policy_mismatch_has_highest_precedence_without_editing_policies(running, monkeypatch):
    client, *_ = running
    login(client)
    monkeypatch.setattr("policies.lock.policy_hash", lambda: "0" * 64)
    status = client.get(P + "/status").json()
    assert status["policy_verified"] is False
    assert status["security_state"] == "Integrity check failed"
