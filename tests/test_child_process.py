"""
The child process runner with real processes: tiny Python programs stand in for an extraction that hangs or crashes.
"""
import asyncio
import os
import sys
import time

import pytest

from app.document.child_process import ChildProcessFailed, run_child_process

ENV = {"PATH": os.environ["PATH"]}


def run(code: str, timeout_seconds: float = 10, input_data: bytes = b"") -> bytes:
    return asyncio.run(run_child_process([sys.executable, "-c", code], input_data, ENV, timeout_seconds))


def test_returns_stdout():
    assert run("import sys; sys.stdout.write(sys.stdin.read().upper())", input_data=b"pes") == b"PES"


def test_hanging_child_is_killed_after_timeout():
    started = time.monotonic()

    with pytest.raises(ChildProcessFailed, match="timed out"):
        run("while True: pass", timeout_seconds=1)

    assert time.monotonic() - started < 5


def test_programs_started_by_the_child_are_killed_too(tmp_path):
    pid_file = tmp_path / "grandchild.pid"
    code = (
        "import subprocess, sys, time;"
        "p = subprocess.Popen(['sleep', '300']);"
        f"open({str(pid_file)!r}, 'w').write(str(p.pid));"
        "time.sleep(300)"
    )

    with pytest.raises(ChildProcessFailed, match="timed out"):
        run(code, timeout_seconds=2)

    grandchild_pid = int(pid_file.read_text())
    time.sleep(0.2)
    assert not _is_running(grandchild_pid)


def test_crash_is_reported_with_the_signal():
    with pytest.raises(ChildProcessFailed, match="killed by SIGABRT"):
        run("import os; os.abort()")


def test_error_exit_is_reported_with_stderr():
    with pytest.raises(ChildProcessFailed, match="exited with code 3: ...broken"):
        run("import sys; sys.stderr.write('broken'); sys.exit(3)")


def _is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A killed process may stay a zombie until its parent (here PID 1 or launchd) reaps it
    status = os.popen(f"ps -o stat= -p {pid}").read().strip()
    return bool(status) and not status.startswith("Z")
