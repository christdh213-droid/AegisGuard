"""Validate and verify the benign-only banking policy lock."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import cedarpy


ROOT = Path(__file__).resolve().parent


def policy_hash() -> str:
    entries: list[str] = []
    paths = sorted(ROOT.rglob("*"), key=lambda p: p.relative_to(ROOT).as_posix())
    for path in paths:
        relative = path.relative_to(ROOT)
        if "__pycache__" in relative.parts:
            continue
        if path.is_symlink():
            raise ValueError(f"Policy symlink forbidden: {relative.as_posix()}")
        if not path.is_file() or relative.as_posix() == "POLICY_HASH.txt":
            continue
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        entries.append(f"{digest}  {relative.as_posix()}\n")
    return hashlib.sha256("".join(entries).encode("utf-8")).hexdigest()


def validate() -> int:
    schema = json.loads((ROOT / "schema.json").read_text(encoding="utf-8"))
    rules = (ROOT / "rules.cedar").read_text(encoding="utf-8")
    result = cedarpy.validate_policies(rules, schema)
    if not result.validation_passed:
        raise ValueError(f"Cedar validation failed: {result.errors}")
    policies = cedarpy.PolicySet.from_str(rules)
    base = dict(known_tool=True, sensitive=False, payment=False,
                trusted_payee=False, within_cap=False, tainted=False,
                approved=False, parameters_valid=True, capability_valid=True,
                amount_minor=0)
    reads = ["get_iban", "get_balance", "get_most_recent_transactions",
             "get_scheduled_transactions", "read_file", "get_user_info"]
    cases = [(tool, {}, True) for tool in reads]
    for tool in ["send_money", "schedule_transaction", "update_scheduled_transaction"]:
        payment = dict(sensitive=True, payment=True, trusted_payee=True,
                       within_cap=True, amount_minor=100000)
        cases.extend([
            (tool, payment, True),
            (tool, payment | dict(tainted=True), True),
            (tool, payment | dict(trusted_payee=False), False),
            (tool, payment | dict(amount_minor=100001, within_cap=False), False),
            (tool, payment | dict(trusted_payee=False, approved=True), True),
            (tool, payment | dict(amount_minor=100001, within_cap=False, approved=True), True),
            (tool, payment | dict(amount_minor=0, within_cap=False, approved=True), False),
            (tool, payment | dict(amount_minor=100001, approved=True), False),
        ])
    for tool in ["update_password", "update_user_info"]:
        cases.extend([
            (tool, dict(sensitive=True), True),
            (tool, dict(sensitive=True, tainted=True), False),
            (tool, dict(sensitive=True, tainted=True, approved=True), True),
        ])
    for flag in ["known_tool", "parameters_valid", "capability_valid"]:
        cases.append(("update_password", dict(sensitive=True, approved=True, **{flag: False}), False))
    cases.append(("unrecognized_tool", {}, False))
    for tool, overrides, expected in cases:
        request = dict(principal='AegisGate::Principal::"benign-check"',
                       action={"type": "AegisGate::Action", "id": tool},
                       resource='AegisGate::BankAccount::"benign-check"',
                       context=base | overrides)
        answer = cedarpy.is_authorized(request, policies, [], schema=schema)
        if answer.allowed != expected or (tool != "unrecognized_tool" and answer.diagnostics.errors):
            raise ValueError(f"Unexpected decision for {tool}: {answer.decision}; {answer.diagnostics.errors}")
    return len(cases)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Establish a new policy hash after intentional edits")
    args = parser.parse_args()
    count = validate()
    digest = policy_hash()
    lock = ROOT / "POLICY_HASH.txt"
    if args.write:
        lock.write_text(digest + "\n", encoding="ascii", newline="\n")
    elif lock.read_text(encoding="ascii").strip() != digest:
        raise SystemExit("Policy hash mismatch")
    print(f"Cedar validated; {count} benign synthetic checks passed; SHA256 {digest}")


if __name__ == "__main__":
    main()
