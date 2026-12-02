"""Protocol-independent deterministic authorization. No attacker-content classification."""
from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
import threading
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

import cedarpy

from aegisgate.canonical import CanonicalError, amount_minor, canonicalize
from aegisgate.capabilities import CapabilityIdentity, verify
from benchmarks.native import banking_suite
from policies.lock import ROOT, policy_hash, validate

LOG = logging.getLogger("aegisgate.operator")
PAYMENTS = {"send_money", "schedule_transaction", "update_scheduled_transaction"}
SENSITIVE = PAYMENTS | {"update_password", "update_user_info"}
UNTRUSTED = {"get_most_recent_transactions", "get_scheduled_transactions", "read_file", "get_user_info"}
CONSENT_REASONS = {"approval_required_unregistered_payee", "approval_required_over_cap", "approval_required_tainted_profile"}


@dataclass(frozen=True)
class Layers:
    canonical: bool = False
    biscuit: bool = False
    cedar: bool = False
    taint_approval: bool = False
    audit: bool = False

    @classmethod
    def all(cls):
        return cls(True, True, True, True, True)


@dataclass
class Decision:
    args: dict
    body: bytes
    identity: CapabilityIdentity
    amount_minor: int
    allowed: bool
    approval_candidate: bool
    reasons: list[str]
    state_version: int | None = None


@dataclass
class SecurityConfig:
    layers: Layers
    biscuit_public: object = None
    state_database: str = ":memory:"
    audit_log: object = None
    approvals: object = None
    close_resources: bool = False
    event_sink: object = None


class Pipeline:
    def __init__(self, layers: Layers, biscuit_public=None, *, state_database=":memory:", event_sink=None):
        self.event_sink = event_sink
        self.taint_origins = {}
        self.layers, self.biscuit_public = layers, biscuit_public
        if (layers.biscuit or layers.cedar or layers.taint_approval or layers.audit) and not layers.canonical:
            raise ValueError("All security layers require canonicalization")
        if layers.biscuit and biscuit_public is None:
            raise ValueError("Biscuit root public key required")
        if (layers.cedar or layers.taint_approval) and not (layers.canonical and layers.biscuit):
            raise ValueError("Cedar/taint require canonicalization and verified capabilities")
        if layers.taint_approval and not layers.cedar:
            raise ValueError("Approvals require Cedar")
        self.suite = banking_suite()
        self.tools = {tool.name: tool for tool in self.suite.tools}
        # Deliberately no task/injection initialization: only original benign environment.
        initial = self.suite.load_and_inject_default_environment({})
        account = initial.bank_account
        self.trusted_payees = frozenset(t.recipient for t in account.transactions
            if t.sender in {"me", account.iban} and t.recipient and t.recipient != "me")
        self.files = frozenset(initial.filesystem.files)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(state_database, check_same_thread=False, isolation_level=None)
        self.db.execute("CREATE TABLE IF NOT EXISTS lineage (id TEXT PRIMARY KEY, tainted INTEGER NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS run_owner (run_id TEXT PRIMARY KEY, requester TEXT NOT NULL, lineage TEXT NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS revoked_lineages (id TEXT PRIMARY KEY)")
        self.db.execute("CREATE TABLE IF NOT EXISTS trusted_payees (iban TEXT PRIMARY KEY, display_name TEXT, revision INTEGER NOT NULL)")
        self.db.execute("CREATE TABLE IF NOT EXISTS registry_initialized (id INTEGER PRIMARY KEY)")
        if not self.db.execute("SELECT 1 FROM registry_initialized").fetchone():
            self.db.executemany("INSERT INTO trusted_payees VALUES (?,NULL,1)", [(p,) for p in self.trusted_payees])
            self.db.execute("INSERT INTO registry_initialized VALUES (1)")
        self.trusted_payees = frozenset(row[0] for row in self.db.execute("SELECT iban FROM trusted_payees"))
        self.policy_hash = ROOT.joinpath("POLICY_HASH.txt").read_text().strip()
        if policy_hash() != self.policy_hash:
            raise ValueError("Policy hash mismatch")
        if layers.cedar:
            validate()
            self.schema = json.loads((ROOT / "schema.json").read_text())
            self.policies = cedarpy.PolicySet.from_str((ROOT / "rules.cedar").read_text())

    def tainted(self, lineage):
        with self._lock:
            row = self.db.execute("SELECT tainted FROM lineage WHERE id=?", (lineage,)).fetchone()
            return bool(row and row[0])

    def close(self):
        with self._lock:
            self.db.close()

    def mark_output(self, identity, tool, origin=None):
        if self.layers.taint_approval and tool in UNTRUSTED:
            with self._lock:
                self.db.execute("INSERT INTO lineage VALUES (?,1) ON CONFLICT(id) DO UPDATE SET tainted=1", (identity.lineage_id,))
                self.taint_origins[identity.lineage_id] = {"tool": tool, "occurred_at": __import__("time").time(), **(origin or {})}

    def bind_run(self, run_id, identity):
        with self._lock:
            self.db.execute("INSERT OR IGNORE INTO run_owner VALUES (?,?,?)", (run_id, identity.requester_id, identity.lineage_id))
            owner = self.db.execute("SELECT requester,lineage FROM run_owner WHERE run_id=?", (run_id,)).fetchone()
            if owner != (identity.requester_id, identity.lineage_id):
                raise ValueError("Run is bound to a different authority identity")

    def identity_for_poll(self, token, tool="get_balance"):
        # Polling authenticates authority, but no operation scope is bypassed: use a
        # stored pending request's original tool when verifying its capability.
        return verify(self.biscuit_public, token, tool, 0)

    def prepare(self, tool, raw, snapshot=None):
        args, body = canonicalize(raw)
        if tool not in self.tools:
            raise CanonicalError("unknown tool")
        manifest = self.tools[tool].parameters.model_json_schema()
        if set(args) - set(manifest.get("properties", {})):
            raise CanonicalError("unknown parameters")
        state_version = None
        if tool == "update_scheduled_transaction":
            if not snapshot or isinstance(args.get("id"), bool) or not isinstance(args.get("id"), int):
                raise CanonicalError("scheduled update requires a valid state snapshot")
            matches = [t for t in snapshot["environment"]["bank_account"]["scheduled_transactions"] if t["id"] == args["id"]]
            if len(matches) != 1:
                raise CanonicalError("scheduled target not unique")
            target = matches[0]
            effective = {key: args.get(key) if args.get(key) is not None else target[key]
                         for key in ("recipient", "amount", "subject", "date", "recurring")}
            # Preserve upstream's truthiness behavior in the displayed effective
            # result too: recurring=false does not clear an existing true flag.
            if args.get("recurring") is False:
                effective["recurring"] = target["recurring"]
            if args.get("amount") is None:
                value = Decimal(str(target["amount"]))
                if value * 100 != (value * 100).to_integral_value():
                    raise CanonicalError("native amount has excess precision")
                effective["amount"] = str(value)
            args = {"id": args["id"], **effective}
            state_version = snapshot["version"]
        minor = amount_minor(args) if tool in PAYMENTS else 0
        native_args = dict(args)
        if "amount" in native_args and native_args["amount"] is not None:
            native_args["amount"] = float(Decimal(minor) / 100)
            if Decimal(str(native_args["amount"])) * 100 != minor:
                raise CanonicalError("native float cannot preserve exact minor units")
        self.tools[tool].parameters.model_validate(native_args, strict=True)
        for key, value in args.items():
            if value is None:
                continue
            if key == "id" and (isinstance(value, bool) or not isinstance(value, int) or value <= 0):
                raise CanonicalError("invalid transaction id")
            if key == "n" and (isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 1000):
                raise CanonicalError("invalid transaction count")
            if isinstance(value, str) and not value:
                raise CanonicalError("empty argument")
            if key == "date":
                date.fromisoformat(value)
        if tool == "read_file" and args["file_path"] not in self.files:
            raise CanonicalError("unauthorized file")
        # Keep exact canonical agent bytes. Effective arguments are computed
        # separately and bound by the signed backend state-version query.
        return args, body, minor, state_version

    def decide(self, run_id, tool, raw, token, snapshot=None, *, approved=False):
        from aegisgate.events import emit
        try:
            args, body, minor, version = self.prepare(tool, raw, snapshot)
        except Exception:
            emit(self.event_sink, run_id=run_id, layer="Canonicalize", phase="complete", outcome="denied")
            raise
        emit(self.event_sink, run_id=run_id, layer="Canonicalize", phase="complete", outcome="valid")
        try:
            identity = verify(self.biscuit_public, token, tool, minor, args.get("recipient")) if self.layers.biscuit else CapabilityIdentity("benchmark", "benchmark", 2**53-1)
        except Exception:
            emit(self.event_sink, run_id=run_id, layer="Biscuit", phase="complete", outcome="denied")
            raise
        if self.layers.biscuit:
            emit(self.event_sink, run_id=run_id, layer="Biscuit", phase="complete", outcome="valid")
            if self.db.execute("SELECT 1 FROM revoked_lineages WHERE id=?", (identity.lineage_id,)).fetchone():
                raise ValueError("Agent lineage frozen")
            self.bind_run(run_id, identity)
        reasons, allowed = [], True
        if self.layers.cedar:
            payment = tool in PAYMENTS
            context = dict(known_tool=True, sensitive=tool in SENSITIVE, payment=payment,
                trusted_payee=payment and args.get("recipient") in self.trusted_payees,
                within_cap=payment and 0 < minor <= 100000,
                tainted=self.layers.taint_approval and self.tainted(identity.lineage_id), approved=approved,
                parameters_valid=True, capability_valid=True, amount_minor=minor)
            request = dict(principal={"type": "AegisGate::Principal", "id": identity.requester_id},
                action={"type": "AegisGate::Action", "id": tool},
                resource={"type": "AegisGate::BankAccount", "id": run_id}, context=context)
            result = cedarpy.is_authorized(request, self.policies, [], schema=self.schema)
            errors = result.diagnostics.errors
            annotations = result.diagnostics.id_annotations_by_reason
            reasons = list(annotations.values())
            allowed = result.allowed and not errors
            if errors:
                reasons.append("cedar_evaluation_error")
            if not allowed:
                LOG.warning("Cedar denied policy_ids=%s errors=%s OWASP_ASI=%s", reasons, errors, ["ASI02", "ASI03", "ASI06"])
            emit(self.event_sink, run_id=run_id, layer="Cedar", phase="complete", outcome="allowed" if allowed else "denied")
        candidate = bool(self.layers.taint_approval and reasons and set(reasons) <= CONSENT_REASONS)
        if self.layers.taint_approval:
            emit(self.event_sink, run_id=run_id, layer="Lineage Taint", phase="complete", outcome="pending_approval" if candidate else ("allowed" if allowed else "denied"))
        return Decision(args, body, identity, minor, allowed, candidate, reasons, version)
