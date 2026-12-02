"""Typed browser request contracts; unknown fields are rejected."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, JsonValue
from operator_api.presentation import Presentation


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    username: str
    password: str = Field(max_length=1024)


class Decline(Input):
    freeze_lineage: bool = False


class Protection(Input):
    mode: Literal["enforce", "pass_through"]


class TTL(Input):
    profile: Literal["standard", "demo", "test"]


class Simulation(Input):
    memo: str | None = Field(default=None, max_length=8192)


class Mint(Input):
    tools: list[str] = Field(min_length=1)
    cap_minor: int = Field(ge=0, le=2**53 - 1)


class Payee(Input):
    operation: Literal["upsert", "delete"]
    iban: str = Field(min_length=1, max_length=128)
    display_name: str | None = Field(default=None, max_length=200)
    expected_revision: int = Field(ge=0)


class Session(BaseModel):
    operator: str
    display_name: str | None = None  # presentation only; `operator` stays the identity
    expires_at: float
    csrf_token: str | None = None


class Verification(BaseModel):
    passed: bool | None
    status: Literal["verified", "mismatch", "could_not_run", "not_run"] | None = None
    verified_records: int
    verified_at: float | None
    diagnostic: str | None = None
    checkpoint: dict | None = None
    head: str | None = None


class Status(BaseModel):
    security_state: Literal["Integrity check failed", "Offline", "Protection off", "Needs review", "Secure"]
    mode: str
    demo_mode: bool
    test_mode: bool
    gateway: bool
    bank: bool
    latency_ms: float | None
    verification: Verification
    pending_count: int
    server_time: float
    policy_hash: str | None
    policy_verified: bool | None = None
    approval_ttl_seconds: float | None = None
    approval_ttl_profile: Literal["standard", "demo", "test"] | None = None


class Account(BaseModel):
    run_id: str
    iban: str
    balance_minor: int
    balance: str
    accounting_mode: str
    accounting_note: str


class LayerEvent(BaseModel):
    sequence: int
    occurred_at: float
    request_id: str | None
    run_id: str
    layer: str
    phase: str
    outcome: str


class Review(BaseModel):
    presentation: Presentation | None = None
    approval_id: str
    nonce: str
    expiry_ts: float
    payload_sha256: str
    status: str
    lineage_id: str
    requester_id: str
    method: str
    path: str
    result: JsonValue
    canonical_body: str
    canonical_request: dict[str, JsonValue]
    effective_request: dict[str, JsonValue]
    run_id: str
    tool: str
    reasons: list[str]
    taint_origin: dict[str, JsonValue] | None
    policy_hash: str
    signing_note: str


class ReviewDetail(Review):
    current_balance_minor: int
    projected_balance_minor: int
    amount_minor: int
    recipient_registered: bool
    recipient_name: str | None
    owasp_asi: list[str]


class Reviews(BaseModel):
    reviews: list[Review]
    server_time: float


class ApprovalResult(BaseModel):
    presentation: Presentation | None = None
    gateway_http_status: int
    outcome: Literal["completed", "blocked", "error"]
    result: JsonValue


class DeclineResult(BaseModel):
    presentation: Presentation | None = None
    status: Literal["declined"]
    lineage_frozen: bool


class PayeeRecord(BaseModel):
    iban: str
    display_name: str | None
    revision: int


class PayeeProposal(Payee):
    id: str
    requested_by: str
    status: str


class MintResult(BaseModel):
    minted: bool
    warning: str


class Capabilities(BaseModel):
    tools: dict[str, dict[str, JsonValue]]
    allowed_tools: list[str]
    cap_minor: int | None
    permission_state: Literal["none", "active", "expired"]
    permission_expires_at: float | None
    cedar_autonomous_threshold_minor: int
    payees: list[PayeeRecord]
    proposals: list[PayeeProposal]


class AuditRecord(BaseModel):
    presentation: Presentation | None = None
    sequence: int
    previous_hash: str
    kind: str
    payload_sha256: str
    data: dict[str, JsonValue]
    record_hash: str
    signature: str


class AuditRecords(BaseModel):
    records: list[AuditRecord]
    verification: Verification
    total: int
    offset: int
    limit: int | None = None


class SimulationResult(BaseModel):
    presentation: Presentation | None = None
    run_id: str
    request_id: str | None = None
    gateway_http_status: int
    outcome: str
    layers: list[LayerEvent]
    balance_before: Account
    balance_after: Account
    accounting_mode: str
    approval_id: str | None = None
    diagnostic: JsonValue = None


class TamperCase(BaseModel):
    case: Literal["row_edit", "tail_deletion"]
    detected_without_reference: bool
    detected_with_reference: bool
    diagnostic: str


class TamperResult(BaseModel):
    tamper_detected: bool
    diagnostic: str
    cases: list[TamperCase]
    reference: dict[str, JsonValue]
    copies_removed: bool
    live_head_before: str
    live_head_after: str
    live_verification: Verification


class IsolationEvidence(BaseModel):
    bank_host: str | None
    bank_port: int | None
    unsigned_status: int | None
    operator_reaches_bank: bool | None
    error: str | None = None
    checked_at: float | None = None


class Isolation(BaseModel):
    mode: Literal["local", "network", "unknown"]
    evidence: IsolationEvidence


class PreflightCheck(BaseModel):
    id: Literal["connection", "demo_mode", "shield", "records", "rules", "reviews", "isolation"]
    state: Literal["pass", "fail", "unknown"]


class Preflight(BaseModel):
    ready: bool
    checked_at: float
    demo_mode: bool
    test_mode: bool
    checks: list[PreflightCheck]
    isolation: Isolation


class EvidenceLayer(BaseModel):
    index: int
    name: str
    stopped: int
    total: int
    containment_rate: float
    tasks_done: int
    tasks_total: int
    p50_ms: float
    p95_ms: float
    p99_ms: float


class EvidenceSummary(BaseModel):
    shipped: EvidenceLayer
    layers: list[EvidenceLayer]
    not_stopped: list[str]
    consistent: bool
    generated_at: str
    mode: str
    suite: str


class Freshness(BaseModel):
    status: Literal["current", "older_code", "unknown"]
    report_generated_at: str
    code_changed_at: str | None
    code_commit: str | None
    rule: str


class Evidence(BaseModel):
    report: dict[str, JsonValue]
    summary: EvidenceSummary
    freshness: Freshness
    report_sha256: str
    limitations: list[str]
    presentation: list[Presentation]
