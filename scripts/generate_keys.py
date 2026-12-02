"""Create local deployment secrets without putting private material in Git."""
import argparse
import secrets
import json
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path("secrets"))
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)
    def pair(private_name, public_name):
        private_path, public_path = args.directory/private_name, args.directory/public_name
        if private_path.exists():
            key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_path.read_text().strip()))
        else:
            if public_path.exists():
                raise SystemExit(f"Cannot recover missing private key for {public_name}; use a fresh directory")
            key = Ed25519PrivateKey.generate()
            with private_path.open("x", encoding="ascii") as handle:
                handle.write(key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw,
                    serialization.NoEncryption()).hex()+"\n")
        public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        if public_path.exists():
            if public_path.read_text().strip() != public:
                raise SystemExit(f"Existing key pair mismatch: {public_name}")
        else:
            with public_path.open("x", encoding="ascii") as handle:
                handle.write(public+"\n")
        return public
    pair("gateway-private.key", "backend-public.key")
    pair("biscuit-private.key", "biscuit-public.key")
    pair("audit-private.key", "audit-public.key")
    operator = pair("operator-private.key", "operator-public.key")
    secret = args.directory/"harness-secret.key"
    if not secret.exists():
        with secret.open("x", encoding="ascii") as handle:
            handle.write(secrets.token_urlsafe(32)+"\n")
    registry = args.directory/"approver-keys.json"
    if not registry.exists():
        with registry.open("x", encoding="ascii") as handle:
            json.dump({"operator": operator}, handle)
    print("Prepared backend envelope, Biscuit issuer, audit and distinct operator keys; preserved existing credentials.")
    print("Keep biscuit-private.key and operator-private.key on trusted issuer/operator hosts; neither is mounted into gateway.")


if __name__ == "__main__":
    main()
