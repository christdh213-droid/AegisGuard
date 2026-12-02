"""Exercise the shipped verifier process, including external tail checkpoints."""
import sqlite3
import subprocess
import sys

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from aegisgate.audit import AuditLog


def test_verifier_cli_row_and_tail_tampering(tmp_path):
    key = Ed25519PrivateKey.generate()
    key_file = tmp_path / "public.hex"
    key_file.write_text(key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex())
    path = tmp_path / "audit.sqlite3"
    audit = AuditLog(path, key)
    audit.append("intent", {"payload_sha256": "0" * 64})
    head = audit.append("outcome", {"result": "completed"})
    external = tmp_path / "external-checkpoint.txt"
    external.write_text(head)

    def run(expected=None):
        args = [sys.executable, "-m", "cli.verify_audit", str(path), "--public-key-file", str(key_file)]
        if expected is not None:
            args.extend(["--expected-head", expected])
        return subprocess.run(args, capture_output=True, text=True, timeout=20)

    original = run(external.read_text())
    assert original.returncode == 0 and original.stdout.strip() == head
    with sqlite3.connect(path) as db:
        db.execute("DELETE FROM audit WHERE sequence=2")
    # A valid prefix is internally consistent: the independent checkpoint is essential.
    assert run().returncode == 0
    deleted_tail = run(external.read_text())
    assert deleted_tail.returncode == 1 and "checkpoint" in deleted_tail.stderr
    with sqlite3.connect(path) as db:
        db.execute("UPDATE audit SET data='{}' WHERE sequence=1")
    edited_row = run()
    assert edited_row.returncode == 1 and "verification failed" in edited_row.stderr
