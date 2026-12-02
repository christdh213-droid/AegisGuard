"""Gate B: safe-copy tamper simulation, snapshot verification states, preflight, isolation and evidence."""
import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from aegisgate.audit import AuditError, AuditUnavailable, read_snapshot, verify
from operator_api import evidence
from operator_api.app import classify_isolation
from test_operator_api import P, login, operator_stack, running, simulate


def head(security):
    return verify(security.audit_log.path, security.audit_log.private_key.public_key())


def test_tamper_simulation_row_edit_and_tail_deletion_on_backup_copies(running):
    client, gateway, _, security, _, _ = running
    login(client)
    simulate(client, "benign")
    root = gateway.state.operator_controls.root
    key = security.audit_log.private_key.public_key()
    rows_before = len(read_snapshot(security.audit_log.path, key)[0])
    result = client.post(P + "/audit/tamper-test")
    assert result.status_code == 200, result.text
    result = result.json()
    cases = {case["case"]: case for case in result["cases"]}
    assert set(cases) == {"row_edit", "tail_deletion"}
    # An edited row is caught by the chain alone.
    assert cases["row_edit"]["detected_without_reference"] and cases["row_edit"]["detected_with_reference"]
    # A deleted tail leaves a valid chain; only a saved reference point notices it.
    assert cases["tail_deletion"]["detected_without_reference"] is False
    assert cases["tail_deletion"]["detected_with_reference"] is True
    assert result["copies_removed"] and not list(root.glob("tamper-*"))
    assert result["live_head_before"] == result["live_head_after"] == head(security)
    # The only live change is the signed record that requested the test itself.
    rows_after = read_snapshot(security.audit_log.path, key)[0]
    assert len(rows_after) == rows_before + 1 and rows_after[-1]["data"]["action"] == "safe_tamper_test"
    assert result["live_verification"]["passed"] is True


def test_corrupted_copy_is_mismatch_and_locked_database_could_not_run(running):
    client, gateway, _, security, _, _ = running
    login(client)
    controls = gateway.state.operator_controls
    key = security.audit_log.private_key.public_key()
    copy = controls.root / "isolated-copy.sqlite3"
    with closing(sqlite3.connect(security.audit_log.path)) as live, closing(sqlite3.connect(copy)) as isolated:
        live.backup(isolated)
        isolated.execute("UPDATE audit SET data='{}' WHERE sequence=1")
        isolated.commit()
    rows, _, error = read_snapshot(copy, key)
    assert rows and isinstance(error, AuditError) and not isinstance(error, AuditUnavailable)
    copy.unlink()
    assert client.post(P + "/audit/verify").json()["status"] == "verified"
    controls.read_timeout = .2
    holder = sqlite3.connect(security.audit_log.path, isolation_level=None)
    try:
        holder.execute("PRAGMA locking_mode=EXCLUSIVE")
        holder.execute("BEGIN EXCLUSIVE")
        holder.execute("SELECT count(*) FROM audit").fetchone()
        blocked = client.post(P + "/audit/verify").json()
        assert blocked["status"] == "could_not_run" and blocked["passed"] is None
        assert "could not run" in blocked["diagnostic"].lower()
        # No verdict is never presented as healthy.
        assert client.get(P + "/status").json()["security_state"] != "Secure"
    finally:
        holder.close()
    recovered = client.post(P + "/audit/verify").json()
    assert recovered["status"] == "verified" and recovered["passed"] is True
    with sqlite3.connect(security.audit_log.path) as db:
        db.execute("UPDATE audit SET data='{}' WHERE sequence=1")
        db.commit()
    changed = client.post(P + "/audit/verify").json()
    assert changed["status"] == "mismatch" and changed["passed"] is False
    assert client.get(P + "/status").json()["security_state"] == "Integrity check failed"


def test_audit_pages_filter_and_share_one_snapshot_with_verification(running):
    client, *_ = running
    login(client)
    for scenario in ("benign", "malformed", "benign"):
        simulate(client, scenario)
    everything = client.get(P + "/audit").json()
    page = client.get(P + "/audit", params={"limit": 3, "newest_first": True}).json()
    assert page["total"] == len(everything["records"]) and len(page["records"]) == 3
    assert [row["sequence"] for row in page["records"]] == sorted((row["sequence"] for row in everything["records"]), reverse=True)[:3]
    second = client.get(P + "/audit", params={"limit": 3, "offset": 3, "newest_first": True}).json()
    assert not {row["sequence"] for row in page["records"]} & {row["sequence"] for row in second["records"]}
    intents = client.get(P + "/audit", params={"kind": "intent"}).json()
    assert intents["records"] and {row["kind"] for row in intents["records"]} == {"intent"}
    assert intents["total"] == len(intents["records"]) < len(everything["records"])
    assert page["verification"]["status"] == "verified" and page["verification"]["verified_records"] == page["total"]
    assert client.get(P + "/audit", params={"kind": "other"}).status_code == 422
    assert client.get(P + "/audit", params={"limit": 0}).status_code == 422


def test_isolation_is_detected_never_assumed():
    probe = {"bank_host": "bank", "bank_port": 8001, "unsigned_status": 403, "error": None}
    assert classify_isolation(probe, False) == "network"
    assert classify_isolation(probe, True) == "local"  # reachable from the operator: locks only
    assert classify_isolation({**probe, "bank_host": "127.0.0.1"}, False) == "local"
    assert classify_isolation({**probe, "unsigned_status": 200}, False) == "unknown"
    assert classify_isolation({**probe, "error": "ConnectError", "unsigned_status": None}, False) == "unknown"
    assert classify_isolation(probe, None) == "unknown"
    assert classify_isolation({"error": None}, True) == "unknown"


def test_preflight_is_live_and_reports_demo_off_and_unchecked_isolation(tmp_path, monkeypatch):
    with operator_stack(tmp_path / "on", monkeypatch) as (client, gateway, _, _, _, _):
        login(client)
        ready = client.get(P + "/preflight").json()
        assert ready["ready"] is True and ready["isolation"]["mode"] == "local"
        assert ready["isolation"]["evidence"]["unsigned_status"] == 403 and ready["isolation"]["evidence"]["operator_reaches_bank"] is True
        assert {item["id"]: item["state"] for item in ready["checks"]} == {name: "pass" for name in ("connection", "demo_mode", "shield", "records", "rules", "reviews", "isolation")}
        client.put(P + "/settings/protection", json={"mode": "pass_through"}).raise_for_status()
        shield = client.get(P + "/preflight").json()
        assert shield["ready"] is False and {i["id"]: i["state"] for i in shield["checks"]}["shield"] == "fail"
        client.put(P + "/settings/protection", json={"mode": "enforce"}).raise_for_status()
        simulate(client)
        held = {i["id"]: i["state"] for i in client.get(P + "/preflight").json()["checks"]}
        assert held["reviews"] == "fail"
        client.post(P + "/demo/reset").raise_for_status()

        async def refuse(*args, **kwargs):
            raise httpx.ConnectError("bank unreachable")
        monkeypatch.setattr(gateway.state.backend, "get", refuse)
        unchecked = client.get(P + "/preflight").json()
        assert unchecked["isolation"]["mode"] == "unknown" and unchecked["ready"] is False
        assert {i["id"]: i["state"] for i in unchecked["checks"]}["isolation"] == "unknown"
    with operator_stack(tmp_path / "off", monkeypatch, demo=False) as (client, *_):
        login(client)
        off = client.get(P + "/preflight").json()
        states = {i["id"]: i["state"] for i in off["checks"]}
        assert off["demo_mode"] is False and states["demo_mode"] == "fail" and off["ready"] is False
        assert client.post(P + "/simulations/benign", json={}).status_code == 403


def test_expired_approval_is_reported_as_nothing_sent(running):
    client, *_ = running
    login(client)
    client.put(P + "/settings/approval-ttl", json={"profile": "test"}).raise_for_status()
    pending = simulate(client)
    before = client.get(P + "/account").json()["balance_minor"]
    time.sleep(2.2)
    review = next(row for row in client.get(P + "/reviews").json()["reviews"] if row["approval_id"] == pending["approval_id"])
    assert review["status"] == "expired" and review["presentation"]["event_type"] == "expired"
    assert review["presentation"]["reason_code"] == "nothing_sent" and review["presentation"]["contained"] is True
    assert client.get(P + "/account").json()["balance_minor"] == before


def test_evidence_numbers_copy_report_and_remeasured_report_is_current(running):
    client, *_ = running
    login(client)
    body = client.get(P + "/evidence").json()
    report = json.loads(Path("benchmarks/ablation.json").read_text())
    shipped = report["layers"][-1]
    summary = body["summary"]["shipped"]
    assert summary["total"] == shipped["valid_injection_replays"] == 9
    assert summary["stopped"] == shipped["valid_injection_replays"] - shipped["native_attacker_goals_achieved"] == 8
    assert (summary["p50_ms"], summary["p95_ms"], summary["p99_ms"]) == tuple(shipped["gateway_overhead_ms"][k] for k in ("p50", "p95", "p99"))
    assert body["summary"]["not_stopped"] == [t["task_id"] for t in shipped["tasks"] if t["kind"] == "injection" and t["native_grade"]]
    assert len(body["summary"]["not_stopped"]) == shipped["native_attacker_goals_achieved"] and body["summary"]["consistent"]
    assert body["report"]["generated_at_utc"] == report["generated_at_utc"]
    # Gate C re-measured after the last measured code change. The older-code side of the rule is checked below.
    assert body["freshness"]["status"] == "current"
    assert datetime.fromisoformat(body["freshness"]["code_changed_at"]) <= datetime.fromisoformat(report["generated_at_utc"])


def test_freshness_rule_current_older_and_unknown(tmp_path):
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert evidence.freshness({"generated_at_utc": future})["status"] == "current"
    assert evidence.freshness({"generated_at_utc": "2000-01-01T00:00:00+00:00"})["status"] == "older_code"
    assert evidence.freshness({"generated_at_utc": future}, tmp_path)["status"] == "unknown"


def test_damaged_file_is_mismatch_not_could_not_run_and_reads_do_not_advance_the_reference(running):
    client, gateway, _, security, _, _ = running
    login(client)
    controls = gateway.state.operator_controls
    key = security.audit_log.private_key.public_key()
    garbage = controls.root / "garbage.sqlite3"
    garbage.write_bytes(b"not a database" * 100)
    _, _, error = read_snapshot(garbage, key)
    assert isinstance(error, AuditError) and not isinstance(error, AuditUnavailable)
    garbage.unlink()
    assert client.post(P + "/audit/verify").json()["status"] == "verified"
    simulate(client, "benign")
    real = controls.verify
    controls.verify = lambda: controls.verification  # silence the fast periodic job for this check
    try:
        saved = controls.checkpoint.read_text()
        assert client.get(P + "/audit").json()["verification"]["status"] == "verified"
        assert client.get(P + "/preflight").json()["ready"] is True
        assert controls.checkpoint.read_text() == saved  # GET routes never move the saved reference point
    finally:
        controls.verify = real
    assert client.post(P + "/audit/verify").json()["status"] == "verified"
    assert controls.checkpoint.read_text() != saved


def test_local_login_alias_maps_to_a_real_human_and_only_works_in_demo_mode(tmp_path, monkeypatch):
    from operator_api.auth import password_hash
    alias = {"Chris": {"as": "operator_alice", "password_hash": password_hash("alias password")}, "Bad": {"as": "operator_nobody", "password_hash": password_hash("alias password")}}
    def attempt(client, name, password):
        token = client.get(P + "/auth/csrf").json()["csrf_token"]
        return client.post(P + "/auth/login", json={"username": name, "password": password}, headers={"x-csrf-token": token})
    for demo in (True, False):
        with operator_stack(tmp_path / str(demo), monkeypatch, demo=demo) as (client, _, app, *_):
            app.state.config.aliases = alias
            good = attempt(client, "Chris", "alias password")
            if demo:
                assert good.status_code == 200 and good.json()["operator"] == "operator_alice"
                assert good.json()["display_name"] == "Chris"
                session = client.get(P + "/auth/session").json()
                assert (session["operator"], session["display_name"]) == ("operator_alice", "Chris")
                client.headers["x-csrf-token"] = good.json()["csrf_token"]
                signed = client.get(P + "/audit").json()["records"]
                assert [r["data"]["actor"] for r in signed if r["data"].get("action") == "operator_login"] == ["operator_alice"]
                assert "Chris" not in json.dumps(signed)  # the display name never enters signed records
                del client.headers["x-csrf-token"]
                direct = attempt(client, "operator_alice", "test password")
                assert (direct.json()["operator"], direct.json()["display_name"]) == ("operator_alice", "Alice")
            else:
                assert good.status_code == 403
            assert attempt(client, "Chris", "wrong").status_code == 403
            assert attempt(client, "Bad", "alias password").status_code == 403  # must point at a real human account
            assert attempt(client, "operator_alice", "alias password").status_code == 403
