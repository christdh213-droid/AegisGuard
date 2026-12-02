"""Verify every signed audit record and an optional external head checkpoint."""
import argparse
from pathlib import Path
from aegisgate.audit import AuditError, verify

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--public-key-file", "--root-key-file", dest="public_key_file", type=Path, required=True, help="Ed25519 public key hex file")
    parser.add_argument("--expected-head")
    args = parser.parse_args()
    try:
        print(verify(args.path, args.public_key_file.read_text().strip(), args.expected_head))
    except (AuditError, OSError, ValueError) as exc:
        parser.exit(1, f"audit verification failed: {exc}\n")

if __name__ == "__main__":
    main()
