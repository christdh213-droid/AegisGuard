"""Transport authentication only; this is not an agent authorization policy."""
import base64
import hashlib
import json
import sqlite3
import threading
import time
import uuid

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey


def envelope_bytes(method: str, path: str, body: bytes, timestamp: str, nonce: str) -> bytes:
    return json.dumps([method.upper(), path, hashlib.sha256(body).hexdigest(), timestamp, nonce],
                      separators=(",", ":"), ensure_ascii=True).encode("ascii")


def sign_request(key: Ed25519PrivateKey, method: str, path: str, body: bytes,
                 *, timestamp: str | None = None, nonce: str | None = None) -> dict[str, str]:
    stamp = timestamp if timestamp is not None else str(time.time_ns() // 1_000_000)
    nonce = nonce if nonce is not None else uuid.uuid4().hex
    signature = key.sign(envelope_bytes(method, path, body, stamp, nonce))
    return {"x-aegis-timestamp": stamp, "x-aegis-nonce": nonce,
            "x-aegis-signature": base64.b64encode(signature).decode("ascii")}


class EnvelopeVerifier:
    def __init__(self, key: Ed25519PublicKey, skew_seconds: float = 30, max_nonces: int = 100000,
                 nonce_database: str = ":memory:"):
        self.key, self.skew_seconds, self.max_nonces = key, skew_seconds, max_nonces
        self._lock = threading.Lock()
        self._db = sqlite3.connect(nonce_database, check_same_thread=False, isolation_level=None, timeout=10)
        self._db.execute("CREATE TABLE IF NOT EXISTS nonces (nonce TEXT PRIMARY KEY, expiry REAL NOT NULL)")

    def verify(self, method: str, path: str, body: bytes, headers, *, now: float | None = None) -> None:
        now = time.time() if now is None else now
        try:
            stamp, nonce = headers["x-aegis-timestamp"], headers["x-aegis-nonce"]
            if not stamp.isascii() or not stamp.isdecimal() or len(stamp) > 16:
                raise ValueError("timestamp")
            timestamp = int(stamp) / 1000
            if abs(now - timestamp) > self.skew_seconds or not 16 <= len(nonce) <= 128:
                raise ValueError("freshness")
            signature = base64.b64decode(headers["x-aegis-signature"], validate=True)
            self.key.verify(signature, envelope_bytes(method, path, body, stamp, nonce))
        except (KeyError, ValueError, InvalidSignature, TypeError, UnicodeError) as exc:
            raise ValueError("Forbidden") from exc
        with self._lock:
            try:
                # A unique row and transaction protect against both threads and processes.
                self._db.execute("BEGIN IMMEDIATE")
                self._db.execute("DELETE FROM nonces WHERE expiry < ?", (now,))
                if self._db.execute("SELECT count(*) FROM nonces").fetchone()[0] >= self.max_nonces:
                    raise ValueError("Forbidden")
                self._db.execute("INSERT INTO nonces VALUES (?, ?)", (nonce, timestamp + self.skew_seconds))
                self._db.execute("COMMIT")
            except (sqlite3.Error, ValueError) as exc:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise ValueError("Forbidden") from exc
