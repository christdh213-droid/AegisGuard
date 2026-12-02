import json
import subprocess
import sys
from pathlib import Path

import yaml
from fastapi.testclient import TestClient


def test_compose_isolation_secrets_and_policy_image_static():
    compose = yaml.safe_load(Path("docker-compose.yml").read_text())
    backend, gateway = compose["services"]["backend"], compose["services"]["gateway"]
    assert "ports" not in backend
    assert backend["networks"] == ["bank_internal"]
    assert compose["networks"]["bank_internal"]["internal"] is True
    assert backend["secrets"] == ["backend_public"]
    assert set(gateway["secrets"]) == {"gateway_private", "harness_secret", "biscuit_public", "audit_private", "approver_keys"}
    assert all("biscuit-private" not in str(secret) and "operator-private" not in str(secret) for secret in compose["secrets"].values())
    assert "gateway_state:/data" in gateway["volumes"]
    assert gateway["command"][-2:] == backend["command"][-2:] == ["--workers", "1"]
    assert "COPY policies ./policies" in Path("Dockerfile").read_text()


def test_key_generation_upgrade_idempotence_and_secure_default_factory(tmp_path, monkeypatch):
    directory = tmp_path / "secrets"
    command = [sys.executable, "scripts/generate_keys.py", "--directory", str(directory)]
    subprocess.run(command, check=True, capture_output=True)
    original = {path.name: path.read_bytes() for path in directory.iterdir()}
    subprocess.run(command, check=True, capture_output=True)
    assert original == {path.name: path.read_bytes() for path in directory.iterdir()}
    assert json.loads((directory / "approver-keys.json").read_text())["operator"] == (directory / "operator-public.key").read_text().strip()
    files = {"AEGIS_GATEWAY_PRIVATE_KEY_FILE": "gateway-private.key", "AEGIS_HARNESS_SECRET_FILE": "harness-secret.key",
             "AEGIS_BISCUIT_PUBLIC_KEY_FILE": "biscuit-public.key", "AEGIS_AUDIT_PRIVATE_KEY_FILE": "audit-private.key",
             "AEGIS_APPROVER_KEYS_FILE": "approver-keys.json", "AEGIS_GATEWAY_STATE_DATABASE": "state.sqlite3",
             "AEGIS_APPROVAL_DATABASE": "approvals.sqlite3", "AEGIS_AUDIT_DATABASE": "audit.sqlite3"}
    for name, file in files.items():
        monkeypatch.setenv(name, str(directory/file))
    monkeypatch.setenv("AEGIS_BACKEND_URL", "http://127.0.0.1:1")
    for name in ("LAYER_CANONICAL", "LAYER_BISCUIT", "LAYER_CEDAR", "LAYER_TAINT_APPROVAL", "LAYER_AUDIT"):
        monkeypatch.delenv(name, raising=False)
    from gateway.app import from_env
    app = from_env()
    assert all(vars(app.state.pipeline.layers).values())
    with TestClient(app):
        pass
    # Environment factory owns consent stores outside Pipeline; close test handle.
    # Production keeps them for its process lifetime.
