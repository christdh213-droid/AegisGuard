"""Durable, signed, append-only audit chain with external checkpoint support."""
import hashlib
import json
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import threading
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from .canonical import canonicalize

EMPTY_HEAD = "0" * 64

class AuditError(ValueError):
    pass

def _key(value, cls):
    if isinstance(value, cls):
        return value
    if isinstance(value, str):
        value = bytes.fromhex(value.strip())
    return cls.from_private_bytes(value) if cls is Ed25519PrivateKey else cls.from_public_bytes(value)

def _canonical(value):
    return canonicalize(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"))[1]

def _digest(sequence, previous_hash, kind, payload_sha256, data):
    return hashlib.sha256(_canonical({"sequence": sequence, "previous_hash": previous_hash,
                                     "kind": kind, "payload_sha256": payload_sha256,
                                     "data": data})).hexdigest()

@contextmanager
def _connection(path, readonly=False):
    if readonly:
        connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=30)
    else:
        connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            yield connection
    finally:
        connection.close()

def _verify_rows(connection, public_key):
    previous = EMPTY_HEAD
    try:
        columns = [row[1] for row in connection.execute("PRAGMA table_info(audit)")]
        if columns != ["sequence", "previous_hash", "kind", "payload_sha256", "data", "record_hash", "signature"]:
            raise AuditError("invalid audit schema")
        for sequence, row in enumerate(connection.execute("SELECT * FROM audit ORDER BY sequence"), 1):
            if row["sequence"] != sequence or row["previous_hash"] != previous:
                raise AuditError("broken audit sequence or chain")
            data, serialized = canonicalize(row["data"].encode("utf-8"))
            if serialized.decode("utf-8") != row["data"]:
                raise AuditError("noncanonical audit data")
            payload = hashlib.sha256(serialized).hexdigest()
            if payload != row["payload_sha256"] or not isinstance(row["kind"], str) or not row["kind"]:
                raise AuditError("invalid audit payload")
            digest = _digest(sequence, previous, row["kind"], payload, data)
            if digest != row["record_hash"]:
                raise AuditError("audit hash mismatch")
            public_key.verify(bytes(row["signature"]), bytes.fromhex(digest))
            previous = digest
        return previous
    except AuditError:
        raise
    except Exception as exc:
        raise AuditError("audit verification failed") from exc

class AuditLog:
    def __init__(self, path, private_key):
        self.path = Path(path)
        self.private_key = _key(private_key, Ed25519PrivateKey)
        self._lock = threading.RLock()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _connection(self.path) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.execute("PRAGMA synchronous=FULL")
            connection.execute("CREATE TABLE IF NOT EXISTS audit (sequence INTEGER PRIMARY KEY, previous_hash TEXT NOT NULL, kind TEXT NOT NULL, payload_sha256 TEXT NOT NULL, data TEXT NOT NULL, record_hash TEXT NOT NULL, signature BLOB NOT NULL)")
            _verify_rows(connection, self.private_key.public_key())

    def append(self, kind, data):
        if not isinstance(kind, str) or not kind or not isinstance(data, dict):
            raise AuditError("audit requires a kind and object data")
        try:
            serialized = _canonical(data)
            payload = hashlib.sha256(serialized).hexdigest()
            # Reparse once: bind the exact stable snapshot even if caller mutates data.
            snapshot = json.loads(serialized)
            with self._lock, _connection(self.path) as connection:
                connection.execute("PRAGMA synchronous=FULL")
                connection.execute("BEGIN IMMEDIATE")
                previous = _verify_rows(connection, self.private_key.public_key())
                sequence = connection.execute("SELECT count(*) FROM audit").fetchone()[0] + 1
                digest = _digest(sequence, previous, kind, payload, snapshot)
                signature = self.private_key.sign(bytes.fromhex(digest))
                connection.execute("INSERT INTO audit VALUES (?,?,?,?,?,?,?)", (sequence, previous, kind, payload, serialized.decode("utf-8"), digest, signature))
                connection.commit()
                return digest
        except AuditError:
            raise
        except Exception as exc:
            raise AuditError("cannot append audit record") from exc

    def head(self):
        return verify(self.path, self.private_key.public_key())

def verify(path, public_key, expected_head=None):
    try:
        with _connection(path, readonly=True) as connection:
            connection.execute("BEGIN")
            head = _verify_rows(connection, _key(public_key, Ed25519PublicKey))
        if expected_head is not None and head != expected_head:
            raise AuditError("audit checkpoint mismatch")
        return head
    except AuditError:
        raise
    except Exception as exc:
        raise AuditError("audit verification failed") from exc


class AuditUnavailable(Exception):
    """The ledger could not be read, so no verdict exists. Never a tamper verdict."""


def read_snapshot(path, public_key, *, timeout=5):
    """Read every row and verify the chain inside ONE read transaction.

    Returns ``(rows, head, error)``. ``error`` is ``None`` when the chain verified,
    an ``AuditError`` when readable records fail verification (a mismatch), and
    ``AuditUnavailable`` when the database could not be read at all.
    """
    try:
        connection = sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=timeout)
    except (sqlite3.Error, OSError) as exc:
        return [], None, AuditUnavailable(str(exc))
    # Only lock/open failures mean "could not run". A readable-but-damaged file is a mismatch.
    def classify(exc):
        if isinstance(exc, (sqlite3.OperationalError, OSError)):
            return AuditUnavailable(str(exc))
        return AuditError("audit verification failed: " + str(exc))
    connection.row_factory = sqlite3.Row
    try:
        connection.execute("BEGIN")
        rows = []
        for row in connection.execute("SELECT * FROM audit ORDER BY sequence"):
            try:
                data = json.loads(row["data"])
            except (TypeError, ValueError):
                data = {}
            rows.append({"sequence": row["sequence"], "previous_hash": row["previous_hash"], "kind": row["kind"],
                         "payload_sha256": row["payload_sha256"], "data": data if isinstance(data, dict) else {},
                         "record_hash": row["record_hash"], "signature": bytes(row["signature"]).hex()})
        try:
            head = _verify_rows(connection, _key(public_key, Ed25519PublicKey))
        except AuditError as exc:
            if isinstance(exc.__cause__, sqlite3.Error):
                return rows, None, classify(exc.__cause__)
            return rows, None, exc
        return rows, head, None
    except (sqlite3.Error, OSError) as exc:
        return [], None, classify(exc)
    finally:
        connection.close()
