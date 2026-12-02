"""Print the verified head hash of a ledger without modifying it (read-only open)."""
import json
import sys
from pathlib import Path

from aegisgate.audit import AuditError, read_snapshot


def main(path="secrets/audit.sqlite3", public_key_file="secrets/audit-public.key"):
    rows, head, error = read_snapshot(path, Path(public_key_file).read_text().strip())
    print(json.dumps({"path": path, "records": len(rows), "head": head, "error": None if error is None else type(error).__name__ + ": " + str(error)}))
    return 0 if error is None else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:3]))
