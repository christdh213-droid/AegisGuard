"""Prepare local human operator credentials without overwriting existing secrets."""
import argparse
import json
import secrets
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from operator_api.auth import HUMANS, password_hash
from scripts.generate_keys import main as base_keys


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path("secrets"))
    args = parser.parse_args()
    # Existing M1 key generation is idempotent and preserves deployed key pairs.
    base_keys()
    root = args.directory
    registry_path = root / "approver-keys.json"
    registry = json.loads(registry_path.read_text())
    passwords_path = root / "operator-passwords.json"
    passwords = json.loads(passwords_path.read_text()) if passwords_path.exists() else {}
    instructions_path = root / "operator-login.local.json"
    instructions = json.loads(instructions_path.read_text()) if instructions_path.exists() else {}
    for operator in sorted(HUMANS):
        private_path = root / (operator + "-private.key")
        if private_path.exists():
            key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(private_path.read_text().strip()))
        else:
            key = Ed25519PrivateKey.generate()
            private_path.write_text(key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption()).hex() + "\n")
        registry[operator] = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
        if operator not in passwords:
            password = secrets.token_urlsafe(18)
            passwords[operator] = password_hash(password)
            instructions[operator] = password
    registry_path.write_text(json.dumps(registry, indent=2) + "\n")
    passwords_path.write_text(json.dumps(passwords, indent=2) + "\n")
    if instructions:
        instructions_path.write_text(json.dumps(instructions, indent=2) + "\n")
    print("Prepared human operator credentials; local login details are in ignored secrets/operator-login.local.json.")


if __name__ == "__main__":
    main()
