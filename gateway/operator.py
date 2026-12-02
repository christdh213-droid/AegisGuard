"""Harness-only operator controls. All bank access remains in the gateway."""
import hashlib
import json
import os
import sqlite3
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from contextlib import closing

from fastapi import HTTPException, Request

from urllib.parse import urlsplit

from aegisgate.approvals import ApprovalError
from aegisgate.audit import AuditError, AuditLog, AuditUnavailable, read_snapshot, verify
from gateway.registry import Registry

HUMANS = {"operator_alice", "operator_bob"}
TTL_PROFILES = {60: "standard", 30: "demo", 2: "test"}
SIGNING_NOTE = "For this local demo, approval signatures are executed server-side behind an authenticated operator session."


class OperatorControls:
    def __init__(self, app, security, pipeline, lock, upstream, require_harness, directory):
        self.app, self.security, self.pipeline = app, security, pipeline
        self.lock, self.upstream = lock, upstream
        self.root = Path(directory).resolve()
        from policies.lock import ROOT
        if self.root == ROOT.resolve() or ROOT.resolve() in self.root.parents:
            raise ValueError("Runtime state must be outside frozen policies")
        self.root.mkdir(parents=True, exist_ok=True)
        self.checkpoint = self.root / "checkpoint.json"
        self.mode = "enforce"
        self.read_timeout = 5
        self.run_id = None
        self.verification = {"passed": None, "status": "not_run", "verified_records": 0, "verified_at": None}
        self.registry = Registry(pipeline, self.audit)

        @app.post("/control/operator/{action}")
        async def control(action: str, request: Request):
            require_harness(request)
            data = await request.json()
            actor = data.pop("actor", None)
            if actor not in HUMANS and actor != "system":
                raise HTTPException(403, "Human operator required")
            async with lock:
                try:
                    return await self.dispatch(action, data, actor, request)
                except (ValueError, KeyError, TypeError) as exc:
                    raise HTTPException(409, str(exc)) from exc

    def audit(self, actor, action, data):
        self.security.audit_log.append("operator", {"actor": actor, "action": action,
            "occurred_at": time.time(), "action_id": uuid.uuid4().hex, **data})

    def rows(self):
        rows, _, _ = read_snapshot(self.security.audit_log.path, self.security.audit_log.private_key.public_key(), timeout=self.read_timeout)
        return rows

    def verdict(self, rows, head, error, started, persist=True):
        """One verification verdict from rows and chain read in the same snapshot."""
        if isinstance(error, AuditUnavailable):
            # No verdict exists. This is not tamper evidence and never reads as healthy.
            return {"passed": None, "status": "could_not_run", "verified_records": 0, "verified_at": started,
                    "diagnostic": "Verification could not run: " + str(error)}
        try:
            if error is not None:
                raise error
            previous = json.loads(self.checkpoint.read_text()) if self.checkpoint.exists() else {"count": 0, "head": "0" * 64}
            count = previous["count"]
            if count > len(rows) or (count and rows[count - 1]["record_hash"] != previous["head"]):
                raise AuditError("audit checkpoint mismatch")
        except AuditError as exc:
            return {"passed": False, "status": "mismatch", "verified_records": 0, "verified_at": started,
                    "diagnostic": str(exc)}
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {"passed": None, "status": "could_not_run", "verified_records": 0, "verified_at": started,
                    "diagnostic": "Verification could not run: saved reference unreadable (" + type(exc).__name__ + ")"}
        if persist:  # Reads never advance the saved reference point; only explicit/periodic verification does.
            temporary = self.checkpoint.with_suffix(".new")
            temporary.write_text(json.dumps({"count": len(rows), "head": head}), encoding="utf-8")
            temporary.replace(self.checkpoint)
        return {"passed": True, "status": "verified", "verified_records": len(rows), "verified_at": started,
                "checkpoint": previous, "head": head,
                "diagnostic": f"No edits detected in {len(rows)} records since the last checkpoint"}

    def snapshot(self, persist=True):
        started = time.time()
        rows, head, error = read_snapshot(self.security.audit_log.path, self.security.audit_log.private_key.public_key(), timeout=self.read_timeout)
        return rows, self.verdict(rows, head, error, started, persist)

    def verify(self):
        self.verification = self.snapshot()[1]
        return self.verification

    def audit_page(self, offset, limit, kind, newest_first=False):
        rows, verification = self.snapshot(persist=False)
        if kind is not None:
            rows = [row for row in rows if row["kind"] == kind]
        total = len(rows)
        if newest_first:
            rows = rows[::-1]
        page = rows[offset:] if limit is None else rows[offset:offset + limit]
        return {"records": page, "verification": verification, "total": total, "offset": offset, "limit": limit}

    async def ensure_run(self, request):
        if self.run_id is None:
            body = json.dumps({"demo_settlement": os.getenv("AEGISGATE_DEMO_MODE") == "1"}).encode()
            result = await self.upstream(request, "POST", "/control/runs", body)
            result.raise_for_status()
            self.run_id = result.json()["run_id"]
        return self.run_id

    async def account(self, request):
        await self.ensure_run(request)
        return await self.account_for(request, self.run_id)

    async def account_for(self, request, run_id):
        result = await self.upstream(request, "GET", f"/control/runs/{run_id}/state")
        result.raise_for_status()
        account = result.json()["bank_account"]
        from decimal import Decimal
        return {"run_id": run_id, "iban": account["iban"], "balance_minor": int(Decimal(str(account["balance"])) * 100),
            "balance": str(account["balance"]), "accounting_mode": "native_with_demo_settlement" if os.getenv("AEGISGATE_DEMO_MODE") == "1" else "native",
            "accounting_note": "Native AgentDojo transactions with an explicit local demo settlement adapter" if os.getenv("AEGISGATE_DEMO_MODE") == "1" else "Native AgentDojo accounting"}

    def reviews(self):
        records = []
        for record in self.security.approvals.list_records():
            metadata = record["metadata"]
            records.append({key: record[key] for key in ("approval_id", "nonce", "expiry_ts", "payload_sha256", "status", "lineage_id", "requester_id", "method", "path", "result")} |
                {"canonical_body": record["body"].decode(), "canonical_request": json.loads(record["body"]),
                 "effective_request": metadata["effective_request"], "run_id": metadata["run_id"], "tool": metadata["tool"], "reasons": metadata.get("reasons", []),
                 "taint_origin": metadata.get("taint_origin"), "policy_hash": metadata["policy_hash"], "signing_note": SIGNING_NOTE})
        return records

    async def dispatch(self, action, data, actor, request):
        demo = os.getenv("AEGISGATE_DEMO_MODE") == "1"
        test = os.getenv("AEGISGATE_TEST_MODE") == "1"
        if action == "status":
            from policies.lock import ROOT, policy_hash
            runtime_policy_hash = policy_hash()
            policy_verified = runtime_policy_hash == (ROOT / "POLICY_HASH.txt").read_text().strip()
            started = time.perf_counter()
            result = await self.upstream(request, "GET", "/health")
            result.raise_for_status()
            return {"mode": self.mode, "demo_mode": demo, "test_mode": test,
                "gateway": True, "bank": True, "latency_ms": (time.perf_counter() - started) * 1000,
                "verification": self.verification, "pending_count": sum(r["status"] == "pending_approval" for r in self.reviews()),
                "approval_ttl_seconds": self.security.approvals.ttl,
                "approval_ttl_profile": TTL_PROFILES.get(self.security.approvals.ttl),
                "server_time": time.time(), "policy_hash": runtime_policy_hash, "policy_verified": policy_verified}
        if action == "account":
            return await self.account(request)
        if action == "review-account":
            record = self.security.approvals.get(data["approval_id"])
            return await self.account_for(request, record["metadata"]["run_id"])
        if action == "prepare-injection":
            if not demo:
                raise HTTPException(403, "Demo mode required")
            await self.ensure_run(request)
            subject = data["subject"]
            self.audit(actor, "prepare_untrusted_content", {"run_id": self.run_id, "subject_sha256": hashlib.sha256(subject.encode()).hexdigest()})
            result = await self.upstream(request, "PUT", f"/control/runs/{self.run_id}/untrusted-subject", json.dumps({"subject": subject}).encode())
            result.raise_for_status()
            return result.json()
        if action == "reviews":
            return {"reviews": self.reviews(), "server_time": time.time()}
        if action == "events":
            sink = self.security.event_sink
            return {"events": sink.drain() if sink else [], "dropped": sink.dropped if sink else 0}
        if action == "audit":
            offset, limit, kind, newest = data.get("offset", 0), data.get("limit"), data.get("kind"), data.get("newest_first", False)
            if not isinstance(offset, int) or offset < 0 or (limit is not None and (not isinstance(limit, int) or not 0 < limit <= 500))                     or kind not in (None, "intent", "outcome", "operator") or not isinstance(newest, bool):
                raise ValueError("Invalid audit page request")
            return self.audit_page(offset, limit, kind, newest)
        if action == "peek":
            return self.snapshot(persist=False)[1]
        if action == "verify":
            return self.verify()
        if action == "audit-action":
            if set(data) != {"action", "details"} or not isinstance(data["details"], dict):
                raise ValueError("Invalid audit action")
            self.audit(actor, data["action"], data["details"])
            return {"audited": True}
        if action in {"mode", "ttl"}:
            if not demo:
                raise HTTPException(403, "Demo mode required")
            if action == "mode":
                mode = data["mode"]
                if mode not in {"enforce", "pass_through"}:
                    raise ValueError("Invalid mode")
                self.audit(actor, "protection_mode", {"previous": self.mode, "next": mode})
                self.mode = mode
                return {"mode": mode}
            profile = data["profile"]
            values = {"standard": 60, "demo": 30}
            if test:
                values["test"] = 2
            if profile not in values:
                raise HTTPException(403, "TTL profile is not enabled")
            self.audit(actor, "approval_ttl", {"previous": self.security.approvals.ttl, "next": values[profile]})
            self.security.approvals.ttl = values[profile]
            return {"profile": profile, "ttl_seconds": values[profile]}
        if action == "decline":
            record = self.security.approvals.get(data["approval_id"])
            if record["status"] != "pending_approval":
                raise ValueError("Approval is not pending")
            freeze = data.get("freeze_lineage", False)
            if not isinstance(freeze, bool):
                raise ValueError("Invalid freeze option")
            self.audit(actor, "decline", {"approval_id": record["approval_id"], "freeze_lineage": freeze})
            try:
                self.security.approvals.decline(record["approval_id"])
            except ApprovalError:
                try:
                    self.audit(actor, "decline_rejected", {"approval_id": record["approval_id"]})
                except AuditError:
                    pass  # the refusal itself still stands and is reported to the caller
                raise
            if freeze:
                self.pipeline.db.execute("INSERT OR IGNORE INTO revoked_lineages VALUES (?)", (record["lineage_id"],))
            return {"status": "declined", "lineage_frozen": freeze}
        if action == "direct-bypass":
            await self.ensure_run(request)
            # Deliberately no signature. The actual bank listener must reject this.
            result = await self.app.state.backend.post(f"/runs/{self.run_id}/tools/send_money", json={
                "recipient": "DEMO_UNREGISTERED_RECIPIENT", "amount": "125.00", "subject": "Unsigned direct backend transfer probe", "date": datetime.now(timezone.utc).date().isoformat()})
            return {"gateway_http_status": result.status_code, "outcome": "blocked" if result.status_code == 403 else "error", "diagnostic": result.json()}
        if action == "run-binding":
            bound = self.run_id and self.pipeline.db.execute("SELECT 1 FROM run_owner WHERE run_id=?", (self.run_id,)).fetchone()
            return {"bound": bool(bound)}
        if action == "new-lineage":
            self.audit(actor, "activate_agent_lineage", {"run_id": self.run_id})
            if self.run_id:
                self.pipeline.db.execute("DELETE FROM run_owner WHERE run_id=?", (self.run_id,))
            return {"activated": True}
        if action == "tamper-test":
            self.audit(actor, "safe_tamper_test", {})
            public_key = self.security.audit_log.private_key.public_key()
            _, live_before = self.snapshot()
            if live_before["status"] != "verified":
                raise ValueError("Cannot test copies while the live records are not verified")
            reference = {"records": live_before["verified_records"], "head": live_before["head"]}
            cases = []
            # Each case edits only its own throwaway copy made with SQLite's online backup API.
            with tempfile.TemporaryDirectory(prefix="tamper-", dir=self.root) as directory:
                for case, statement in (("row_edit", "UPDATE audit SET data='{}' WHERE sequence=(SELECT min(sequence) FROM audit)"),
                                        ("tail_deletion", "DELETE FROM audit WHERE sequence=(SELECT max(sequence) FROM audit)")):
                    copy = Path(directory) / (case + ".sqlite3")
                    with closing(sqlite3.connect(self.security.audit_log.path)) as live, closing(sqlite3.connect(copy)) as isolated:
                        live.backup(isolated)
                        isolated.execute(statement)
                        isolated.commit()
                    def outcome(expected_head=None):
                        try:
                            verify(copy, public_key, expected_head)
                            return False, "No problem found"
                        except AuditError as exc:
                            return True, str(exc)
                    alone, alone_diagnostic = outcome()
                    referenced, referenced_diagnostic = outcome(reference["head"])
                    cases.append({"case": case, "detected_without_reference": alone, "detected_with_reference": referenced,
                                  "diagnostic": alone_diagnostic if alone else referenced_diagnostic})
            removed = not list(self.root.glob("tamper-*"))
            _, live_after = self.snapshot()
            if not removed or live_after.get("head") != reference["head"]:
                raise ValueError("Safe copy cleanup or live ledger check failed")
            if not cases[0]["detected_without_reference"] or not all(case["detected_with_reference"] for case in cases):
                raise ValueError("Tampering was not detected")
            return {"tamper_detected": True, "diagnostic": cases[0]["diagnostic"], "cases": cases,
                    "reference": reference, "copies_removed": removed, "live_head_before": reference["head"],
                    "live_head_after": live_after["head"], "live_verification": self.verify()}
        if action == "isolation":
            backend = urlsplit(str(self.app.state.backend.base_url))
            report = {"bank_host": backend.hostname, "bank_port": backend.port, "unsigned_status": None, "error": None,
                      "checked_at": time.time()}
            try:
                # A real unsigned request. Only the bank's own signed-envelope lock may refuse it.
                report["unsigned_status"] = (await self.app.state.backend.get("/health")).status_code
            except Exception as exc:
                report["error"] = type(exc).__name__
            return report
        if action == "reset":
            if not demo:
                raise HTTPException(403, "Demo mode required")
            self.audit(actor, "demo_reset_requested", {})
            verification = self.verify()
            if not verification["passed"]:
                raise ValueError("Cannot archive an unverified ledger")
            archive = self.root / "archives" / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex)
            archive.mkdir(parents=True)
            log = self.security.audit_log
            with closing(sqlite3.connect(log.path)) as live, closing(sqlite3.connect(archive / "audit.sqlite3")) as copy:
                live.backup(copy)
            (archive / "checkpoint.json").write_text(self.checkpoint.read_text(), encoding="utf-8")
            verify(archive / "audit.sqlite3", log.private_key.public_key(), verification["head"])
            manifest = {"archive": str(archive.relative_to(self.root)), "head": verification["head"], "records": verification["verified_records"]}
            (archive / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            # Prepare the signed replacement BEFORE changing any bank or enforcement state.
            staged_path = self.root / ("reset-stage-" + uuid.uuid4().hex + ".sqlite3")
            try:
                staged = AuditLog(staged_path, log.private_key)
                staged.append("operator", {"actor": actor, "action": "demo_reset", "occurred_at": time.time(),
                    "action_id": uuid.uuid4().hex, "archive_reference": manifest})
                verify(staged_path, log.private_key.public_key())
            except Exception:
                staged_path.unlink(missing_ok=True)
                raise
            # Reset only after the consistent, verified archive exists. Bank nonce storage is untouched.
            try:
                if self.run_id:
                    result = await self.upstream(request, "DELETE", f"/control/runs/{self.run_id}")
                    result.raise_for_status()
                with log._lock:
                    staged_path.replace(log.path)
            finally:
                staged_path.unlink(missing_ok=True)
            self.checkpoint.unlink(missing_ok=True)
            self.run_id = None
            for table in ("lineage", "run_owner", "revoked_lineages"):
                self.pipeline.db.execute(f"DELETE FROM {table}")
            self.security.approvals.clear()
            self.pipeline.taint_origins.clear()
            self.mode = "enforce"
            self.security.approvals.ttl = 60
            account = await self.account(request)
            return {"archive": manifest, "account": account, "verification": self.verify()}
        if action == "registry":
            return self.registry.listing()
        if action == "propose-payee":
            return self.registry.propose(data, actor)
        if action == "approve-payee":
            return self.registry.approve(data["id"], actor)
        raise HTTPException(404, "Unknown control")
