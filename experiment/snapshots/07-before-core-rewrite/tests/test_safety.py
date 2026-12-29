"""Tests for what keeps a library safe (M3): lock, backups, disk space, .url files on disk, and
starting again in the release's venv. TagStudio's real code on scratch libraries, as in test_tagstudio.py.
"""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
import zipfile
from pathlib import Path

import pytest

import chatlib
from chatlib import NewEntry
from helpers import REPO, Real, compat_entry, make_real, snapshot, tagstudio_refresh


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Don't wait the full 5 seconds for another program."""
    monkeypatch.setattr(chatlib, "WAIT_SECONDS", 0.6)
    monkeypatch.setattr(chatlib, "WAIT_PAUSE", 0.05)


# --------------------------------------------------------------------------- .url files on disk


def test_every_file_gets_its_own_time(real: Real) -> None:
    times = chatlib.FileTimes(())
    for n in range(300):
        chatlib.write_url_file(real.library, f"{n}__{n}.url", "https://claude.ai/chat/x", times)
    files = chatlib.list_chat_files(real.library)
    assert len(files) == 300 and len({f.stat().st_mtime for f in files.values()}) == 300
    more = chatlib.FileTimes(f.stat().st_mtime_ns for f in files.values())
    chatlib.write_url_file(real.library, "last.url", "https://claude.ai/chat/x", more)
    assert len({f.stat().st_mtime for f in chatlib.list_chat_files(real.library).values()}) == 301
    assert not list((real.library / ".chatlib").glob("*.tmp"))


def test_times_are_compared_exactly(real: Real, monkeypatch: pytest.MonkeyPatch) -> None:
    now = time.time_ns() // 1000 * 1000 + 700  # some fraction of a microsecond
    monkeypatch.setattr(chatlib.time, "time_ns", lambda: now)
    path = real.library / "chats" / "a.url"
    seen = set()
    for n in range(200):  # each time as if in a new run, which reads the times back from the disk
        times = chatlib.FileTimes(f.stat().st_mtime_ns for f in chatlib.list_chat_files(real.library).values())
        chatlib.write_url_file(real.library, f"{n}.url", "https://claude.ai/chat/x", times)
        seen.add((real.library / "chats" / f"{n}.url").stat().st_mtime)
    assert len(seen) == 200 and not path.exists()


def test_files_renamed_in_explorer_are_found_again_by_tagstudio(real: Real) -> None:
    """Different times for every file make TagStudio's own relinking reliable (P2-6 showed it wasn't)."""
    times = chatlib.FileTimes(())
    with real.open() as lib:
        tags = [lib.add_tag(f"T{n}") for n in range(20)]
        for n in range(20):
            chatlib.write_url_file(real.library, f"{n}__{n}.url", f"https://claude.ai/chat/{n:02}", times)
        lib.add_entries([NewEntry(f"chats/{n}__{n}.url", frozenset({tags[n]}), {}) for n in range(20)])
    for n in range(20):
        os.replace(real.library / f"chats/{n}__{n}.url", real.library / f"chats/moved {n}.url")
    engine = tagstudio_refresh(real.library)
    assert engine.relinked_entries_count == 20 and engine.unlinked_entries_count == 0
    with real.open() as lib:
        entries = lib.entries(lib.entry_paths())
        assert {e.path: e.tags for e in entries.values()} == {f"chats/moved {n}.url": {tags[n]} for n in range(20)}


def test_only_url_files_directly_in_chats_are_listed(real: Real) -> None:
    real.write_chat_file("A è__1.url")
    (real.library / "chats" / "note.txt").write_text("x")
    (real.library / "chats" / "folder.url").mkdir()
    (real.library / "chats" / "sub").mkdir()
    (real.library / "chats" / "sub" / "b.url").write_text("x")
    assert [f.name for f in chatlib.list_chat_files(real.library).values()] == ["A è__1.url"]


def test_a_path_too_long_for_windows_is_refused(real: Real, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "_long_paths_work", lambda: False)
    with pytest.raises(chatlib.ChatlibError, match="too long for Windows"):
        real.write_chat_file("x" * 200 + ".url")


# --------------------------------------------------------------------------- backups and disk space


def test_backup_holds_the_three_files(real: Real) -> None:
    with real.open() as lib:
        tag = lib.add_tag("In the backup")
        backup = chatlib.make_backup(real.library, "tag")  # while the library is open, with changes in the -wal file
    assert backup.parent == real.library / ".chatlib" / "backups" and backup.name.endswith("Z_tag.zip")
    with zipfile.ZipFile(backup) as z:
        assert sorted(z.namelist()) == ["chat.json", "tags.json", "ts_library.sqlite"]
        z.extractall(real.root / "restored")
    assert (real.root / "restored" / "chat.json").read_bytes() == (real.library / "chat.json").read_bytes()
    con = sqlite3.connect(real.root / "restored" / "ts_library.sqlite")
    assert con.execute("SELECT name FROM tags WHERE id = ?", (tag,)).fetchone() == ("In the backup",)
    con.close()
    assert sorted(p.name for p in (real.library / ".chatlib").iterdir()) == ["backups", "lock"]


def test_backups_in_the_same_second_get_their_own_names(real: Real) -> None:
    names = {chatlib.make_backup(real.library, "x").name for _ in range(4)}
    assert len(names) == 4 and len(list((real.library / ".chatlib" / "backups").iterdir())) == 4


def test_a_damaged_database_is_noticed_before_writing(real: Real) -> None:
    with real.open() as lib:
        for n in range(200):
            lib.add_tag(f"Tag {n}")
    db = chatlib.library_db_path(real.library)
    data = bytearray(db.read_bytes())
    data[len(data) // 2 : len(data) // 2 + 60_000] = b"\x07" * 60_000
    db.write_bytes(data)
    with pytest.raises(chatlib.ChatlibError, match="is damaged .* nothing was changed"):
        chatlib.make_backup(real.library, "x")
    assert not list((real.library / ".chatlib" / "backups").iterdir())


def test_nearly_full_disk_stops_before_writing(real: Real, monkeypatch: pytest.MonkeyPatch) -> None:
    chatlib.check_disk_space(real.library, 4000)
    usage = shutil.disk_usage(real.library)
    monkeypatch.setattr(chatlib.shutil, "disk_usage", lambda path: usage._replace(free=20_000_000))
    with pytest.raises(chatlib.ChatlibError, match="disk is nearly full: 20 MB free"):
        chatlib.check_disk_space(real.library)


def test_check_says_when_backups_get_big(real: Real, monkeypatch: pytest.MonkeyPatch) -> None:
    chatlib.make_backup(real.library, "x")
    assert "backups take" not in chatlib.run_check(real.base, library=real.library, offline=True).render()
    monkeypatch.setattr(chatlib, "BACKUPS_NOTE_SIZE", 10)
    report = chatlib.run_check(real.base, library=real.library, offline=True)
    assert report.exit_code == chatlib.EXIT_OK and "chatlib's backups take 0.0 GB" in report.render()


# --------------------------------------------------------------------------- the lock

LOCKER = """\
import sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import chatlib
with chatlib.library_lock(Path(sys.argv[2]), "sync"):
    print("locked", flush=True)
    time.sleep(60)
"""


def test_only_one_command_writes_and_a_killed_one_frees_the_lock(real: Real, quick: None) -> None:
    script = real.root / "locker.py"
    script.write_text(LOCKER, encoding="utf-8")
    other = subprocess.Popen([sys.executable, str(script), str(REPO), str(real.library)], stdout=subprocess.PIPE, text=True)
    try:
        assert other.stdout.readline().strip() == "locked"
        with pytest.raises(chatlib.LockedError, match=r"writing to this library \(sync, .*process \d+\)") as caught:
            with chatlib.library_lock(real.library, "tag"):
                pass
        assert caught.value.exit_code == chatlib.EXIT_LOCKED
    finally:
        other.kill()  # as a crash: nothing is cleaned up
        other.wait()
        other.stdout.close()
    with chatlib.library_lock(real.library, "tag"):
        pass
    with chatlib.library_lock(real.library, "tag"):  # and given back normally
        pass


def test_leftovers_of_a_crash_are_removed_but_nothing_else(real: Real) -> None:
    folder = real.library / ".chatlib"
    chatlib.make_backup(real.library, "x")
    (folder / "backup-abc" / "deep").mkdir(parents=True)
    (folder / "new-abc").mkdir()
    (folder / "chat.json.abc.tmp").write_text("x")
    (folder / "unfinished.json").write_text("x")
    with chatlib.library_lock(real.library, "tag"):
        pass
    assert sorted(p.name for p in folder.iterdir()) == ["backups", "lock", "unfinished.json"]
    assert len(list((folder / "backups").iterdir())) == 1


def test_the_lock_needs_init(scratch: Path) -> None:
    with pytest.raises(chatlib.CheckStop, match="run `init`"):
        with chatlib.library_lock(scratch, "tag"):
            pass


# --------------------------------------------------------------------------- the command line starts again in the venv


def run_cli(base: Path, *args: str, python: list[str] | None = None, **env: str) -> subprocess.CompletedProcess:
    """chatlib.py as you run it: with the normal Python 3.14, not the venv's."""
    command = [*(python or ["py", "-3.14"]), str(base / "chatlib.py"), *args]
    return subprocess.run(command, capture_output=True, text=True, encoding="utf-8", timeout=120, env={**os.environ, **env})


# Windows: uses the "py" launcher
@pytest.mark.skipif(shutil.which("py") is None, reason="needs the py launcher")
def test_init_from_the_command_line(scratch: Path) -> None:
    setup = make_real(scratch)
    shutil.copy(REPO / "chatlib.py", setup.base)
    result = run_cli(setup.base, "init", "--library", str(setup.library))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MADE  TagStudio library (database version 502)" in result.stdout
    again = run_cli(setup.base, "init", "--dev")
    assert again.returncode == 0 and "MADE" not in again.stdout
    failed = run_cli(setup.base, "init", "--library", str(scratch / "no" / "where"))
    assert failed.returncode == chatlib.EXIT_USAGE and "make it first" in failed.stderr  # the exit code gets through
    looping = run_cli(setup.base, "init", "--dev", CHATLIB_RERUN="1")
    assert looping.returncode == chatlib.EXIT_ERROR and "make that venv again" in looping.stderr


def test_rerun_only_when_needed(real: Real, scratch: Path) -> None:
    assert chatlib.rerun_in_venv(real.base, ["init"]) is None  # the tests run in that venv already
    assert chatlib.rerun_in_venv(scratch, ["init"]) is None  # no settings: check says what's wrong
    chatlib.write_json(real.base / "compat.json", {"format": 1, "tested": [compat_entry("v1.0.0", "1.0.0")]})
    assert chatlib.rerun_in_venv(real.base, ["init"]) is None


def test_init_on_a_library_made_by_tagstudio_changes_only_chatlibs_things(scratch: Path) -> None:
    """The way your own library was made: opened in TagStudio first, with an emptied ignore list."""
    setup = make_real(scratch)
    setup.library.mkdir()
    (setup.library / ".chatlib").mkdir()
    chatlib.make_tagstudio_library(setup.code, setup.library)
    (setup.library / ".chatlib").rmdir()
    (setup.library / ".TagStudio" / ".ts_ignore").write_text("")
    before = snapshot(setup.library)
    assert chatlib.run_init(setup.base, library=setup.library).exit_code == chatlib.EXIT_OK
    after = snapshot(setup.library)
    changed = {k for k in before if before[k] != after.get(k)}
    assert changed == {".TagStudio/.ts_ignore"}
    assert after.keys() - before.keys() == {".chatlib", "chats", "chat.json", "tags.json"}
    assert json.loads((setup.library / "chat.json").read_text("utf-8")) == {"format": 1, "chats": []}
