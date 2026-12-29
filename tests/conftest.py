"""Shared pytest setup for chatlib's tests (C7).

One test run at a time may use tests/scratch (X10): a second run at once (e.g. VS Code's Testing
panel and a terminal) would delete the first one's scratch folders. The lock is an OS-level file
lock, so a crashed or killed run never leaves it behind. Within a run, pytest-xdist spreads the
tests over several processes; each test has its own folder, tests/scratch/<test file>/<test>/.
"""

import hashlib
import os
import re
import shutil
from pathlib import Path

import pytest

import chatlib
from helpers import (
    CHATS,
    MARKER,
    RELEASE,
    SCRATCH,
    TAGS,
    Fake,
    Library,
    Real,
    compat_entry,
    make_app,
    make_library,
    make_real,
    make_source,
    make_venv,
)


def scratch_of(module: object) -> Path:
    return SCRATCH / module.__name__.removeprefix("test_")


_lock = None


def pytest_configure(config: pytest.Config) -> None:
    """Take the lock in the main process; xdist's worker processes work under it."""
    global _lock
    if hasattr(config, "workerinput"):
        return
    SCRATCH.mkdir(parents=True, exist_ok=True)
    _lock = open(SCRATCH / ".lock", "a+b")  # noqa: SIM115  (held open for the whole run)
    try:
        if os.name == "nt":  # Windows: msvcrt; other systems use fcntl below
            import msvcrt

            _lock.seek(0)
            msvcrt.locking(_lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(_lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        _lock.close()
        pytest.exit("Another test run is using tests/scratch: wait for it to finish, then run again.", returncode=3)


# The longest tests: they come first, so that the processes finish at about the same time
SLOW = ("test_killed_before", "test_every_command_can_be_cut_off", "test_from_a_real_command_line", "test_chats_are_added_complete",
        "test_a_restore_can_be_cut_off", "test_random")  # fmt: skip


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    items.sort(key=lambda item: not item.name.startswith(SLOW))


def pytest_unconfigure() -> None:
    if _lock is not None and not _lock.closed:
        _lock.close()  # closing the file releases the lock


@pytest.fixture
def scratch(request: pytest.FixtureRequest) -> Path:
    """tests/scratch/<test file>/<test name>-<hash>/, emptied first, but only if it carries the marker file."""
    # Windows: paths over 260 characters fail unless long paths are enabled (Windows 10 and 11
    # alike), so the test's name is cut short: chat file names alone can take 134 characters.
    readable = re.sub(r"[^A-Za-z0-9_-]+", "-", request.node.name.removeprefix("test_"))[:16]
    folder = scratch_of(request.module) / f"{readable}-{hashlib.sha1(request.node.name.encode()).hexdigest()[:6]}"
    if folder.exists():
        if not (folder / MARKER).exists():
            pytest.fail(f"Refusing to delete {folder}: it has no {MARKER} marker")
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    (folder / MARKER).write_text("Scratch folder made by chatlib's tests. Safe to delete.\n", encoding="utf-8")
    return folder


@pytest.fixture
def fake(scratch: Path) -> Fake:
    base = scratch / "base"
    base.mkdir()
    app = make_app(scratch / "app")
    source = make_source(base / "tagstudio-src" / RELEASE)
    make_venv(base / ".venvs" / RELEASE, source)
    library = make_library(scratch / "library")
    settings = {
        "format": 1,
        "library_dir": None,
        "dev_library_dir": "dev-libraries/dev-1",
        "app_install_dir": app.as_posix(),
        "source_root": "tagstudio-src",
        "venv_root": ".venvs",
        "active": RELEASE,
    }
    chatlib.write_json(base / "settings.json", settings)
    chatlib.write_json(base / "compat.json", {"format": 1, "tested": [compat_entry()]})
    return Fake(scratch, base, app, library)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach GitHub: the real lookup fails the test if anything calls it."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(chatlib, "fetch_github_releases", refuse)
    monkeypatch.setattr(chatlib.urllib.request, "urlopen", refuse)


@pytest.fixture(scope="module")
def empty_library(request: pytest.FixtureRequest) -> Path:
    """One empty library per test file (and process), made by `init` with TagStudio's real code; tests get copies."""
    folder = scratch_of(request.module) / f"empty-library-{os.environ.get('PYTEST_XDIST_WORKER', 'main')}"
    if folder.exists():
        assert (folder / MARKER).exists(), f"{folder} has no {MARKER} marker"
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    (folder / MARKER).write_text("Scratch folder made by chatlib's tests. Safe to delete.\n", encoding="utf-8")
    setup = make_real(folder)
    report = chatlib.run_init(setup.base, library=setup.library)
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    return setup.library


@pytest.fixture
def real(scratch: Path, empty_library: Path) -> Real:
    """A real, empty library, as `init` makes it, with TagStudio's real code."""
    setup = make_real(scratch)
    shutil.copytree(empty_library, setup.library)
    return setup


@pytest.fixture
def lib(real: Real) -> Library:
    """Four tags and three chats, synced once."""
    library = Library(real)
    library.put(TAGS, CHATS)
    library.sync_ok()
    return library
