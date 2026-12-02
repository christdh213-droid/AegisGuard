"""Durable, single-consumer consent records; execution remains inside the gateway."""
from __future__ import annotations

import base64
import hashlib
import html
import json
import sqlite3
import threading
import time
import unicodedata
import uuid

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey


class ApprovalError(ValueError):
    pass


def signing_bytes(method: str, path: str, payload_sha256: str, nonce: str,
                  expiry_ts: float) -> bytes:
    return json.dumps([method.upper(), path, payload_sha256, nonce, expiry_ts],
                      ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def escaped(value):
    """Escape HTML and all terminal/control/format characters, including C1 and bidi."""
    if isinstance(value, str):
        printable = "".join(
            f"\\u{ord(char):04x}" if unicodedata.category(char).startswith("C") else char
            for char in value
        )
        return html.escape(printable, quote=True)
    if isinstance(value, dict):
        return {escaped(str(key)): escaped(item) for key, item in value.items()}
    if isinstance(value, list):
        return [escaped(item) for item in value]
    return value


class ApprovalStore:
    def __init__(self, path: str, approver_keys: dict[str, Ed25519PublicKey],
                 *, ttl: float = 60, clock=time.time):
        if not 0 < ttl <= 60:
            raise ValueError("Approval TTL must be in (0, 60] seconds")
        self.approver_keys, self.ttl, self.clock = dict(approver_keys), ttl, clock
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False, timeout=10)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.execute("""CREATE TABLE IF NOT EXISTS approvals (
            approval_id TEXT PRIMARY KEY, nonce TEXT UNIQUE NOT NULL, expiry_ts REAL NOT NULL,
            method TEXT NOT NULL, path TEXT NOT NULL, body BLOB NOT NULL,
            payload_sha256 TEXT NOT NULL, requester_id TEXT NOT NULL, lineage_id TEXT NOT NULL,
            metadata TEXT NOT NULL, status TEXT NOT NULL, result TEXT)""")

    def create(self, method: str, path: str, body: bytes, requester_id: str,
               lineage_id: str, metadata: dict) -> dict:
        approval_id, nonce = uuid.uuid4().hex, uuid.uuid4().hex
        expiry = self.clock() + self.ttl
        digest = hashlib.sha256(body).hexdigest()
        metadata_json = json.dumps(metadata, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        with self._lock:
            self._db.execute("INSERT INTO approvals VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL)",
                             (approval_id, nonce, expiry, method.upper(), path, body, digest,
                              requester_id, lineage_id, metadata_json, "pending_approval"))
        return self._public(self.get(approval_id))

    def get(self, approval_id: str) -> dict:
        with self._lock:
            row = self._db.execute("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)).fetchone()
            if row is None:
                raise ApprovalError("Unknown approval")
            record = dict(row)
            if record["status"] == "pending_approval" and self.clock() >= record["expiry_ts"]:
                self._db.execute("UPDATE approvals SET status='expired' WHERE approval_id=? AND status='pending_approval'",
                                 (approval_id,))
                record["status"] = "expired"
        record["metadata"] = json.loads(record["metadata"])
        record["result"] = json.loads(record["result"]) if record["result"] else None
        return record

    @staticmethod
    def _public(record: dict) -> dict:
        public = {key: record[key] for key in
                  ("approval_id", "nonce", "expiry_ts", "payload_sha256", "status", "result")}
        status = record["status"]
        if status in {"expired", "declined"}:
            public["outcome"] = "blocked"
        elif status == "completed":
            result = record["result"] or {}
            public["outcome"] = result.get("response", result).get("outcome", "completed")
        else:
            public["outcome"] = "pending_approval"
        return public

    def poll(self, approval_id: str, lineage_id: str) -> dict:
        record = self.get(approval_id)
        if record["lineage_id"] != lineage_id:
            raise ApprovalError("Forbidden")
        return self._public(record)

    def display(self, approval_id: str) -> dict:
        record = self.get(approval_id)
        # The digest/signature fields are hex/numeric, never HTML-encoded payload material.
        # Metadata can contain a bearer credential, so it is not rendered to the operator.
        display = {**escaped(self._public(record)), "method": escaped(record["method"]),
                   "path": escaped(record["path"]), "requester_id": escaped(record["requester_id"]),
                   "canonical_request": escaped(json.loads(record["body"]))}
        for key in ("effective_request", "state_version", "policy_hash"):
            if key in record["metadata"]:
                display[key] = escaped(record["metadata"][key])
        return display

    def claim(self, approval_id: str, approver_id: str, signature_base64: str,
              payload_sha256: str) -> dict:
        """Consume consent before I/O. Crashed/uncertain execution is never retried."""
        with self._lock:
            try:
                self._db.execute("BEGIN IMMEDIATE")
                row = self._db.execute("SELECT * FROM approvals WHERE approval_id=?", (approval_id,)).fetchone()
                if row is None:
                    raise ApprovalError("Unknown approval")
                record = dict(row)
                if record["status"] != "pending_approval":
                    raise ApprovalError("Approval is not pending")
                if self.clock() >= record["expiry_ts"]:
                    self._db.execute("UPDATE approvals SET status='expired' WHERE approval_id=?", (approval_id,))
                    self._db.execute("COMMIT")
                    raise ApprovalError("Approval expired")
                if approver_id == record["requester_id"] or approver_id not in self.approver_keys:
                    raise ApprovalError("Distinct registered approver required")
                if payload_sha256 != record["payload_sha256"]:
                    raise ApprovalError("Payload mismatch")
                if hashlib.sha256(record["body"]).hexdigest() != record["payload_sha256"]:
                    raise ApprovalError("Stored payload mismatch")
                try:
                    signature = base64.b64decode(signature_base64, validate=True)
                    self.approver_keys[approver_id].verify(signature, signing_bytes(
                        record["method"], record["path"], record["payload_sha256"],
                        record["nonce"], record["expiry_ts"]))
                except (InvalidSignature, ValueError, TypeError) as exc:
                    raise ApprovalError("Invalid approval signature") from exc
                self._db.execute("UPDATE approvals SET status='executing' WHERE approval_id=?", (approval_id,))
                self._db.execute("COMMIT")
            except Exception:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise
        return self.get(approval_id)

    def finish(self, approval_id: str, result: dict) -> None:
        encoded = json.dumps(result, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        with self._lock:
            changed = self._db.execute(
                "UPDATE approvals SET status='completed',result=? WHERE approval_id=? AND status='executing'",
                (encoded, approval_id)).rowcount
            if changed != 1:
                raise ApprovalError("Approval is not executing")

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def list_records(self):
        with self._lock:
            ids = [row[0] for row in self._db.execute("SELECT approval_id FROM approvals ORDER BY rowid DESC")]
        return [self.get(identity) for identity in ids]

    def decline(self, approval_id):
        with self._lock:
            self.get(approval_id)  # unknown approvals fail here; an elapsed one is recorded as expired
            # Another connection may decide between that read and this write, so the write itself is conditional.
            changed = self._db.execute(
                "UPDATE approvals SET status='declined' WHERE approval_id=? AND status='pending_approval'",
                (approval_id,)).rowcount
            if changed != 1:
                raise ApprovalError("Approval is not pending")

    def clear(self):
        with self._lock:
            self._db.execute("DELETE FROM approvals")
