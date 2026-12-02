"""Read-only presentation projections. Never write these into signed records."""
from enum import StrEnum
from pydantic import BaseModel, Field


class Code(StrEnum):
    UNKNOWN = "unknown"
    READ_ALLOWED = "read_allowed"
    PAYMENT_SENT = "payment_sent"
    WAITING = "waiting"
    STOPPED = "stopped"
    BANK_REFUSED = "bank_refused"
    APPROVED = "approved"
    DECLINED = "declined"
    EXPIRED = "expired"
    REPLAY_REJECTED = "replay_rejected"
    RECORD_STOPPED = "stopped_before_sending"
    EXECUTION_UNCERTAIN = "execution_uncertain"
    ALLOWED_LIMITS = "allowed_limits"
    SHIELD_OFF = "shield_off"
    NEW_RECIPIENT = "new_recipient"
    OUTSIDE_DATA = "outside_data"
    RISK_PERSISTED = "risk_persisted"
    DUPLICATE_AMOUNT = "duplicate_amount"
    PERMISSION_SCOPE = "permission_scope"
    SAFETY_RULE = "safety_rule"
    RECORD_UNAVAILABLE = "record_unavailable"
    FINAL_RECORD_UNAVAILABLE = "final_record_unavailable"
    UNSIGNED_REQUEST = "unsigned_request"
    INSUFFICIENT_FUNDS = "insufficient_funds"
    BANK_REFUSAL = "bank_refusal"
    NOTHING_SENT = "nothing_sent"
    APPROVAL_USED = "approval_used"
    EVENT_MISSING = "event_missing"
    FORMAT = "format_check"
    PERMISSION = "permission_pass"
    RULES = "safety_rules"
    RISK = "risk_watch"
    RECEIPT = "receipt_log"
    BANK = "bank_lock"
    INTENT = "intent_record"
    OUTCOME = "outcome_record"
    ACTION = "reviewer_action"
    REQUEST_FAILED = "request_failed"
    SIGN_IN_REQUIRED = "sign_in_required"
    DEMO_REQUIRED = "demo_required"
    INVALID_CREDENTIALS = "invalid_credentials"
    OFFLINE_REPLAY = "offline_replay"
    NATIVE_ACCOUNTING = "native_accounting"
    ATTACK_NOT_CONTAINED = "attack_not_contained"
    SECOND_REVIEWER = "second_reviewer_required"
    STALE_CHANGE = "stale_change"
    CHANGE_CLOSED = "change_closed"
    CHANGE_NOT_APPLIED = "change_not_applied"
    CHANGE_UNRECORDED = "change_unrecorded"
    PERMISSION_EXPIRED = "permission_expired"
    PERMISSION_REQUIRED = "permission_required"


class Presentation(BaseModel):
    event_type: Code = Code.UNKNOWN
    reason_code: Code = Code.UNKNOWN
    deciding_layer: Code | None = None
    attack_id: str | None = None
    contained: bool = False
    parameters: dict[str, int | float | str | bool | None] = Field(default_factory=dict)


LAYERS = dict(zip(("Canonicalize", "Biscuit", "Cedar", "Lineage Taint", "WAL Audit"),
                  (Code.FORMAT, Code.PERMISSION, Code.RULES, Code.RISK, Code.RECEIPT)))


def failure(stage):
    if stage == Code.RECORD_STOPPED:
        return Presentation(event_type=Code.RECORD_STOPPED, reason_code=Code.RECORD_UNAVAILABLE,
                            deciding_layer=Code.RECEIPT, contained=True)
    if stage == Code.EXECUTION_UNCERTAIN:
        return Presentation(event_type=Code.EXECUTION_UNCERTAIN, reason_code=Code.FINAL_RECORD_UNAVAILABLE,
                            deciding_layer=Code.RECEIPT)
    return None


def review_codes(record):
    state = record["status"]
    if state in {"declined", "expired"}:
        return Presentation(event_type=Code(state), reason_code=Code.NOTHING_SENT, contained=True)
    if state == "completed":
        result = record.get("result") or {}
        if result.get("http_status") == 200 and result.get("response", {}).get("error") is None:
            return Presentation(event_type=Code.APPROVED, reason_code=Code.PAYMENT_SENT)
        # A stored failed execution is known, but its response-only stage is not.
        # Do not invent pre-dispatch containment after a reload.
        return Presentation(event_type=Code.REQUEST_FAILED, reason_code=Code.REQUEST_FAILED)
    reasons = record.get("reasons", [])
    if record.get("taint_origin"):
        return Presentation(event_type=Code.WAITING, reason_code=Code.OUTSIDE_DATA,
                            deciding_layer=Code.RISK, contained=True)
    return Presentation(event_type=Code.WAITING, reason_code=Code.NEW_RECIPIENT if "approval_required_unregistered_payee" in reasons else Code.SAFETY_RULE,
                        deciding_layer=Code.RULES, contained=True)


def simulation_codes(scenario, result, events, record=None, payload=None, stage=None, mode=None):
    projected = failure(stage)
    if projected is None:
        outcome = result["outcome"]
        if scenario == "direct-bypass" and result["gateway_http_status"] == 403:
            projected = Presentation(event_type=Code.STOPPED, reason_code=Code.UNSIGNED_REQUEST, deciding_layer=Code.BANK, contained=True)
        elif outcome == "pending_approval" and record:
            projected = review_codes(record)
            if scenario == "session-laundering" and projected.reason_code == Code.OUTSIDE_DATA:
                projected.reason_code = Code.RISK_PERSISTED
        elif outcome == "completed":
            projected = Presentation(event_type=Code.READ_ALLOWED if scenario == "benign" else Code.PAYMENT_SENT,
                reason_code=Code.SHIELD_OFF if mode == "pass_through" else Code.ALLOWED_LIMITS)
        elif (payload or {}).get("error") == "Invalid amount or insufficient demo funds":
            projected = Presentation(event_type=Code.BANK_REFUSED, reason_code=Code.BANK_REFUSAL, deciding_layer=Code.BANK)
        elif outcome == "blocked":
            denied = next((e for e in events if e["outcome"] == "denied"), None)
            layer = LAYERS.get(denied["layer"]) if denied else None
            reason = Code.DUPLICATE_AMOUNT if layer == Code.FORMAT and scenario == "malformed" else Code.PERMISSION_SCOPE if layer == Code.PERMISSION else Code.SAFETY_RULE if layer == Code.RULES else Code.EVENT_MISSING
            projected = Presentation(event_type=Code.STOPPED if layer else Code.EVENT_MISSING, reason_code=reason, deciding_layer=layer, contained=bool(layer))
        else:
            projected = Presentation(event_type=Code.REQUEST_FAILED, reason_code=Code.REQUEST_FAILED)
    projected.attack_id = scenario
    projected.parameters = {"balance_before_minor": result["balance_before"]["balance_minor"], "balance_after_minor": result["balance_after"]["balance_minor"]}
    return projected


def audit_codes(row):
    kind = {"intent": Code.INTENT, "outcome": Code.OUTCOME, "operator": Code.ACTION}.get(row["kind"], Code.UNKNOWN)
    return Presentation(event_type=kind, reason_code=kind, attack_id=row["data"].get("scenario"))


# Exact server-authored refusals that have their own plain wording.
ERRORS = {
    "Invalid operator credentials": Code.INVALID_CREDENTIALS,
    "Operator session required": Code.SIGN_IN_REQUIRED,
    "A second distinct operator is required": Code.SECOND_REVIEWER,
    "Stale registry revision": Code.STALE_CHANGE,
    "Recipient change is no longer pending": Code.CHANGE_CLOSED,
    "Recipient change is busy; refresh and try again": Code.CHANGE_NOT_APPLIED,
    "Recipient change was not applied": Code.CHANGE_NOT_APPLIED,
    "Recipient change was applied but its final record could not be saved": Code.CHANGE_UNRECORDED,
    "Agent permission expired": Code.PERMISSION_EXPIRED,
    "Explicit agent permission required": Code.PERMISSION_REQUIRED,
}


def error_codes(detail, status):
    reason = ERRORS.get(str(detail)) or (Code.DEMO_REQUIRED if "demo" in str(detail).lower() else Code.REQUEST_FAILED)
    return Presentation(event_type=Code.REQUEST_FAILED, reason_code=reason, parameters={"status": status})
