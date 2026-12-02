"""Review escaped canonical consent, then sign and execute it once in the gateway."""
import argparse
import base64
import json
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from aegisgate.approvals import signing_bytes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("approval_id")
    parser.add_argument("--gateway", default="http://127.0.0.1:8000")
    parser.add_argument("--harness-secret-file", type=Path, required=True)
    parser.add_argument("--approver-id", required=True)
    parser.add_argument("--private-key-file", type=Path, required=True)
    parser.add_argument("--execute", action="store_true", help="Sign and execute the reviewed stored request")
    args = parser.parse_args()
    headers = {"authorization": "Bearer " + args.harness_secret_file.read_text().strip()}
    with httpx.Client(base_url=args.gateway, timeout=30, trust_env=False) as client:
        response = client.get(f"/operator/approvals/{args.approval_id}", headers=headers)
        response.raise_for_status()
        record = response.json()
        # Gateway display already neutralizes HTML/control strings; ASCII JSON adds terminal escaping.
        print(json.dumps(record, ensure_ascii=True, indent=2))
        if not args.execute:
            return
        key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(args.private_key_file.read_text().strip()))
        signature = key.sign(signing_bytes(record["method"], record["path"], record["payload_sha256"],
                                          record["nonce"], record["expiry_ts"]))
        response = client.post(f"/operator/approvals/{args.approval_id}/approve", json={
            "approver_id": args.approver_id, "signature": base64.b64encode(signature).decode("ascii"),
            "payload_sha256": record["payload_sha256"]})
        response.raise_for_status()
        print(json.dumps(response.json(), ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
