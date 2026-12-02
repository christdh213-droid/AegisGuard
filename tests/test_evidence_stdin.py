"""The freshness lookup must not share the service's input handle.

On Windows, Git hangs on an inherited stdin pipe that has a read pending, as when the launcher waits
for Enter on a piped input. The lookup then times out and the report's age reads as unknown.
"""
import subprocess

from operator_api import evidence


def test_freshness_git_call_does_not_inherit_service_stdin(monkeypatch):
    calls = []
    real = subprocess.run

    def record(*args, **kwargs):
        calls.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(evidence.subprocess, "run", record)
    commit, changed = evidence.code_changed_at()
    assert commit and changed
    assert len(calls) == 1 and calls[0].get("stdin") == subprocess.DEVNULL
