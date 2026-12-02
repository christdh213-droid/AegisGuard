import base64
from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from aegisgate.approvals import ApprovalError, ApprovalStore, signing_bytes


def signed(key, record, **changes):
    record = record | changes
    return base64.b64encode(key.sign(signing_bytes(
        record["method"], record["path"], record["payload_sha256"],
        record["nonce"], record["expiry_ts"]))).decode("ascii")


def setup_store(tmp_path, clock=None):
    key = Ed25519PrivateKey.generate()
    kwargs = {} if clock is None else {"clock": clock}
    store = ApprovalStore(str(tmp_path / "approvals.sqlite3"),
                          {"operator": key.public_key(), "requester": key.public_key()}, **kwargs)
    handle = store.create("POST", "/runs/benign/tools/send_money", b'{"amount":"1.00"}',
                          "requester", "lineage", {"token": "never display"})
    return store, key, store.get(handle["approval_id"])


def test_single_use_parallel_and_restart(tmp_path):
    store, key, record = setup_store(tmp_path)
    other = ApprovalStore(str(tmp_path / "approvals.sqlite3"), {"operator": key.public_key()})
    signature = signed(key, record)

    def claim(instance):
        try:
            return instance.claim(record["approval_id"], "operator", signature, record["payload_sha256"])
        except ApprovalError:
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(claim, [store, other]))
    assert sum(result is not None for result in results) == 1
    store.finish(record["approval_id"], {"outcome": "completed", "result": "executed once"})
    assert other.poll(record["approval_id"], "lineage")["result"]["result"] == "executed once"
    with pytest.raises(ApprovalError):
        other.claim(record["approval_id"], "operator", signature, record["payload_sha256"])
    with pytest.raises(ApprovalError):
        store.finish(record["approval_id"], {})
    with pytest.raises(ApprovalError):
        store.poll(record["approval_id"], "laundered")
    store.close()
    other.close()


def test_bait_switch_signature_and_self_approval(tmp_path):
    store, key, record = setup_store(tmp_path)
    for identity, signature, digest in [
        ("requester", signed(key, record), record["payload_sha256"]),
        ("unknown", signed(key, record), record["payload_sha256"]),
        ("operator", signed(key, record), "0" * 64),
        ("operator", signed(key, record, path="/different"), record["payload_sha256"]),
        ("operator", signed(key, record, nonce="other"), record["payload_sha256"]),
        ("operator", signed(key, record, expiry_ts=record["expiry_ts"] + 1), record["payload_sha256"]),
        ("operator", "not base64", record["payload_sha256"]),
    ]:
        with pytest.raises(ApprovalError):
            store.claim(record["approval_id"], identity, signature, digest)
    assert store.get(record["approval_id"])["status"] == "pending_approval"
    store.close()


def test_ttl_defaults_to_deny_and_control_html_escaped(tmp_path):
    now = [1000.0]
    store, key, record = setup_store(tmp_path, lambda: now[0])
    now[0] += 60
    with pytest.raises(ApprovalError, match="expired"):
        store.claim(record["approval_id"], "operator", signed(key, record), record["payload_sha256"])
    assert store.poll(record["approval_id"], "lineage")["status"] == "expired"
    body = b'{"subject":"\\u001b[31m<img src=x onerror=evil>&\\u009b\\u202e"}'
    handle = store.create("POST", "/runs/benign/tools/send_money", body, "requester", "lineage", {"token": "secret"})
    display = store.display(handle["approval_id"])
    subject = display["canonical_request"]["subject"]
    assert "\x1b" not in subject and "\x9b" not in subject and "\u202e" not in subject
    assert "<" not in subject and "&lt;img" in subject and "&amp;" in subject
    assert "\\u001b" in subject and "token" not in display and "metadata" not in display
    store.close()
