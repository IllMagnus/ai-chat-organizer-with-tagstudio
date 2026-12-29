"""Tests for what keeps a library safe (M3): lock, backups, disk space, .url files on disk, and
starting again in the release's venv. TagStudio's real code on scratch libraries, as in test_tagstudio.py.
"""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
import unicodedata
import zipfile
from pathlib import Path

import pytest

import chatlib
from chatlib import NewEntry
from helpers import RELEASE, REPO, SOURCE_ROOT, Library, Real, compat_entry, make_real, snapshot, tagstudio_refresh, unchanged


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Don't wait the full 5 seconds for another program."""
    monkeypatch.setattr(chatlib, "WAIT_SECONDS", 0.6)
    monkeypatch.setattr(chatlib, "WAIT_PAUSE", 0.05)


# --------------------------------------------------------------------------- .url files on disk


def times_on_disk(library: Path) -> set[float]:
    """As TagStudio reads them."""
    return {p.stat().st_mtime for p in (library / "chats").iterdir()}


def test_every_file_gets_its_own_time(real: Real) -> None:
    times = chatlib.FileTimes(())
    for n in range(300):
        chatlib.write_url_file(real.library, f"{n}__{n}.url", "https://claude.ai/chat/x", times)
    files = chatlib.list_chat_files(real.library)
    assert len(files) == 300 and len(times_on_disk(real.library)) == 300
    more = chatlib.FileTimes(f.modified_ns for f in files.values())
    chatlib.write_url_file(real.library, "last.url", "https://claude.ai/chat/x", more)
    assert len(times_on_disk(real.library)) == 301
    assert not list((real.library / ".chatlib").rglob("*.tmp"))


def test_times_are_compared_exactly(real: Real, monkeypatch: pytest.MonkeyPatch) -> None:
    now = time.time_ns() // 1000 * 1000 + 700  # some fraction of a microsecond
    monkeypatch.setattr(chatlib.time, "time_ns", lambda: now)
    path = real.library / "chats" / "a.url"
    seen = set()
    for n in range(200):  # each time as if in a new run, which reads the times back from the disk
        times = chatlib.FileTimes(f.modified_ns for f in chatlib.list_chat_files(real.library).values())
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


def test_url_files_in_chats_and_below_are_listed(real: Real) -> None:
    real.write_chat_file("A è__1.url")
    (real.library / "chats" / "note.txt").write_text("x")
    (real.library / "chats" / "folder.url").mkdir()
    (real.library / "chats" / "Sub" / "deeper").mkdir(parents=True)
    (real.library / "chats" / "Sub" / "deeper" / "B.URL").write_text("x")
    (real.library / "elsewhere.url").write_text("x")
    files = chatlib.list_chat_files(real.library)
    assert {key: f.path for key, f in files.items()} == {"chats/a è__1.url": "chats/A è__1.url", "chats/sub/deeper/b.url": "chats/Sub/deeper/B.URL"}
    assert all(f.modified_ns == (real.library / f.path).stat().st_mtime_ns for f in files.values())
    assert chatlib.list_chat_files(real.library / "nowhere") == {}


# Windows: a junction is a link to a folder that needs no special rights
@pytest.mark.skipif(os.name != "nt", reason="junctions exist only on Windows")
def test_a_linked_folder_is_not_followed(real: Real) -> None:
    real.write_chat_file("a__1.url")
    link = real.library / "chats" / "loop"
    subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real.library / "chats")], check=True, capture_output=True)
    try:
        assert list(chatlib.list_chat_files(real.library)) == ["chats/a__1.url"]
    finally:
        link.rmdir()  # only the link


def test_one_name_with_its_accents_stored_in_two_ways(real: Real) -> None:
    """Two files for Windows, one name for TagStudio: chatlib's own spelling counts."""
    composed = real.write_chat_file("Caffè__1.url")
    shutil.copy(real.library / composed, real.library / "chats" / unicodedata.normalize("NFD", "Caffè__1.url"))
    assert [f.path for f in chatlib.list_chat_files(real.library).values()] == [composed]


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
    assert sorted(p.name for p in (real.library / ".chatlib").iterdir()) == ["backups", "lock", "tmp"]
    assert not list((real.library / ".chatlib" / "tmp").iterdir())


def test_backups_in_the_same_second_get_their_own_names(real: Real) -> None:
    names = {chatlib.make_backup(real.library, "x").name for _ in range(4)}
    assert len(names) == 4 and len(list((real.library / ".chatlib" / "backups").iterdir())) == 4
    # the clock was ahead once: the newest one must still be the one made last
    folder = real.library / ".chatlib" / "backups"
    os.rename(folder / max(names), folder / "2031-01-01_235959.999Z_x.zip")
    for _ in range(3):
        made = chatlib.make_backup(real.library, "x")
        assert chatlib.newest_backup(real.library) == made.stem
    assert made.name == "2031-01-02_000000.002Z_x.zip"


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


def test_nearly_full_disk_stops_before_writing(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    chatlib.check_disk_space(lib.path, 4000)
    usage = shutil.disk_usage(lib.path)
    monkeypatch.setattr(chatlib.shutil, "disk_usage", lambda path: usage._replace(free=20_000_000))
    lib.edit_chat(0, tags=[])
    before = snapshot(lib.path)
    with pytest.raises(chatlib.ChatlibError, match="disk is nearly full: 20 MB free.*Nothing was changed"):
        lib.sync()
    unchanged(before, lib.path)


def test_a_backup_gives_up_when_the_database_stays_locked(real: Real, quick: None) -> None:
    """As on a network drive, where the database has no WAL mode and a program can lock it completely."""
    db = chatlib.library_db_path(real.library)
    holder = sqlite3.connect(db, isolation_level=None, check_same_thread=False)
    try:
        assert holder.execute("PRAGMA journal_mode=DELETE").fetchone() == ("delete",)
        holder.execute("BEGIN EXCLUSIVE")
        started = time.monotonic()
        with pytest.raises(chatlib.LockedError, match="Nothing was changed"):
            chatlib.make_backup(real.library, "x")
        assert time.monotonic() - started < 4
        threading.Timer(0.3, lambda: holder.execute("ROLLBACK")).start()
        assert chatlib.make_backup(real.library, "x").exists()  # a short wait is enough
    finally:
        holder.close()
    assert len(chatlib.list_backups(real.library)) == 1


def test_only_chatlibs_own_backups_count(real: Real) -> None:
    assert chatlib.newest_backup(real.library) == ""
    made = chatlib.make_backup(real.library, "x")
    (made.parent / "my own copy.zip").write_bytes(b"x")
    assert chatlib.newest_backup(real.library) == made.stem and chatlib.list_backups(real.library) == [made]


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
    (folder / "tmp" / "backup-abc" / "deep").mkdir(parents=True)
    (folder / "tmp" / "chat.json.abc.tmp").write_text("x")
    (folder / "unfinished.json").write_text("x")
    (folder / "backup-mine").mkdir()  # the user's own
    (folder / "new-mine.tmp").write_text("x")
    with chatlib.library_lock(real.library, "tag"):
        assert not (folder / "tmp").exists()
        (chatlib.work_dir(real.library) / "x").write_text("x")
    assert sorted(p.name for p in folder.iterdir()) == ["backup-mine", "backups", "lock", "new-mine.tmp", "unfinished.json"]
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
    assert "MADE  chats/" in result.stdout and "MADE  .chatlib line in .TagStudio/.ts_ignore" in result.stdout
    again = run_cli(setup.base, "init", "--dev")
    assert again.returncode == 0 and "MADE" not in again.stdout
    failed = run_cli(setup.base, "init", "--library", str(scratch / "no" / "where"))
    assert failed.returncode == chatlib.EXIT_USAGE and "make it first" in failed.stderr  # the exit code gets through
    looping = run_cli(setup.base, "init", "--dev", CHATLIB_RERUN="1")
    assert looping.returncode == chatlib.EXIT_ERROR and "make that venv again" in looping.stderr


INITS = """\
import sys, time
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import chatlib
chatlib.load_tagstudio(Path(sys.argv[2]), "9.7.0rc1", 502)
print("ready", flush=True)
while not Path(sys.argv[5]).exists():
    pass
print(chatlib.run_init(Path(sys.argv[3]), library=sys.argv[4]).exit_code)
"""


@pytest.mark.parametrize("attempt", range(3))
def test_two_inits_at_once(scratch: Path, attempt: int) -> None:
    setup, script, go = make_real(scratch), scratch / "init.py", scratch / "go"
    script.write_text(INITS, encoding="utf-8")
    setup.library.mkdir()
    args = [sys.executable, str(script), str(REPO), str(SOURCE_ROOT / RELEASE), str(setup.base), str(setup.library), str(go)]
    both = [subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
    try:
        assert [p.stdout.readline().strip() for p in both] == ["ready", "ready"]
        go.touch()
        ends = [p.communicate(timeout=60) for p in both]
    finally:
        for p in both:
            p.kill()
    assert [out.strip() for out, _err in ends] == ["0", "0"], ends
    assert chatlib.read_library_db_version(setup.library) == 502 and chatlib.load_catalog(setup.library).chats == []
    assert (setup.library / ".TagStudio" / ".ts_ignore").read_text("utf-8").count(".chatlib") == 1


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
    shutil.rmtree(setup.library / ".chatlib")
    (setup.library / ".TagStudio" / ".ts_ignore").write_text("")
    before = snapshot(setup.library)
    assert chatlib.run_init(setup.base, library=setup.library).exit_code == chatlib.EXIT_OK
    after = snapshot(setup.library)
    changed = {k for k in before if before[k] != after.get(k)}
    assert changed == {".TagStudio/.ts_ignore"}
    assert after.keys() - before.keys() == {".chatlib", "chats", "chat.json", "tags.json"}
    assert json.loads((setup.library / "chat.json").read_text("utf-8")) == {"format": 1, "chats": []}
