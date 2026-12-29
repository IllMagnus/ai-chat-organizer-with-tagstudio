"""Finish line A6: a write that is killed at any point is finished by the next command, or changed nothing.

A real process is killed (nothing gets cleaned up) before every single step of a write that contains
every kind of change, and before every commit TagStudio's code makes in the database. Then the next
`sync` runs, once directly and once after TagStudio's own refresh, and the library must end up exactly
as after an undisturbed run.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path

import pytest

import chatlib
from helpers import (
    CODE,
    MODS,
    RELEASE,
    REPO,
    RIFT,
    SOURCE_ROOT,
    TAGS,
    VS,
    Library,
    Real,
    a_chat,
    a_tag,
    assert_in_step,
    chat_id,
    code_of,
    field_of,
    lines,
    make_real,
    read_library,
    tagstudio_refresh,
)

KILLED = 77
RUNNER = """\
import os, sys
sys.modules["PySide6"] = None  # Qt isn't needed here, and every process would load it again
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import chatlib

stop_at, points = int(sys.argv[4]), 0

def point(what):
    global points
    if points == stop_at:
        print(what, flush=True)
        os._exit(77)  # as if the power went out for this program: no cleanup at all
    points += 1

chatlib.checkpoint = point
code = chatlib.load_tagstudio(Path(sys.argv[5]), "9.7.0rc1", 502)
from sqlalchemy import event
from sqlalchemy.engine import Engine
event.listen(Engine, "commit", lambda connection: point("a commit in TagStudio's database"))
report = chatlib.run_sync(Path(sys.argv[2]), library=sys.argv[3], overwrite=sys.argv[6])
print(f"finished after {points} points, exit {report.exit_code}", flush=True)
"""


def every_kind_of_change(lib: Library) -> str:
    """A library in which the next sync has to do everything a sync can do; returns the code it needs."""
    lib.put(TAGS + [a_tag("Old"), a_tag("Gone")], [
        a_chat(0, "[A] stays", [VS, CODE, MODS], Language="C#", Date="2026-12-08", Note="n"),
        a_chat(1, "[B] renamed", [RIFT, CODE], Language="Lua"),
        a_chat(2, "[C] other link", ["Old"]),
        a_chat(3, "[D] renamed twice", [CODE], Mine="x"),
        a_chat(4, "[E] deleted", [CODE, "Gone"]),
        a_chat(5, "[F] relinked", [RIFT]),
    ])  # fmt: skip
    lib.sync_ok()
    # what the user did in TagStudio and Explorer
    with lib.window() as window:
        entry = lib.entry_id(0)
        window.remove_tags_from_entries(entry, lib.tag(CODE)["ts_id"])
        window.update_text_field(entry, field_of(window, entry, "Language"), "Language", "C++", False)
        window.remove_tag(lib.tag("Gone")["ts_id"])
    lib.save_tag(RIFT, aliases=["Rift", "There"])
    os.rename(lib.file(5), lib.path / "chats" / "F2__54444444.url")
    tagstudio_refresh(lib.path)  # relinks it, but leaves the old name in the file name column
    os.rename(lib.file(3), lib.path / "chats" / "D2__34444444.url")
    os.utime(lib.path / "chats" / "D2__34444444.url", ns=(10**18, 10**18))
    tagstudio_refresh(lib.path)  # can't follow this one: makes a second entry
    # what the user did in chat.json and tags.json
    tags = [t for t in lib.tags if t["name"] != "Old"]
    lib.put(tags=[*tags, a_tag("Game", category=True), a_tag("Lua", parents=["Game"], disambiguation="Game")])
    lib.edit_tag(VS, parents=["Game"], shorthand="VStory")
    lib.edit_tag("Mods", aliases=["Modding"])
    lib.edit_chat(0, tags=[VS, CODE, "Lua (Game)"], fields={"Language": "Rust", "Date": "2026-12-08", "New": "a\nb"})
    lib.edit_chat(1, title="[B] a new title", tags=[RIFT, "Mods (VStory)"], fields={"Language": "Python"})
    lib.edit_chat(2, url="https://claude.ai/chat/moved", tags=["Gone"])
    lib.edit_chat(3, title="D3")
    lib.edit_chat(5, title="F2")
    lib.put(chats=[c for c in lib.chats if c["id"] != chat_id(4)] + [a_chat(n, f"[N] new {n}", [CODE, "Lua (Game)"], A="b") for n in (6, 7)])
    return code_of(lib.sync())


def canonical(library: Path) -> dict:
    """The whole state, without TagStudio's numbers (they depend on how often something was tried)."""
    actual = assert_in_step(library)
    names = {i: t["name"] for i, t in actual["tags"].items()}
    return {
        "tags": sorted((t["name"], t["shorthand"], t["category"], sorted(t["aliases"]), sorted(names[p] for p in t["parents"]),
                        names.get(t["disambiguation"])) for t in actual["tags"].values()),
        "files": actual["files"],
        "entries": {e["path"]: (e["filename"], sorted(names[t] for t in e["tags"]), sorted(e["fields"])) for e in actual["entries"].values()},
        "chats": [{k: v for k, v in c.items()} for c in json.loads((library / "chat.json").read_text("utf-8"))["chats"]],
    }  # fmt: skip


@pytest.fixture(scope="module")
def prepared(request: pytest.FixtureRequest, empty_library: Path) -> tuple[Real, str]:
    folder = empty_library.parent / "prepared"
    folder.mkdir()
    setup = make_real(folder)
    shutil.copytree(empty_library, setup.library)
    return setup, every_kind_of_change(Library(setup))


def killed_run(setup: Real, library: Path, script: Path, stop_at: int, code: str) -> subprocess.CompletedProcess:
    source = SOURCE_ROOT / RELEASE
    args = [sys.executable, str(script), str(REPO), str(setup.base), str(library), str(stop_at), str(source), code]
    return subprocess.run(args, capture_output=True, text=True, timeout=120)


PARTS = 6  # run at the same time (pytest-xdist): each takes every sixth step


@pytest.mark.parametrize("part", range(PARTS))
def test_killed_before_every_single_step(prepared: tuple[Real, str], scratch: Path, part: int) -> None:
    setup, code = prepared
    script = scratch / "runner.py"
    script.write_text(RUNNER, encoding="utf-8")

    whole = scratch / "whole"
    shutil.copytree(setup.library, whole)
    result = killed_run(setup, whole, script, -1, code)
    points = int(re.search(r"finished after (\d+) points, exit 0", result.stdout)[1])
    expected = canonical(whole)
    assert points > 60, points

    def kill_at(n: int) -> str:
        library = scratch / f"k{n}"
        shutil.copytree(setup.library, library)
        killed = killed_run(setup, library, script, n, code)
        assert killed.returncode == KILLED, killed.stdout + killed.stderr
        return killed.stdout.strip()

    mine = range(part, points, PARTS)
    with ThreadPoolExecutor(max_workers=3) as pool:
        steps = dict(zip(mine, pool.map(kill_at, mine)))
    if part == 0:
        every_kind_has_its_kill_point(setup, scratch, code)

    with ProcessPoolExecutor(max_workers=3) as processes:
        jobs = [processes.submit(repair, setup.base, scratch / f"k{n}", expected, f"{n}: {step}") for n, step in steps.items()]
        problems = [p for job in jobs for p in job.result()]
    assert not problems, "\n".join(problems[:10])


def every_kind_has_its_kill_point(setup: Real, scratch: Path, code: str) -> None:
    library = scratch / "listed"
    shutil.copytree(setup.library, library)
    script = scratch / "lister.py"
    script.write_text(RUNNER.replace("    points += 1\n", '    points += 1\n    print("step:", what, flush=True)\n'), encoding="utf-8")
    listed = killed_run(setup, library, script, -1, code)
    kinds = set(re.findall(r"(?m)^step: (.*)$", listed.stdout))
    for kind in ("make a backup", "save unfinished.json", "delete a file", "rename a file", "write a file", "make a tag", "change a tag",
                 "merge entries", "move an entry", "set a file name", "add entries", "remove entries", "tag chats", "untag chats",
                 "change a field", "add a field", "remove a field", "read file dates", "write tags.json", "write chat.json",
                 "write .chatlib/last-sync.json", "remove unfinished.json", "a commit in TagStudio's database"):  # fmt: skip
        assert kind in kinds, f"no kill point for: {kind}"


def repair(base: Path, library: Path, expected: dict, what: str) -> list[str]:
    """Run the next command after a kill, directly and after TagStudio's own refresh; returns what went wrong."""
    chatlib.load_tagstudio(SOURCE_ROOT / RELEASE, "9.7.0rc1", 502)
    problems = []
    cut_off = (library / ".chatlib" / "unfinished.json").exists()
    for refreshed in (False, True):
        copy = library.with_name(f"{library.name}-{'refreshed' if refreshed else 'direct'}")
        shutil.copytree(library, copy)
        if refreshed:
            tagstudio_refresh(copy)  # the user opens TagStudio before running chatlib again
        try:
            report = chatlib.run_sync(base, library=copy)
            if not cut_off:  # killed before anything was changed: the question is simply asked again
                assert report.exit_code == chatlib.EXIT_CONFLICT
                report = chatlib.run_sync(base, library=copy, overwrite=code_of(report))
            assert report.exit_code == chatlib.EXIT_OK, report.render()
            assert any("was cut off" in t for t in lines(report, "NOTE")) == cut_off
            assert canonical(copy) == expected
            assert chatlib.run_sync(base, library=copy).result.startswith("nothing to do")
        except (AssertionError, chatlib.ChatlibError) as e:
            problems.append(f"{what}, refreshed={refreshed}: {e}")
    return problems


# --------------------------------------------------------------------------- what else can happen after a cut-off write


@pytest.fixture
def lib(lib: Library) -> Library:
    """The usual small library, with shorter chats."""
    chats = [a_chat(0, "[A] one", [VS, CODE], L="1"), a_chat(1, "[B] two", [RIFT]), a_chat(2, "[C] three", [])]
    lib.put(chats=[{**c, "file": old["file"]} for c, old in zip(chats, lib.chats)])
    lib.sync_ok()
    return lib


class Crash(BaseException):
    pass


def crash_at(monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    def checkpoint(what: str) -> None:
        if what == step:
            raise Crash(step)

    monkeypatch.setattr(chatlib, "checkpoint", checkpoint)


def crash_in_sync(lib: Library, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    with monkeypatch.context() as patch:
        crash_at(patch, step)
        with pytest.raises(Crash):
            lib.sync()


def test_an_edit_in_tagstudio_after_the_crash_is_still_asked_about(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, tags=[VS], fields={"L": "2"})
    crash_in_sync(lib, monkeypatch, "change a field")
    with lib.window() as window:
        window.update_text_field(lib.entry_id(0), field_of(window, lib.entry_id(0), "L"), "L", "mine", False)
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT
    assert "TagStudio: 'mine'\nchatlib:   '2'" in lines(report, "ASK")[0]
    assert "so nothing else was changed" in report.result  # the cut-off write itself is finished
    assert not (lib.path / ".chatlib" / "unfinished.json").exists()
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_what_was_agreed_before_the_crash_does_not_cover_later_edits(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    with lib.window() as window:
        window.remove_tags_from_entries(lib.entry_id(0), lib.tag(CODE)["ts_id"])
    code = code_of(lib.sync())
    with monkeypatch.context() as patch:
        crash_at(patch, "tag chats")
        with pytest.raises(Crash):
            lib.sync(overwrite=code)
    with lib.window() as window:
        window.add_tags_to_entries(lib.entry_id(2), lib.tag(CODE)["ts_id"])  # a new edit
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT
    assert [t.splitlines()[0] for t in lines(report, "ASK")] == ["[C] three, tag 'Code'"]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_files_edited_after_the_crash_are_never_replaced(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, tags=[CODE])
    crash_in_sync(lib, monkeypatch, "untag chats")
    lib.edit_chat(1, title="[B] edited afterwards")
    report = lib.sync_ok()  # finishes the write, keeps the edit, and brings it into TagStudio
    assert any("chat.json was edited" in t and "stays as you saved it" in t for t in lines(report, "NOTE")), report.render()
    assert [c["title"] for c in lib.chats] == ["[A] one", "[B] edited afterwards", "[C] three"] and lib.chats[0]["tags"] == [CODE]
    assert_in_step(lib.path)


def test_files_edited_while_chatlib_is_writing_are_never_replaced(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, tags=[CODE])

    def edit_now(step: str) -> None:
        if step == "untag chats":
            lib.edit_chat(1, title="[B] saved in this very moment")

    with monkeypatch.context() as patch:
        patch.setattr(chatlib, "checkpoint", edit_now)
        report = lib.sync_ok()
    assert any("chat.json was edited while chatlib was working" in t for t in lines(report, "NOTE")), report.render()
    assert lib.chats[1]["title"] == "[B] saved in this very moment"
    assert not (lib.path / ".chatlib" / "unfinished.json").exists()
    lib.sync_ok()
    assert_in_step(lib.path)


def test_ctrl_c_is_no_crash(lib: Library, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", lib.real.base)
    lib.edit_chat(0, tags=[CODE])

    def interrupt(step: str) -> None:
        if step == "untag chats":
            raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(chatlib, "checkpoint", interrupt)
        assert chatlib.main(["sync", "--library", str(lib.path)]) == chatlib.EXIT_ERROR
    assert "interrupted" in capsys.readouterr().err
    assert chatlib.main(["sync", "--library", str(lib.path)]) == chatlib.EXIT_OK
    assert "was cut off" in capsys.readouterr().out
    assert_in_step(lib.path)


def test_an_unreadable_record_stops_with_the_way_out(lib: Library) -> None:
    (lib.path / ".chatlib" / "unfinished.json").write_text('{"format": 1}', encoding="utf-8")
    with pytest.raises(chatlib.CheckStop, match="can't be read(.|\n)*delete this file and nothing else: .*unfinished.json"):
        lib.sync()


def test_dry_run_and_check_only_mention_a_cut_off_write(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, tags=[CODE])
    crash_in_sync(lib, monkeypatch, "untag chats")
    before = read_library(lib.path)
    report = lib.sync_ok(dry_run=True)
    assert "--dry-run doesn't" in report.render() and read_library(lib.path) == before
    check = chatlib.run_check(lib.real.base, library=lib.path, offline=True)
    assert check.exit_code == chatlib.EXIT_OK and any("was cut off" in t for t in lines(check, "WARN"))
    lib.sync_ok()
    assert_in_step(lib.path)


def test_a_busy_program_in_the_middle_is_like_a_crash(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "WAIT_SECONDS", 0.5)
    lib.edit_chat(0, tags=[CODE], title="[A] renamed")
    real_add = chatlib.OpenLibrary.untag_entries

    def busy(self, *args) -> None:
        raise chatlib.LockedError("TagStudio is busy")

    monkeypatch.setattr(chatlib.OpenLibrary, "untag_entries", busy)
    with pytest.raises(chatlib.LockedError, match="busy\nThis write isn't finished: the next command") as caught:
        lib.sync()
    assert caught.value.exit_code == chatlib.EXIT_LOCKED
    monkeypatch.setattr(chatlib.OpenLibrary, "untag_entries", real_add)
    lib.sync_ok()
    assert_in_step(lib.path)


def test_a_file_held_by_another_program(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "WAIT_SECONDS", 0.4)
    lib.edit_chat(0, title="[A] renamed")
    real_rename = os.rename

    def held(src, dst):
        raise PermissionError(13, "The process cannot access the file because it is being used by another process", str(src))

    monkeypatch.setattr(chatlib.os, "rename", held)
    with pytest.raises(chatlib.LockedError, match="is in use by another program"):
        lib.sync()
    monkeypatch.setattr(chatlib.os, "rename", real_rename)
    lib.sync_ok()
    assert_in_step(lib.path)


def test_a_full_disk_in_the_middle(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, tags=[CODE])
    real_write = chatlib.write_file

    def full(path, *args, **kwargs):
        if path.name == "tags.json" or path.name == "chat.json":
            raise OSError(28, "No space left on device")
        return real_write(path, *args, **kwargs)

    monkeypatch.setattr(chatlib, "write_file", full)
    with pytest.raises(chatlib.ChatlibError, match="No space left on device(.|\n)*isn't finished"):
        lib.sync()
    monkeypatch.setattr(chatlib, "write_file", real_write)
    lib.sync_ok()
    assert_in_step(lib.path)


def test_tagstudio_ignoring_a_change_is_noticed(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_tag(CODE, aliases=["x"])
    monkeypatch.setattr(chatlib.OpenLibrary, "change_tag", lambda self, *args: None)  # says nothing, does nothing
    with pytest.raises(chatlib.TagStudioError, match="still doesn't show everything"):
        lib.sync()
    monkeypatch.undo()
    lib.sync_ok()
    assert_in_step(lib.path)
