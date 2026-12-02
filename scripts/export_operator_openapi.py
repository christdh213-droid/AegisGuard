"""Export operator OpenAPI without a running service or deployment credentials."""
import argparse
import json
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from operator_api.app import Config, create_app
from operator_api.auth import HUMANS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    config = Config("http://127.0.0.1:8000", "schema-export-no-live-credential", private, public,
                    {name: key for name in HUMANS}, {name: "disabled" for name in HUMANS})
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(create_app(config).openapi(), indent=2), encoding="utf-8")
    print(f"Exported operator OpenAPI to {args.output}")


if __name__ == "__main__":
    main()
