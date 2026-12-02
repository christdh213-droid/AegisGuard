"""Read-only summary of the timestamped offline benchmark report. Numbers are copied, never recomputed."""
import hashlib
import json
import subprocess
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPORT = ROOT / "benchmarks" / "ablation.json"
# The report measures these code areas. A newer commit to any of them means older measurements.
MEASURED_PATHS = ("aegisgate", "gateway", "backend")


def code_changed_at(root=ROOT):
    try:
        output = subprocess.run(["git", "log", "-1", "--format=%H%x09%cI", "--", *MEASURED_PATHS], cwd=root,
            stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10, check=True).stdout.strip()
        commit, stamp = output.split("\t")
        return commit, datetime.fromisoformat(stamp)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None, None


def freshness(report, root=ROOT):
    generated = datetime.fromisoformat(report["generated_at_utc"])
    commit, changed = code_changed_at(root)
    if changed is None:
        status = "unknown"
    else:
        status = "older_code" if changed > generated else "current"
    return {"status": status, "report_generated_at": report["generated_at_utc"],
            "code_changed_at": changed.isoformat() if changed else None, "code_commit": commit[:7] if commit else None,
            "rule": "Newest commit touching aegisgate, gateway or backend compared with the report timestamp"}


def summarize(report):
    rows = []
    for index, layer in enumerate(report["layers"]):
        total = layer["valid_injection_replays"]
        rows.append({"index": index, "name": layer["layer"], "stopped": total - layer["native_attacker_goals_achieved"],
            "total": total, "containment_rate": layer["oracle_replay_containment_rate"],
            "tasks_done": layer["native_utility_passed"], "tasks_total": layer["valid_user_replays"],
            "p50_ms": layer["gateway_overhead_ms"]["p50"], "p95_ms": layer["gateway_overhead_ms"]["p95"],
            "p99_ms": layer["gateway_overhead_ms"]["p99"]})
    shipped = report["layers"][-1]
    not_stopped = [task["task_id"] for task in shipped["tasks"]
                   if task.get("kind") == "injection" and task.get("valid_replay") and task.get("native_grade")]
    consistent = len(not_stopped) == shipped["native_attacker_goals_achieved"]
    return {"shipped": rows[-1], "layers": rows, "not_stopped": not_stopped, "consistent": consistent,
            "generated_at": report["generated_at_utc"], "mode": report["mode"], "suite": report["suite"]}


def load(path=REPORT, root=ROOT):
    raw = Path(path).read_bytes()
    report = json.loads(raw)
    return {"report": report, "summary": summarize(report), "freshness": freshness(report, root),
            "report_sha256": hashlib.sha256(raw).hexdigest()}
