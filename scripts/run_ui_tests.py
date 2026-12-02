"""Run serial UI tests against isolated real services, credentials and SQLite state, then reset."""
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from operator_api.auth import password_hash  # noqa: E402


def prepare_credentials(directory):
    """Fresh keys, passwords and a test alias. Nothing is read from or written to the deployment secrets folder."""
    target = directory / "secrets"
    subprocess.run([sys.executable, "-m", "scripts.generate_operator_keys", "--directory", str(target)],
                   cwd=ROOT, check=True, capture_output=True)
    login = target / "operator-login.local.json"
    credentials = json.loads(login.read_text(encoding="utf-8"))
    credentials["Chris"] = secrets.token_urlsafe(18)
    login.write_text(json.dumps(credentials), encoding="utf-8")
    alias = {"Chris": {"as": "operator_alice", "password_hash": password_hash(credentials["Chris"])}}
    (target / "operator-aliases.json").write_text(json.dumps(alias), encoding="utf-8")
    return target


def stop(process):
    """Stop one process this runner started, together with its children."""
    if process.poll() is None:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
        else:
            process.terminate()
    try:
        process.wait(10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def main():
    os.chdir(ROOT)
    # Inherited deployment settings must never leak into an isolated run.
    env = {name: value for name, value in os.environ.items() if not name.upper().startswith(("AEGIS", "LAYER_"))}
    (ROOT / ".tmp").mkdir(exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="gate-c-ui-", dir=ROOT / ".tmp"))
    for port in (18100, 18101, 18102, 15173):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", port))
    secret_directory = prepare_credentials(directory)
    credentials_file = secret_directory / "operator-login.local.json"
    env.update(AEGISGATE_DEMO_MODE="1", AEGISGATE_TEST_MODE="1",
        AEGIS_BACKEND_URL="http://127.0.0.1:18101", AEGIS_GATEWAY_URL="http://127.0.0.1:18100",
        AEGIS_OPERATOR_URL="http://127.0.0.1:18102", AEGIS_FRONTEND_ORIGIN="http://127.0.0.1:15173",
        AEGIS_E2E_URL="http://127.0.0.1:15173", AEGIS_STRICT_BACKEND="1", AEGIS_UI_RUNNER="1",
        AEGIS_E2E_EVIDENCE=str(ROOT / ".tmp/e2e-evidence"),
        AEGIS_E2E_CREDENTIALS=str(credentials_file),
        AEGIS_OPERATOR_STATE_DIRECTORY=str(directory / "operator-state"),
        AEGIS_OPERATOR_SECRETS=str(secret_directory))
    for name, filename in {"AEGIS_BACKEND_PUBLIC_KEY_FILE": "backend-public.key", "AEGIS_GATEWAY_PRIVATE_KEY_FILE": "gateway-private.key",
        "AEGIS_HARNESS_SECRET_FILE": "harness-secret.key", "AEGIS_BISCUIT_PUBLIC_KEY_FILE": "biscuit-public.key",
        "AEGIS_AUDIT_PRIVATE_KEY_FILE": "audit-private.key", "AEGIS_APPROVER_KEYS_FILE": "approver-keys.json"}.items():
        env[name] = str(secret_directory / filename)
    for name in ("NONCE", "GATEWAY_STATE", "APPROVAL", "AUDIT"):
        env[f"AEGIS_{name}_DATABASE"] = str(directory / (name.lower() + ".sqlite3"))
    for layer in ("CANONICAL", "BISCUIT", "CEDAR", "TAINT_APPROVAL", "AUDIT"):
        env["LAYER_" + layer] = "1"
    processes, logs = [], []
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    def start(name, args, cwd, port):
        log = open(directory / (name + ".log"), "w", encoding="utf-8")
        logs.append(log)
        process = subprocess.Popen(args, cwd=cwd, env=env, stdout=log, stderr=subprocess.STDOUT, **flags)
        processes.append(process)
        print(f"Started {name} pid={process.pid} port={port}", flush=True)
        deadline = time.monotonic() + 45
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"{name} exited; see {directory / (name + '.log')}")
            with socket.socket() as probe:
                if probe.connect_ex(("127.0.0.1", port)) == 0:
                    return
            time.sleep(.1)
        raise RuntimeError(f"{name} readiness timed out")
    try:
        for name, factory, port in (("bank", "backend.app:from_env", 18101), ("gateway", "gateway.app:from_env", 18100), ("operator", "operator_api.app:from_env", 18102)):
            start(name, [sys.executable, "-m", "uvicorn", factory, "--factory", "--host", "127.0.0.1", "--port", str(port)], ROOT, port)
        start("vite", ["node", "node_modules/vite/bin/vite.js", "--host", "127.0.0.1", "--port", "15173"], ROOT / "frontend", 15173)
        print(f"Isolated state: {directory}; ports bank=18101 gateway=18100 operator=18102 browser=15173", flush=True)
        return subprocess.call(["node", "node_modules/@playwright/test/cli.js", "test", *sys.argv[1:]], cwd=ROOT / "frontend", env=env)
    finally:
        try:
            credentials = json.loads(credentials_file.read_text(encoding="utf-8"))
            with httpx.Client(base_url="http://127.0.0.1:18102", trust_env=False, timeout=15) as client:
                csrf = client.get("/operator-api/auth/csrf").json()["csrf_token"]
                session = client.post("/operator-api/auth/login", json={"username": "operator_alice", "password": credentials["operator_alice"]}, headers={"x-csrf-token": csrf}).json()
                response = client.post("/operator-api/demo/reset", headers={"x-csrf-token": session["csrf_token"]})
                response.raise_for_status()
                print("Final isolated demo reset: clean", flush=True)
        finally:
            for process in reversed(processes):
                stop(process)
            for log in logs:
                log.close()
            print("Stopped pids: " + ", ".join(str(process.pid) for process in processes), flush=True)


if __name__ == "__main__":
    sys.exit(main())
