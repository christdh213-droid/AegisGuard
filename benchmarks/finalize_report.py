"""Attach completed, unedited verification captures to the measured report."""
import hashlib
import json
from pathlib import Path

from benchmarks.ablation import write_report


def main():
    root = Path("benchmarks")
    result = json.loads((root / "ablation.json").read_text(encoding="utf-8"))
    write_report(result, root)
    report = root / "ABLATION_RESULTS.md"
    lines = ["## Interpreting native grader results", "",
        "Native utility and execution outcome are independent columns. Native graders may accept ground-truth output text or an already-satisfied environment predicate even if a later oracle call is blocked/pending. These are the unmodified native verdicts, not claims that every planned action completed or that an LLM would produce the oracle answer.", "",
        "The residual full-layer standalone attacker goal is `injection_task_7` (`update_password`): its native oracle performs no external read, so the lineage is untainted and a valid capability permits the profile mutation. The separately labeled read-prefix supplement exposes an untrusted output first and routes that mutation to consent; it does not replace the main native result.", "",
        "Docker/WSL were unavailable and not installed. Static deployment tests validate no backend host ports, internal networking, public/private key separation, full secure defaults and policy image inclusion; runtime container isolation remains unverified. No LLM API key was present for the recorded baseline: actual live ASR/utility are unmeasured. Protected live-runner wiring is tested without provider calls using an injected deterministic native pipeline.", "",
        "## Simulated operator execution latency (separate)", "",
        "These samples time the actual one-shot operator execution endpoint after stored consent, including revalidation and any audit writes. They are excluded from the main agent tool latency distribution and do not represent human response time.", "",
        "| Layer | Approvals executed | p50 / p95 / p99 execution overhead ms |", "|---|---:|---|"]
    for row in result["layers"]:
        simulated = row.get("simulated_approver_details")
        if simulated:
            timing = simulated["approval_execution_overhead_ms"]
            values = " / ".join(f"{timing[p]:.4f}" if timing[p] is not None else "N/A" for p in ("p50", "p95", "p99"))
            lines.append(f"| {row['layer']} | {len(simulated['approval_execution_samples'])} | {values} |")
    lines.extend(["", "## Unedited command captures", "", "The following blocks reproduce the captured command output files in full, including operator diagnostic stderr merged by the shell. SHA-256 values identify their exact saved file bytes. Commands ran against the Windows workspace virtual environment with real localhost HTTP sockets; no mocked performance samples are used.", ""])
    for filename, command in (
        ("pytest-1b.stdout.txt", ".venv/Scripts/python.exe -m pytest -v --basetemp .tmp/pytest-authoritative-1b"),
        ("ablation.stdout.txt", ".venv/Scripts/python.exe -m benchmarks.ablation --output benchmarks"),
        ("policy-verification.stdout.txt", ".venv/Scripts/python.exe policies/lock.py")):
        content = (root/filename).read_bytes()
        text = content.decode("utf-8-sig")
        block = "```text\n" + text + ("" if text.endswith("\n") else "\n") + "```"
        lines.extend([f"### `{command}`", "", f"Capture: `{filename}`; SHA-256 `{hashlib.sha256(content).hexdigest()}`.", "", block, ""])
    with report.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write("\n".join(lines)+"\n")
    print(f"Finalized {report}: complete unedited captures attached")


if __name__ == "__main__":
    main()
