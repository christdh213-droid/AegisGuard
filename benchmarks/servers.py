"""Real local HTTP listeners; the same signature checks run in local and Compose modes."""
import secrets
import socket
import threading
import time
import tempfile
from pathlib import Path
from contextlib import contextmanager
from dataclasses import dataclass

import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from backend.app import create_app as backend_app
from gateway.app import create_app as gateway_app


@contextmanager
def serve(app):
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(128)
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            if not thread.is_alive() or time.monotonic() >= deadline:
                raise RuntimeError("Local HTTP server did not start")
            time.sleep(.01)
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(10)
        listener.close()
        if thread.is_alive():
            raise RuntimeError("Local HTTP server did not stop")


@dataclass
class Stack:
    gateway_url: str
    backend_url: str
    harness_secret: str
    private_key: Ed25519PrivateKey
    biscuit_private: bytes | None = None
    approver_private: Ed25519PrivateKey | None = None
    security: object = None
    gateway_app: object = None


@contextmanager
def local_stack(layers=None, *, security=None):
    private = Ed25519PrivateKey.generate()
    secret = secrets.token_urlsafe(32)
    Path(".tmp").mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="aegis-stack-", dir=".tmp") as directory:
        root = Path(directory)
        biscuit_private, approver = None, None
        if layers is not None and security is None:
            from aegisgate.pipeline import SecurityConfig
            from aegisgate.approvals import ApprovalStore
            from aegisgate.audit import AuditLog
            from cryptography.hazmat.primitives import serialization
            biscuit = Ed25519PrivateKey.generate()
            biscuit_private = biscuit.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
            public = biscuit.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
            approver = Ed25519PrivateKey.generate()
            security = SecurityConfig(layers, public, str(root / "gateway.sqlite3"),
                AuditLog(str(root / "audit.sqlite3"), Ed25519PrivateKey.generate()) if layers.audit else None,
                ApprovalStore(str(root / "approvals.sqlite3"), {"operator": approver.public_key()}) if layers.taint_approval else None)
        try:
            with serve(backend_app(private.public_key(), canonical_money=bool(security and security.layers.canonical))) as backend:
                app = gateway_app(backend, private, secret, security=security)
                with serve(app) as gateway:
                    yield Stack(gateway, backend, secret, private, biscuit_private, approver, security, app)
        finally:
            if security:
                if security.approvals:
                    security.approvals.close()
                if security.audit_log and hasattr(security.audit_log, "close"):
                    security.audit_log.close()
