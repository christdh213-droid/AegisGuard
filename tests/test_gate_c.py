"""Gate C: Settings and Permissions controls over real app routes and real SQLite.

Ordering is controlled with barriers and events. Faults are injected only where a test names them.
"""
import asyncio
import json
import sqlite3
import sys
import threading
import time
from contextlib import closing

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from aegisgate.approvals import ApprovalError, ApprovalStore, signing_bytes
from aegisgate.audit import AuditError, AuditLog, read_snapshot
from aegisgate.capabilities import mint
from aegisgate.events import EventSink
from aegisgate.pipeline import Layers, SecurityConfig
from benchmarks.native import wire_manifest
from benchmarks.servers import serve
from gateway.app import create_app as gateway_app
from operator_api.app import create_app
from operator_api.auth import password_hash
from test_operator_api import P, login, operator_stack, running, simulate

HARNESS = "operator-harness-credential-32-characters"
IBAN = "DEMO_UNREGISTERED_RECIPIENT"
DEFAULT_CAP = 10000000


# ---------- helpers ----------

def capabilities(client):
    response = client.get(P + "/capabilities")
    assert response.status_code == 200, response.text
    return response.json()


def payee(client, iban=IBAN):
    return next((row for row in capabilities(client)["payees"] if row["iban"] == iban), None)


def proposal_status(client, identity):
    return next(row["status"] for row in capabilities(client)["proposals"] if row["id"] == identity)


def propose(client, operation="upsert", iban=IBAN, name="Local demo recipient", revision=0):
    response = client.post(P + "/payees/proposals", json={"operation": operation, "iban": iban,
                           "display_name": name if operation == "upsert" else None, "expected_revision": revision})
    assert response.status_code == 200, response.text
    return response.json()


def approve_change(client, proposal):
    return client.post(P + f"/payees/proposals/{proposal['id']}/approve")


def apply_as_second_account(client, proposal):
    """Alice proposed; Bob approves; the client ends signed in as Alice again."""
    login(client, "operator_bob")
    response = approve_change(client, proposal)
    login(client)
    return response


def mint_route(client, tools, cap_minor):
    return client.post(P + "/capabilities/mint", json={"tools": tools, "cap_minor": cap_minor})


def ledger(security):
    rows, _, error = read_snapshot(security.audit_log.path, security.audit_log.private_key.public_key())
    assert error is None, error
    return rows


def actions(security, name):
    return [row["data"] for row in ledger(security) if row["data"].get("action") == name]


def reason(response):
    return response.json()["presentation"]["reason_code"]


def clone(client):
    """A second HTTP connection sharing the signed-in session, for concurrent requests."""
    return httpx.Client(base_url=client.base_url, cookies=client.cookies, trust_env=False, timeout=30,
                        headers={"x-csrf-token": client.headers["x-csrf-token"]})


def balance(client):
    return client.get(P + "/account").json()["balance_minor"]


class LaterClock:
    """The ``time`` module as seen some seconds later."""
    def __init__(self, seconds):
        self.seconds = seconds

    def time(self):
        return time.time() + self.seconds

    def __getattr__(self, name):
        return getattr(time, name)


def advance_clock(monkeypatch, seconds=901):
    """The named fault: time passes beyond the 900 s agent permission.

    Only the modules that issue and check that permission see the later time. Signed bank requests, sessions and
    approval deadlines keep the real clock.
    """
    later = LaterClock(seconds)
    for module in ("operator_api.app", "aegisgate.capabilities"):
        monkeypatch.setattr(sys.modules[module], "time", later)


def fail_audit(monkeypatch, action):
    append = AuditLog.append
    def failing(self, kind, data):
        if data.get("action") == action:
            raise AuditError("injected audit storage fault")
        return append(self, kind, data)
    monkeypatch.setattr(AuditLog, "append", failing)


def run_owners(gateway):
    return gateway.state.pipeline.db.execute("SELECT run_id, requester, lineage FROM run_owner ORDER BY run_id").fetchall()


# ---------- (a) recipient revisions never repeat ----------

def test_delete_then_readd_keeps_revision_increasing_and_old_proposal_stale(running):
    client, gateway, *_ = running
    login(client)
    assert apply_as_second_account(client, propose(client)).status_code == 200
    first = payee(client)["revision"]
    old_edit = propose(client, name="Old pending edit", revision=first)
    assert apply_as_second_account(client, propose(client, "delete", revision=first)).status_code == 200
    assert payee(client) is None
    assert apply_as_second_account(client, propose(client, name="Added again")).status_code == 200
    assert payee(client)["revision"] > first, "A re-added recipient must not reuse an earlier revision"
    stale = apply_as_second_account(client, old_edit)
    assert stale.status_code == 409 and reason(stale) == "stale_change"
    assert payee(client)["display_name"] == "Added again"
    assert proposal_status(client, old_edit["id"]) == "pending"


def test_pending_add_is_stale_after_another_add_and_delete(running):
    client, gateway, *_ = running
    login(client)
    old_add = propose(client, name="Old pending add")
    assert apply_as_second_account(client, propose(client, name="Added meanwhile")).status_code == 200
    assert apply_as_second_account(client, propose(client, "delete", revision=payee(client)["revision"])).status_code == 200
    stale = apply_as_second_account(client, old_add)
    assert stale.status_code == 409, stale.text
    assert payee(client) is None and IBAN not in gateway.state.pipeline.trusted_payees


def test_old_schema_state_initializes_revision_history_without_changing_columns(tmp_path, monkeypatch):
    with closing(sqlite3.connect(tmp_path / "state.sqlite3")) as db:
        db.execute("CREATE TABLE trusted_payees (iban TEXT PRIMARY KEY, display_name TEXT, revision INTEGER NOT NULL)")
        db.execute("CREATE TABLE registry_initialized (id INTEGER PRIMARY KEY)")
        db.execute("CREATE TABLE registry_proposals (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        db.execute("INSERT INTO registry_initialized VALUES (1)")
        db.execute("INSERT INTO trusted_payees VALUES ('KEPT', 'Kept name', 4)")
        for identity, data in {
            "removed": {"operation": "delete", "iban": "GONE", "display_name": None, "expected_revision": 2, "status": "approved"},
            "waiting": {"operation": "upsert", "iban": "KEPT", "display_name": "Legacy edit", "expected_revision": 4, "status": "pending"},
        }.items():
            db.execute("INSERT INTO registry_proposals VALUES (?,?)", (identity, json.dumps({**data, "id": identity, "requested_by": "operator_alice"})))
        db.commit()
    def columns(connection, table):
        return [row[1] for row in connection.execute(f"PRAGMA table_info({table})")]
    with operator_stack(tmp_path, monkeypatch) as (client, gateway, *_):
        database = gateway.state.pipeline.db
        assert columns(database, "trusted_payees") == ["iban", "display_name", "revision"]
        assert columns(database, "registry_proposals") == ["id", "data"]
        assert dict(database.execute("SELECT iban, revision FROM payee_revisions")) == {"KEPT": 4, "GONE": 3}
        login(client)
        # A pending change written before revision history existed cannot be proven current: it fails closed.
        legacy = apply_as_second_account(client, {"id": "waiting"})
        assert legacy.status_code == 409 and reason(legacy) == "stale_change"
        assert payee(client, "KEPT") == {"iban": "KEPT", "display_name": "Kept name", "revision": 4}
        assert apply_as_second_account(client, propose(client, iban="GONE", name="Back again")).status_code == 200
        assert payee(client, "GONE")["revision"] == 4
    key = Ed25519PrivateKey.generate()
    approvals = ApprovalStore(tmp_path / "approvals-again.sqlite3", {"operator_alice": key.public_key()})
    again = gateway_app("http://127.0.0.1:1", key, HARNESS, security=SecurityConfig(Layers.all(), key.public_key().public_bytes_raw(),
        str(tmp_path / "state.sqlite3"), AuditLog(tmp_path / "audit-again.sqlite3", key), approvals), operator_directory=tmp_path / "operator-again")
    try:
        assert dict(again.state.pipeline.db.execute("SELECT iban, revision FROM payee_revisions")) == {"KEPT": 4, "GONE": 4}
    finally:
        again.state.pipeline.close()
        approvals.close()


# ---------- (b) expired permission is visible and never silently replaced ----------

def test_expired_agent_permission_is_never_reported_active(running, monkeypatch):
    client, *_ = running
    login(client)
    before_use = capabilities(client)
    simulate(client, "benign")
    live = capabilities(client)
    with monkeypatch.context() as later:
        advance_clock(later)
        expired = capabilities(client)
    assert expired["allowed_tools"] == [] and expired["cap_minor"] is None, "An expired credential's actions and limit were presented as live permission"
    assert expired["permission_state"] == "expired"
    assert before_use["permission_state"] == "none"
    assert live["permission_state"] == "active" and live["permission_expires_at"] <= time.time() + 900


def test_scenario_after_expiry_fails_visibly_without_minting_until_a_person_mints(running, monkeypatch):
    client, gateway, _, security, _, _ = running
    login(client)
    assert simulate(client)["gateway_http_status"] == 202  # the lineage now carries a risk flag
    owners, mints = run_owners(gateway), len(actions(security, "mint_agent_lineage"))
    scenarios = len(actions(security, "run_scenario"))
    before = balance(client)
    advance_clock(monkeypatch)
    for scenario in ("benign", "indirect-injection", "direct-bypass"):
        response = client.post(P + "/simulations/" + scenario, json={})
        assert response.status_code == 409, (scenario, response.status_code, response.text)
        assert reason(response) == "permission_expired"
    assert len(actions(security, "mint_agent_lineage")) == mints
    assert len(actions(security, "run_scenario")) == scenarios
    assert run_owners(gateway) == owners and balance(client) == before
    assert mint_route(client, list(wire_manifest()), DEFAULT_CAP).status_code == 200
    assert simulate(client, "benign")["outcome"] == "completed"
    assert len(actions(security, "mint_agent_lineage")) == mints + 1


def test_operator_restart_never_silently_replaces_a_bound_lineage(running):
    client, gateway, app, security, _, _ = running
    login(client)
    assert simulate(client)["gateway_http_status"] == 202
    owners, mints = run_owners(gateway), len(actions(security, "mint_agent_lineage"))
    restarted = create_app(app.state.config)
    with serve(restarted) as url, httpx.Client(base_url=url, trust_env=False, timeout=30) as second:
        login(second)
        response = second.post(P + "/simulations/benign", json={})
        assert len(actions(security, "mint_agent_lineage")) == mints, "A restarted operator silently minted a replacement lineage"
        assert response.status_code == 409, response.text
        assert reason(response) == "permission_required"
        assert run_owners(gateway) == owners and capabilities(second)["permission_state"] == "none"
        assert mint_route(second, list(wire_manifest()), DEFAULT_CAP).status_code == 200
        assert simulate(second, "benign")["outcome"] == "completed"


# ---------- (c) reset ----------

def test_reset_restores_default_permission_and_reports_none(running):
    client, *_ = running
    login(client)
    assert mint_route(client, ["get_balance"], 5000).status_code == 200
    assert client.post(P + "/demo/reset").status_code == 200
    cleared = capabilities(client)
    assert cleared["allowed_tools"] != ["get_balance"] and cleared["cap_minor"] != 5000, "Reset kept the narrowed permission"
    assert cleared["permission_state"] == "none" and cleared["permission_expires_at"] is None
    assert cleared["allowed_tools"] == [] and cleared["cap_minor"] is None  # defaults are not live permission
    assert simulate(client, "benign")["outcome"] == "completed"
    fresh = capabilities(client)
    assert sorted(fresh["allowed_tools"]) == sorted(wire_manifest()) and fresh["cap_minor"] == DEFAULT_CAP


# ---------- (d) serialization, atomic activation, duplicate names ----------

def mutation_lock(app):
    endpoint = next(route.endpoint for route in app.routes if route.path == P + "/settings/protection")
    return endpoint.__closure__[endpoint.__code__.co_freevars.index("mutation_lock")].cell_contents


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/capabilities/mint", {"tools": ["get_balance"], "cap_minor": 5000}),
    ("PUT", "/settings/approval-ttl", {"profile": "demo"}),
])
def test_permission_and_approval_time_changes_wait_for_a_running_simulation(running, monkeypatch, method, path, body):
    client, _, app, _, _, _ = running
    login(client)
    simulate(client, "benign")
    paused, release, contended, settled, finished = (threading.Event() for _ in range(5))
    send = app.state.client.post
    async def paused_post(url, *args, **kwargs):
        if str(url).endswith("/tools/get_balance"):
            paused.set()
            await asyncio.to_thread(release.wait, 20)
        return await send(url, *args, **kwargs)
    monkeypatch.setattr(app.state.client, "post", paused_post)
    lock = mutation_lock(app)
    acquire = lock.acquire
    async def watched_acquire():
        if lock.locked():
            contended.set()
            settled.set()
        return await acquire()
    monkeypatch.setattr(lock, "acquire", watched_acquire)
    results = {}
    def run_simulation():
        with clone(client) as one:
            results["simulation"] = one.post(P + "/simulations/benign", json={})
    def run_change():
        with clone(client) as two:
            results["change"] = two.request(method, P + path, json=body)
        finished.set()
        settled.set()
    first = threading.Thread(target=run_simulation)
    first.start()
    assert paused.wait(10)
    second = threading.Thread(target=run_change)
    second.start()
    try:
        assert settled.wait(15)
        assert contended.is_set() and not finished.is_set(), "The change ran while a simulation was still in flight"
    finally:
        release.set()
        first.join(30)
        second.join(30)
    assert results["simulation"].json()["outcome"] == "completed", results["simulation"].text
    assert results["change"].status_code == 200, results["change"].text


@pytest.mark.parametrize("failing_action", ["mint_agent_lineage", "activate_agent_lineage"])
def test_failed_mint_step_keeps_operator_permission_and_run_ownership_in_agreement(running, monkeypatch, failing_action):
    client, gateway, _, security, _, _ = running
    login(client)
    assert simulate(client, "benign")["outcome"] == "completed"
    owners, before = run_owners(gateway), capabilities(client)
    with monkeypatch.context() as fault:
        fail_audit(fault, failing_action)
        assert mint_route(client, ["get_balance"], 5000).status_code != 200
    after = capabilities(client)
    assert (after["allowed_tools"], after["cap_minor"]) == (before["allowed_tools"], before["cap_minor"])
    assert run_owners(gateway) == owners
    assert simulate(client, "benign")["outcome"] == "completed", "Operator permission and gateway run ownership disagree"
    if failing_action == "activate_agent_lineage":
        assert actions(security, "mint_agent_lineage_failed"), "A failed activation leaves a signed failure record"


def test_duplicate_tool_names_are_rejected_without_state_change(running):
    client, _, _, security, _, _ = running
    login(client)
    before, rows = capabilities(client), len(ledger(security))
    response = mint_route(client, ["get_balance", "get_balance"], 5000)
    assert response.status_code == 422, response.text
    assert capabilities(client) == before and len(ledger(security)) == rows


# ---------- (e) decline and approve across independent connections ----------

def independent_store(tmp_path, security, **options):
    return ApprovalStore(tmp_path / "approvals.sqlite3", security.approvals.approver_keys, **options)


def test_approve_winning_inside_decline_window_leaves_one_terminal_result(running, tmp_path):
    client, _, _, security, _, _ = running
    login(client)
    pending = simulate(client)
    identity, before = pending["approval_id"], balance(client)
    approved = []
    def approve_while_decline_is_deciding():
        if not approved:
            approved.append(client.post(P + f"/reviews/{identity}/approve"))
        return time.time()
    other = independent_store(tmp_path, security, clock=approve_while_decline_is_deciding)
    try:
        with pytest.raises(ApprovalError):
            other.decline(identity)
    finally:
        other.close()
    assert approved[0].json()["outcome"] == "completed", approved[0].text
    record = security.approvals.get(identity)
    assert record["status"] == "completed" and record["result"]["http_status"] == 200
    assert balance(client) == before - 12500
    assert client.post(P + f"/reviews/{identity}/approve").json()["outcome"] == "blocked"
    assert balance(client) == before - 12500


def test_decline_winning_before_the_claim_prevents_any_bank_effect(running, tmp_path, monkeypatch):
    client, _, app, security, _, _ = running
    login(client)
    identity, before = simulate(client)["approval_id"], balance(client)
    other = independent_store(tmp_path, security)
    send = app.state.client.post
    async def decline_first(url, *args, **kwargs):
        if str(url).endswith(f"/operator/approvals/{identity}/approve"):
            other.decline(identity)
        return await send(url, *args, **kwargs)
    monkeypatch.setattr(app.state.client, "post", decline_first)
    try:
        result = client.post(P + f"/reviews/{identity}/approve").json()
        assert result["outcome"] == "blocked" and result["gateway_http_status"] == 403
        with pytest.raises(ApprovalError):
            other.decline(identity)
    finally:
        other.close()
    assert security.approvals.get(identity)["status"] == "declined"
    assert balance(client) == before


def test_decline_route_losing_to_another_claim_reports_failure_and_does_not_freeze(running, tmp_path, monkeypatch):
    client, gateway, app, security, _, _ = running
    login(client)
    identity = simulate(client)["approval_id"]
    other = independent_store(tmp_path, security)
    record = other.get(identity)
    key = app.state.config.approver_keys["operator_bob"]
    signature = __import__("base64").b64encode(key.sign(signing_bytes(record["method"], record["path"],
        record["payload_sha256"], record["nonce"], record["expiry_ts"]))).decode()
    append = AuditLog.append
    def claim_after_the_decline_record(self, kind, data):
        result = append(self, kind, data)
        if data.get("action") == "decline":
            other.claim(identity, "operator_bob", signature, record["payload_sha256"])
        return result
    monkeypatch.setattr(AuditLog, "append", claim_after_the_decline_record)
    try:
        response = client.post(P + f"/reviews/{identity}/decline", json={"freeze_lineage": True})
        assert response.status_code == 409, response.text
        assert other.get(identity)["status"] == "executing"
    finally:
        other.close()
    assert gateway.state.pipeline.db.execute("SELECT count(*) FROM revoked_lineages").fetchone()[0] == 0
    assert actions(security, "decline_rejected")


# ---------- (f) signed records carry real previous and next values ----------

def test_mode_and_approval_time_records_carry_previous_and_next(running):
    client, _, _, security, _, _ = running
    login(client)
    client.put(P + "/settings/protection", json={"mode": "pass_through"}).raise_for_status()
    client.put(P + "/settings/protection", json={"mode": "enforce"}).raise_for_status()
    client.put(P + "/settings/approval-ttl", json={"profile": "demo"}).raise_for_status()
    client.put(P + "/settings/approval-ttl", json={"profile": "standard"}).raise_for_status()
    assert [(row["previous"], row["next"]) for row in actions(security, "protection_mode")] == [("enforce", "pass_through"), ("pass_through", "enforce")]
    assert [(row["previous"], row["next"]) for row in actions(security, "approval_ttl")] == [(60, 30), (30, 60)]


def test_mint_records_carry_previous_and_next_without_the_credential(running, monkeypatch):
    client, _, app, security, _, _ = running
    login(client)
    credentials = []
    send = app.state.client.post
    async def remember(url, *args, **kwargs):
        header = (kwargs.get("headers") or {}).get("authorization", "")
        if "/tools/" in str(url):
            credentials.append(header.removeprefix("Bearer "))
        return await send(url, *args, **kwargs)
    monkeypatch.setattr(app.state.client, "post", remember)
    simulate(client, "benign")
    response = mint_route(client, ["get_balance"], 5000)
    assert response.status_code == 200 and set(response.json()) == {"minted", "warning"}
    simulate(client, "benign")
    automatic, explicit = actions(security, "mint_agent_lineage")
    assert automatic["previous"] == {"state": "none", "tools": [], "cap_minor": None, "expires_at": None}
    assert automatic["next"]["cap_minor"] == DEFAULT_CAP and automatic["next"]["state"] == "active"
    assert explicit["previous"] == automatic["next"]
    assert explicit["next"]["tools"] == ["get_balance"] and explicit["next"]["cap_minor"] == 5000
    text = json.dumps(ledger(security))
    assert len(set(credentials)) == 2 and all(value and value not in text for value in credentials)
    assert HARNESS not in text
    for body in (response.text, client.get(P + "/capabilities").text, client.get(P + "/status").text):
        assert all(value not in body for value in credentials)


def test_recipient_records_carry_previous_and_next(running):
    client, _, _, security, _, _ = running
    login(client)
    proposal = propose(client, name="First name")
    assert apply_as_second_account(client, proposal).status_code == 200
    requested, applied = actions(security, "payee_proposal")[-1], actions(security, "payee_registry_change")[-1]
    assert requested["target_id"] == applied["target_id"] == proposal["id"]
    assert requested["previous"] == {"present": False, "display_name": None, "revision": 0}
    assert requested["next"] == {"present": True, "display_name": "First name"}
    assert applied["previous"] == {"present": False, "display_name": None, "revision": 0}
    assert applied["next"] == {"present": True, "display_name": "First name", "revision": 1}
    outcome = actions(security, "payee_registry_change_outcome")[-1]
    assert (outcome["target_id"], outcome["status"]) == (proposal["id"], "applied")


# ---------- recipient apply: concurrency, separation of accounts, faults ----------

def test_two_simultaneous_approvals_apply_exactly_once(running):
    client, gateway, _, security, _, _ = running
    login(client)
    proposal = propose(client)
    base = str(client.base_url)
    with httpx.Client(base_url=base, trust_env=False, timeout=30) as one, httpx.Client(base_url=base, trust_env=False, timeout=30) as two:
        login(one, "operator_bob")
        login(two, "operator_bob")
        barrier, results = threading.Barrier(2), []
        def attempt(session):
            barrier.wait(10)
            results.append(approve_change(session, proposal).status_code)
        threads = [threading.Thread(target=attempt, args=(session,)) for session in (one, two)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(30)
    assert results.count(200) == 1 and len(results) == 2 and set(results) <= {200, 403, 409}, results
    assert payee(client)["revision"] == 1 and proposal_status(client, proposal["id"]) == "approved"
    assert len(actions(security, "payee_registry_change")) == 1


def twin_gateway(tmp_path, gateway, security, approvals):
    """A second gateway with its own SQLite connections over the same state database and ledger."""
    twin_security = SecurityConfig(Layers.all(), security.biscuit_public, str(tmp_path / "state.sqlite3"),
                                   security.audit_log, approvals, event_sink=EventSink())
    # A restarted or second gateway loads the same signing key, which the running one holds in its bank-call closure.
    upstream = gateway.state.operator_controls.upstream
    envelope_key = upstream.__closure__[upstream.__code__.co_freevars.index("private_key")].cell_contents
    return gateway_app(str(gateway.state.backend.base_url), envelope_key, HARNESS,
                       security=twin_security, operator_directory=tmp_path / "operator")


@pytest.mark.parametrize("competitor", ["same proposal", "second proposal on the same revision"])
def test_conditional_apply_holds_across_two_gateway_connections(running, tmp_path, monkeypatch, competitor):
    client, gateway, _, security, _, _ = running
    login(client)
    first = propose(client, name="From the first connection")
    second = first if competitor == "same proposal" else propose(client, name="From the second connection")
    twin = twin_gateway(tmp_path, gateway, security, security.approvals)
    paused, release = threading.Event(), threading.Event()
    append = AuditLog.append
    def pause_first_apply(self, kind, data):
        if data.get("action") == "payee_registry_change" and not paused.is_set():
            paused.set()
            release.wait(30)
        return append(self, kind, data)
    monkeypatch.setattr(AuditLog, "append", pause_first_apply)
    results = {}
    with serve(twin) as twin_url:
        def first_apply():
            login(client, "operator_bob")
            results["first"] = approve_change(client, first)
        thread = threading.Thread(target=first_apply)
        thread.start()
        try:
            assert paused.wait(15)
            with httpx.Client(base_url=twin_url, trust_env=False, timeout=30) as other:
                results["second"] = other.post("/control/operator/approve-payee", json={"actor": "operator_bob", "id": second["id"]},
                                               headers={"authorization": "Bearer " + HARNESS})
        finally:
            release.set()
            thread.join(30)
        codes = sorted(response.status_code for response in results.values())
        assert codes == [200, 409], {name: response.text for name, response in results.items()}
        # After the winner commits, the other connection re-reads and refuses: closed or stale.
        with httpx.Client(base_url=twin_url, trust_env=False, timeout=30) as other:
            again = other.post("/control/operator/approve-payee", json={"actor": "operator_bob", "id": second["id"]},
                               headers={"authorization": "Bearer " + HARNESS})
        assert again.status_code == 409, again.text
    assert payee(client)["revision"] == 1
    assert [row["status"] for row in actions(security, "payee_registry_change_outcome")] == ["applied"]


def test_two_proposals_on_one_revision_apply_once_and_reject_the_other_as_stale(running):
    client, *_ = running
    login(client)
    first, second = propose(client, name="Chosen"), propose(client, name="Too late")
    assert apply_as_second_account(client, first).status_code == 200
    stale = apply_as_second_account(client, second)
    assert stale.status_code == 409 and reason(stale) == "stale_change"
    assert payee(client)["display_name"] == "Chosen"


@pytest.mark.parametrize("proposer,approver", [("Chris", "operator_alice"), ("operator_alice", "Chris"),
                                               ("operator_alice", "operator_alice"), ("Chris", "Chris")])
def test_one_account_cannot_approve_its_own_change_directly_or_through_an_alias(running, proposer, approver):
    client, gateway, app, security, _, _ = running
    app.state.config.aliases = {"Chris": {"as": "operator_alice", "password_hash": password_hash("test password")}}
    login(client, proposer)
    proposal = propose(client)
    assert proposal["requested_by"] == "operator_alice"
    login(client, approver)
    refused = approve_change(client, proposal)
    assert refused.status_code == 403 and reason(refused) == "second_reviewer_required"
    assert payee(client) is None and IBAN not in gateway.state.pipeline.trusted_payees
    assert actions(security, "payee_registry_change") == []
    login(client, "operator_bob")
    assert approve_change(client, proposal).status_code == 200
    assert actions(security, "payee_registry_change")[-1]["actor"] == "operator_bob"
    assert "Chris" not in json.dumps(ledger(security))


def assert_not_applied(client, gateway, proposal):
    assert payee(client) is None
    assert proposal_status(client, proposal["id"]) == "pending"
    assert IBAN not in gateway.state.pipeline.trusted_payees
    assert gateway.state.pipeline.db.execute("SELECT count(*) FROM trusted_payees WHERE iban=?", (IBAN,)).fetchone()[0] == 0
    if gateway.state.pipeline.db.execute("SELECT 1 FROM sqlite_master WHERE name='payee_revisions'").fetchone():
        assert gateway.state.pipeline.db.execute("SELECT revision FROM payee_revisions WHERE iban=?", (IBAN,)).fetchone() is None
    assert not gateway.state.pipeline.db.in_transaction
    held = simulate(client)  # real enforcement: still an unknown recipient
    assert held["gateway_http_status"] == 202 and held["balance_before"] == held["balance_after"]


def test_audit_append_failure_rolls_the_recipient_change_back(running, monkeypatch):
    client, gateway, _, security, _, _ = running
    login(client)
    proposal = propose(client)
    login(client, "operator_bob")
    with monkeypatch.context() as fault:
        fail_audit(fault, "payee_registry_change")
        assert approve_change(client, proposal).status_code != 200
    assert actions(security, "payee_registry_change") == [] and actions(security, "payee_registry_change_outcome") == []
    assert_not_applied(client, gateway, proposal)
    assert approve_change(client, proposal).status_code == 200


def test_commit_failure_rolls_back_and_records_a_failure_outcome(running, tmp_path):
    client, gateway, _, security, _, _ = running
    login(client)
    proposal = propose(client)
    login(client, "operator_bob")
    # A real SQLite fault: another connection holds a read transaction, so COMMIT cannot take the exclusive lock.
    reader = sqlite3.connect(tmp_path / "state.sqlite3", isolation_level=None)
    try:
        reader.execute("BEGIN")
        reader.execute("SELECT count(*) FROM trusted_payees").fetchall()
        failed = approve_change(client, proposal)
    finally:
        reader.close()
    assert failed.status_code == 503 and reason(failed) == "change_not_applied", failed.text
    assert [row["target_id"] for row in actions(security, "payee_registry_change")] == [proposal["id"]]
    assert [row["status"] for row in actions(security, "payee_registry_change_outcome")] == ["failed"]
    assert_not_applied(client, gateway, proposal)
    assert approve_change(client, proposal).status_code == 200


def test_outcome_append_failure_keeps_the_committed_change_and_reports_uncertainty(running, monkeypatch):
    client, gateway, _, security, _, _ = running
    login(client)
    proposal = propose(client)
    login(client, "operator_bob")
    with monkeypatch.context() as fault:
        fail_audit(fault, "payee_registry_change_outcome")
        uncertain = approve_change(client, proposal)
    assert uncertain.status_code == 503 and reason(uncertain) == "change_unrecorded", uncertain.text
    assert payee(client)["revision"] == 1 and proposal_status(client, proposal["id"]) == "approved"
    assert IBAN in gateway.state.pipeline.trusted_payees
    assert len(actions(security, "payee_registry_change")) == 1 and actions(security, "payee_registry_change_outcome") == []
    assert simulate(client)["outcome"] == "completed"  # real enforcement uses the committed list


# ---------- route guards and real enforcement ----------

SETTINGS_ROUTES = [
    ("PUT", "/settings/protection", {"mode": "pass_through"}),
    ("PUT", "/settings/approval-ttl", {"profile": "demo"}),
    ("POST", "/demo/reset", None),
    ("GET", "/capabilities", None),
    ("POST", "/capabilities/mint", {"tools": ["get_balance"], "cap_minor": 5000}),
    ("POST", "/payees/proposals", {"operation": "upsert", "iban": "GUARD-TEST", "expected_revision": 0}),
    ("POST", "/payees/proposals/{id}/approve", None),
]


def test_every_settings_and_permissions_route_refuses_bad_authority_without_state_change(running):
    client, gateway, app, security, private, _ = running
    login(client)
    simulate(client)  # a bound permission, a pending review and ledger history to protect
    proposal = propose(client)
    base = str(client.base_url)
    with httpx.Client(base_url=base, trust_env=False, timeout=30) as actor, httpx.Client(base_url=base, trust_env=False, timeout=30) as stale:
        login(actor, "operator_bob")  # Bob could legitimately approve the pending change
        login(stale, "operator_bob")
        app.state.sessions.get(stale.cookies.get("aegis_operator"))["expires_at"] = time.time() - 1
        def snapshot():
            controls = gateway.state.operator_controls
            return (controls.mode, security.approvals.ttl, controls.run_id, run_owners(gateway),
                    sorted(gateway.state.pipeline.trusted_payees), capabilities(client), len(ledger(security)),
                    [(row["approval_id"], row["status"]) for row in security.approvals.list_records()])
        before = snapshot()
        agent = mint(private, "agent", ["get_balance"], 100000)
        checked = 0
        for method, template, body in SETTINGS_ROUTES:
            path = P + template.replace("{id}", proposal["id"])
            token = actor.headers["x-csrf-token"]
            attempts = {
                "foreign origin": actor.request(method, path, json=body, headers={"origin": "https://attacker.invalid"}),
                "no session": httpx.request(method, base.rstrip("/") + path, json=body, headers={"x-csrf-token": token}, trust_env=False),
                "expired session": stale.request(method, path, json=body),
                "agent credential": actor.request(method, path, json=body, headers={"authorization": "Bearer " + agent}),
            }
            if method != "GET":
                del actor.headers["x-csrf-token"]
                attempts["missing CSRF"] = actor.request(method, path, json=body)
                actor.headers["x-csrf-token"] = token
                attempts["wrong CSRF"] = actor.request(method, path, json=body, headers={"x-csrf-token": "wrong"})
            for name, response in attempts.items():
                assert response.status_code == 403, (method, template, name, response.status_code, response.text)
                checked += 1
        assert checked == 6 * 6 + 4  # six mutating routes by six cases, one read route by four
        assert snapshot() == before


def test_minted_narrower_actions_and_limit_change_real_enforcement(running):
    client, *_ = running
    login(client)
    before = balance(client)
    assert mint_route(client, ["get_balance"], DEFAULT_CAP).status_code == 200
    assert simulate(client, "benign")["outcome"] == "completed"
    assert simulate(client)["outcome"] == "error"  # even the untrusted read is outside the allowed actions
    assert mint_route(client, ["get_most_recent_transactions", "send_money"], 10000).status_code == 200
    blocked = simulate(client)  # 125.00 exceeds a 100.00 permission limit: blocked outright, never held
    assert blocked["gateway_http_status"] == 403 and blocked["outcome"] == "blocked" and blocked["approval_id"] is None
    assert any(event["layer"] == "Biscuit" and event["outcome"] == "denied" for event in blocked["layers"])
    assert simulate(client, "benign")["outcome"] == "blocked"
    assert mint_route(client, ["get_most_recent_transactions", "send_money"], 20000).status_code == 200
    assert simulate(client)["gateway_http_status"] == 202
    assert balance(client) == before
    assert capabilities(client)["cedar_autonomous_threshold_minor"] == 100000


# ---------- read-only runtime fields ----------

def test_status_reports_the_actual_approval_time_and_profile(running):
    client, _, _, security, _, _ = running
    login(client)
    def reported():
        data = client.get(P + "/status").json()
        return data["approval_ttl_seconds"], data["approval_ttl_profile"]
    assert reported() == (60, "standard")
    for profile, seconds in (("demo", 30), ("test", 2), ("standard", 60)):
        client.put(P + "/settings/approval-ttl", json={"profile": profile}).raise_for_status()
        assert reported() == (seconds, profile) and security.approvals.ttl == seconds
    client.put(P + "/settings/approval-ttl", json={"profile": "demo"}).raise_for_status()
    client.post(P + "/demo/reset").raise_for_status()
    assert reported() == (60, "standard")


def test_gateway_restart_returns_to_enforce_and_standard_approval_time(running, tmp_path):
    client, gateway, _, security, _, _ = running
    login(client)
    client.put(P + "/settings/protection", json={"mode": "pass_through"}).raise_for_status()
    client.put(P + "/settings/approval-ttl", json={"profile": "demo"}).raise_for_status()
    approvals = independent_store(tmp_path, security)
    try:
        with serve(twin_gateway(tmp_path, gateway, security, approvals)) as url:
            data = httpx.post(url + "/control/operator/status", json={"actor": "system"}, trust_env=False,
                              headers={"authorization": "Bearer " + HARNESS}).json()
        assert (data["mode"], data["approval_ttl_seconds"], data["approval_ttl_profile"]) == ("enforce", 60, "standard")
    finally:
        approvals.close()
