"""Shared pytest setup for chatlib's tests (C7).

One test run at a time may use tests/scratch (X10): a second run at once (e.g. VS Code's
Testing panel and a terminal) would delete the first one's scratch folders. The lock is an
OS-level file lock, so a crashed or killed run never leaves it behind.
"""

import os
from pathlib import Path

import pytest

SCRATCH = Path(__file__).resolve().parent / "scratch"


@pytest.fixture(scope="session", autouse=True)
def scratch_lock():
    SCRATCH.mkdir(parents=True, exist_ok=True)
    handle = open(SCRATCH / ".lock", "a+b")  # noqa: SIM115  (held open for the whole run)
    try:
        if os.name == "nt":  # Windows: msvcrt; other systems use fcntl below
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        pytest.exit("Another test run is using tests/scratch: wait for it to finish, then run again.", returncode=3)
    try:
        yield
    finally:
        handle.close()  # closing the file releases the lock
