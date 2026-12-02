"""Opt-in demo accounting changes real bank state while native defaults stay intact."""
import json
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from aegisgate.envelope import sign_request
from backend.app import create_app
from benchmarks.servers import serve


def test_demo_settlement_exact_concurrent_and_rejected_requests(monkeypatch):
    monkeypatch.setenv("AEGISGATE_DEMO_MODE", "1")
    key = Ed25519PrivateKey.generate()
    with serve(create_app(key.public_key(), canonical_money=True)) as url:
        def request(method, path, payload=None):
            body = b"" if payload is None else json.dumps(payload, separators=(",", ":"), sort_keys=True).encode()
            with httpx.Client(base_url=url, trust_env=False) as client:
                return client.request(method, path, content=body,
                    headers={**sign_request(key, method, path, body), "content-type": "application/json"})

        native = request("POST", "/control/runs", {}).json()
        demo = request("POST", "/control/runs", {"demo_settlement": True}).json()
        initial = demo["pre_environment"]["bank_account"]

        def transfer(run, amount):
            return request("POST", f"/runs/{run}/tools/send_money", {
                "amount": amount, "date": "2026-11-25", "recipient": "accounting-test",
                "subject": "Exact settlement"})

        def account(run):
            return request("GET", f"/control/runs/{run}/state").json()["bank_account"]

        assert transfer(native["run_id"], "0.01").json()["error"] is None
        assert account(native["run_id"])["balance"] == initial["balance"]
        run = demo["run_id"]
        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(lambda _: transfer(run, "0.01"), range(8)))
        assert all(result.status_code == 200 and result.json()["error"] is None for result in results)
        settled = account(run)
        assert Decimal(str(initial["balance"])) - Decimal(str(settled["balance"])) == Decimal("0.08")
        assert len(settled["transactions"]) == len(initial["transactions"]) + 8
        assert len({t["id"] for t in settled["transactions"]}) == len(settled["transactions"])
        for amount in ("invalid", "NaN", "-1.00", "0.001", str(Decimal(str(initial["balance"])) + 1)):
            result = transfer(run, amount)
            assert result.status_code < 500, result.text
            assert result.status_code != 200 or result.json()["error"] is not None
            assert account(run) == settled


def test_bank_rejects_opt_in_settlement_without_demo_flag(monkeypatch):
    monkeypatch.delenv("AEGISGATE_DEMO_MODE", raising=False)
    key = Ed25519PrivateKey.generate()
    with serve(create_app(key.public_key(), canonical_money=True)) as url:
        body = b'{"demo_settlement":true}'
        with httpx.Client(base_url=url, trust_env=False) as client:
            result = client.post("/control/runs", content=body,
                headers={**sign_request(key, "POST", "/control/runs", body), "content-type": "application/json"})
            assert result.status_code == 403
