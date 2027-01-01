"""Run other programs so that none of them outlives the check."""

import os
import signal
import subprocess

groups = set()


def run(command, timeout=None, stderr=subprocess.PIPE, **options) -> subprocess.CompletedProcess:
    """Run a program to its end, then stop whatever it left behind."""
    with subprocess.Popen(
        command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=stderr, start_new_session=True, **options
    ) as program:
        groups.add(program.pid)
        try:
            output, errors = program.communicate(timeout=timeout)
        finally:
            stop(program.pid)
    return subprocess.CompletedProcess(command, program.returncode, output, errors)


def stop(group: int) -> None:
    groups.discard(group)
    try:
        os.killpg(group, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):  # already gone; macOS says it the second way
        pass


def stop_all() -> None:
    for group in list(groups):
        stop(group)
