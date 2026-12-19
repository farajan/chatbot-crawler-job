"""
Run a command as a child process with a hard timeout.

The child gets its own process group and the whole group is killed at the end, so programs the child started
(e.g. antiword) never outlive it.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import signal
from asyncio.subprocess import PIPE, Process

_STDERR_TAIL_CHARACTERS = 500


class ChildProcessFailed(Exception):
    """The child timed out, was killed by a signal or exited with an error."""


async def run_child_process(command: list[str], input_data: bytes, env: dict[str, str], timeout_seconds: float) -> bytes:
    """Returns what the child wrote to stdout."""
    process = await asyncio.create_subprocess_exec(
        *command, stdin=PIPE, stdout=PIPE, stderr=PIPE, env=env, start_new_session=True
    )
    try:
        stdout, stderr = await _communicate(process, input_data, timeout_seconds)
    finally:
        await _kill_process_group(process)
    _check_exit_code(process.returncode, stderr)
    return stdout


async def _communicate(process: Process, input_data: bytes, timeout_seconds: float) -> tuple[bytes, bytes]:
    try:
        async with asyncio.timeout(timeout_seconds):
            return await process.communicate(input_data)
    except TimeoutError:
        raise ChildProcessFailed(f"timed out after {timeout_seconds:.0f} s") from None


async def _kill_process_group(process: Process) -> None:
    # The group is gone when the child and everything it started have already exited
    with contextlib.suppress(ProcessLookupError, PermissionError):
        os.killpg(process.pid, signal.SIGKILL)
    await process.wait()


def _check_exit_code(returncode: int, stderr: bytes) -> None:
    if returncode < 0:
        raise ChildProcessFailed(f"killed by {_signal_name(-returncode)}{_tail(stderr)}")
    if returncode > 0:
        raise ChildProcessFailed(f"exited with code {returncode}{_tail(stderr)}")


def _signal_name(number: int) -> str:
    try:
        return signal.Signals(number).name  # SIGKILL usually means out of memory
    except ValueError:
        return f"signal {number}"


def _tail(stderr: bytes) -> str:
    text = stderr.decode("utf-8", errors="replace").strip()
    return f": ...{text[-_STDERR_TAIL_CHARACTERS:]}" if text else ""
