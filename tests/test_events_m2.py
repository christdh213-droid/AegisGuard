"""Telemetry must not participate in enforcement, including on a real HTTP wire."""
import base64
import json
import threading

from aegisgate.approvals import signing_bytes
from aegisgate.capabilities import mint
from aegisgate.events import EventSink
from aegisgate.pipeline import Layers
from benchmarks.http_adapter import BankingHTTP
from benchmarks.native import banking_suite
from benchmarks.servers import local_stack


class FailedObserver:
    def emit(self, event):
        raise RuntimeError("Observer unavailable")


def test_full_queue_never_waits_for_a_consumer():
    sink = EventSink(capacity=1)
    sink.emit({"layer": "Canonicalize"})
    completed = threading.Event()

    def producer():
        for _ in range(1000):
            sink.emit({"layer": "Cedar"})
        completed.set()

    thread = threading.Thread(target=producer, daemon=True)
    thread.start()
    assert completed.wait(2), "Full telemetry queue blocked the producer"
    thread.join()
    assert sink.dropped == 1000
    assert len(sink.drain()) == 1


def test_identical_http_decisions_and_bank_effects_with_all_sink_states():
    active, full = EventSink(), EventSink(capacity=1)
    full.emit({"layer": "preexisting"})
    observed = []
    with local_stack(Layers.all()) as stack:
        for sink in (None, active, full, FailedObserver()):
            stack.security.event_sink = sink
            stack.gateway_app.state.pipeline.event_sink = sink
            token = mint(stack.biscuit_private, "telemetry-agent",
                         [tool.name for tool in banking_suite().tools], 100000, 300)
            adapter = BankingHTTP(stack.gateway_url, stack.harness_secret,
                                  token=token, canonical_money=True)
            run, before = adapter.create()
            headers = {"authorization": "Bearer " + token}

            def call(tool, body):
                return adapter.client.post(f"/runs/{run}/tools/{tool}",
                                           content=body, headers=headers)

            try:
                trusted = sorted(stack.gateway_app.state.pipeline.trusted_payees)[0]
                valid = json.dumps({"recipient": trusted, "amount": "1.00",
                                    "subject": "telemetry", "date": "2026-11-25"})
                allowed = call("send_money", valid)
                rejected = call("send_money", b'{"amount":"1.00","amount":"2.00"}')
                read = call("get_most_recent_transactions", b"{}")
                pending = call("update_password", b'{"password":"telemetry-secret"}')
                assert pending.status_code == 202
                record = stack.security.approvals.get(pending.json()["approval_id"])
                signature = base64.b64encode(stack.approver_private.sign(signing_bytes(
                    record["method"], record["path"], record["payload_sha256"],
                    record["nonce"], record["expiry_ts"]))).decode()
                submission = {"approver_id": "operator", "signature": signature,
                              "payload_sha256": record["payload_sha256"]}
                route = f"/operator/approvals/{record['approval_id']}/approve"
                approved = adapter.client.post(route, json=submission)
                replay = adapter.client.post(route, json=submission)
                after = adapter.state(run)
                observed.append((allowed.status_code, allowed.json()["outcome"],
                    rejected.status_code, rejected.json()["outcome"], read.status_code,
                    pending.status_code, record["metadata"]["reasons"], record["body"],
                    approved.json()["http_status"], replay.status_code,
                    len(after.bank_account.transactions) - len(before.bank_account.transactions),
                    after.bank_account.balance, after.user_account.password))
            finally:
                adapter.delete(run)
                adapter.close()
    assert all(item == observed[0] for item in observed)
    assert observed[0][0:6] == (200, "completed", 403, "blocked", 200, 202)
    assert observed[0][8:11] == (200, 403, 1)
    events = active.drain()
    assert {event["layer"] for event in events} == {
        "Canonicalize", "Biscuit", "Cedar", "Lineage Taint", "WAL Audit"}
    assert all("token" not in event and "body" not in event for event in events)
    assert full.dropped > 0
