"""Trusted-recipient changes over gateway runtime SQLite state, outside the frozen policies.

The signed audit ledger and this state live in separate databases, so no step here is atomic across both.
Each account that approves a change is a distinct authenticated account; that does not prove a distinct person.
"""
import json
import logging
import sqlite3
import uuid

from fastapi import HTTPException

LOG = logging.getLogger("aegisgate.operator")
SELF_APPROVAL = "A second distinct operator is required"
CLOSED = "Recipient change is no longer pending"
STALE = "Stale registry revision"
BUSY = "Recipient change is busy; refresh and try again"
NOT_APPLIED = "Recipient change was not applied"
UNRECORDED = "Recipient change was applied but its final record could not be saved"
# Server-held bookkeeping inside the stored proposal; never part of the public contract.
PRIVATE_FIELDS = ("base_revision",)


def public(proposal):
    return {key: value for key, value in proposal.items() if key not in PRIVATE_FIELDS}


class Registry:
    def __init__(self, pipeline, audit):
        """``audit(actor, action, data)`` appends a signed record and raises when it cannot."""
        self.pipeline, self.audit = pipeline, audit
        self.db.execute("CREATE TABLE IF NOT EXISTS registry_proposals (id TEXT PRIMARY KEY, data TEXT NOT NULL)")
        self._initialize_revisions()

    @property
    def db(self):
        return self.pipeline.db

    def _initialize_revisions(self):
        """Additive high-water table: each IBAN's revision only ever increases, including across deletion.

        It is seeded from current rows and from previously approved changes, so a recipient deleted before this
        table existed still cannot reuse its old revision. Re-running it can only keep or raise a value.
        """
        self.db.execute("BEGIN IMMEDIATE")
        try:
            self.db.execute("CREATE TABLE IF NOT EXISTS payee_revisions (iban TEXT PRIMARY KEY, revision INTEGER NOT NULL)")
            known = dict(self.db.execute("SELECT iban, revision FROM trusted_payees"))
            for (data,) in self.db.execute("SELECT data FROM registry_proposals").fetchall():
                proposal = json.loads(data)
                if proposal["status"] == "approved":
                    reached = proposal["expected_revision"] + 1
                    known[proposal["iban"]] = max(known.get(proposal["iban"], 0), reached)
            self.db.executemany("INSERT INTO payee_revisions VALUES (?,?) ON CONFLICT(iban) DO UPDATE SET "
                                "revision=max(revision, excluded.revision)", list(known.items()))
            self.db.execute("COMMIT")
        except Exception:
            self.db.execute("ROLLBACK")
            raise

    def _row(self, iban):
        return self.db.execute("SELECT display_name, revision FROM trusted_payees WHERE iban=?", (iban,)).fetchone()

    def _high_water(self, iban):
        row = self.db.execute("SELECT revision FROM payee_revisions WHERE iban=?", (iban,)).fetchone()
        return row[0] if row else 0

    def _described(self, iban):
        row = self._row(iban)
        return {"present": row is not None, "display_name": row[0] if row else None, "revision": self._high_water(iban)}

    def listing(self):
        return {"payees": [{"iban": row[0], "display_name": row[1], "revision": row[2]}
                           for row in self.db.execute("SELECT iban, display_name, revision FROM trusted_payees ORDER BY iban")],
                "proposals": [public(json.loads(row[0])) for row in self.db.execute("SELECT data FROM registry_proposals ORDER BY rowid")]}

    def propose(self, data, actor):
        if data["operation"] not in {"upsert", "delete"} or not data["iban"] or len(data["iban"]) > 128:
            raise ValueError("Invalid payee proposal")
        proposal = {**data, "id": uuid.uuid4().hex, "requested_by": actor, "status": "pending",
                    "base_revision": self._high_water(data["iban"])}
        upsert = data["operation"] == "upsert"
        self.audit(actor, "payee_proposal", {"target_id": proposal["id"], "proposal": public(proposal),
                   "previous": self._described(data["iban"]),
                   "next": {"present": upsert, "display_name": data.get("display_name") if upsert else None}})
        self.db.execute("INSERT INTO registry_proposals VALUES (?,?)", (proposal["id"], json.dumps(proposal)))
        return public(proposal)

    def approve(self, identity, actor):
        """Approval both authorizes and applies, in one order that never claims more than happened."""
        # 1) Take the write lock before reading, so no other connection can decide on the same state.
        try:
            self.db.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as exc:
            raise HTTPException(409, BUSY) from exc
        try:
            # 2) Re-read: still pending, a different canonical account, and a current revision.
            stored = self.db.execute("SELECT data FROM registry_proposals WHERE id=?", (identity,)).fetchone()
            if not stored:
                raise ValueError("Unknown proposal")
            proposal = json.loads(stored[0])
            if proposal["status"] != "pending":
                raise HTTPException(409, CLOSED)
            if proposal["requested_by"] == actor:
                raise HTTPException(403, SELF_APPROVAL)
            iban, delete = proposal["iban"], proposal["operation"] == "delete"
            row, high = self._row(iban), self._high_water(iban)
            # A change written before revision history existed has no base and cannot be proven current.
            if (row[1] if row else 0) != proposal["expected_revision"] or proposal.get("base_revision") != high:
                raise ValueError(STALE)
            # Deleting an absent recipient changes nothing, so it does not consume a revision.
            revision = high if delete and row is None else high + 1
            change = {"target_id": identity, "proposal": public(proposal), "revision": revision,
                      "previous": {"present": row is not None, "display_name": row[0] if row else None, "revision": high},
                      "next": {"present": not delete, "display_name": None if delete else proposal.get("display_name"),
                               "revision": revision}}
            # 3) The signed record comes first; if it cannot be saved nothing is applied.
            self.audit(actor, "payee_registry_change", change)
        except BaseException:
            self._rollback()
            raise
        # 4) Registry, revision and proposal status commit together in the same state transaction.
        try:
            if delete:
                self.db.execute("DELETE FROM trusted_payees WHERE iban=?", (iban,))
            else:
                self.db.execute("INSERT OR REPLACE INTO trusted_payees VALUES (?,?,?)", (iban, proposal.get("display_name"), revision))
            advanced = self.db.execute("INSERT INTO payee_revisions VALUES (?,?) ON CONFLICT(iban) DO UPDATE SET "
                                       "revision=excluded.revision WHERE payee_revisions.revision=?", (iban, revision, high)).rowcount
            proposal["status"] = "approved"
            closed = self.db.execute("UPDATE registry_proposals SET data=? WHERE id=? AND data=?",
                                     (json.dumps(proposal), identity, stored[0])).rowcount
            if advanced != 1 or closed != 1:
                raise sqlite3.IntegrityError("conditional recipient update matched no row")
            self.db.execute("COMMIT")
        except Exception as exc:
            self._rollback()
            try:
                self.audit(actor, "payee_registry_change_outcome", {"target_id": identity, "status": "failed",
                                                                   "exception_type": type(exc).__name__})
            except Exception:
                LOG.exception("Could not record a failed recipient change")
            raise HTTPException(503, NOT_APPLIED) from exc
        # 5) and 6): the change is now committed. Whatever the outcome record does, enforcement must use it.
        try:
            self.audit(actor, "payee_registry_change_outcome", {"target_id": identity, "status": "applied", "revision": revision})
        except Exception as exc:
            LOG.exception("Recipient change committed without its outcome record")
            raise HTTPException(503, UNRECORDED) from exc
        finally:
            self.refresh()
        return public(proposal)

    def refresh(self):
        self.pipeline.trusted_payees = frozenset(row[0] for row in self.db.execute("SELECT iban FROM trusted_payees"))

    def _rollback(self):
        if self.db.in_transaction:
            self.db.execute("ROLLBACK")
