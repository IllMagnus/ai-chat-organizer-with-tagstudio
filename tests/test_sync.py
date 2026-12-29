"""Tests for the shared write routine and `sync` (M4), with TagStudio's real code on scratch libraries.

The results are checked with plain SQL (helpers.read_library), not with chatlib's own reading. What
happens with edits made in TagStudio: test_conflicts.py. Crashes: test_crash.py.
"""

import dataclasses
import os
import re
import shutil
from pathlib import Path

import pytest

import chatlib
from helpers import (
    CODE,
    MODS,
    RIFT,
    VS,
    Library,
    Real,
    a_chat,
    a_tag,
    assert_in_step,
    code_of,
    lines,
    read_library,
    snapshot,
    tagstudio_refresh,
    there_file_renamed,
    there_untagged,
    unchanged,
)

# --------------------------------------------------------------------------- the first sync, and repeating it (A2, A4)


def test_first_sync_writes_everything(lib: Library) -> None:
    actual = assert_in_step(lib.path)
    assert len(actual["files"]) == 3 and len(actual["tags"]) == 3 + 4
    assert [c["file"] for c in lib.chats] == [
        "chats/[Vintage Story] KeyLock fork cleanup__04444444.url",
        "chats/[RiftLauncher] installation backup__14444444.url",
        "chats/[Translation] Caffè 🎮 notes__24444444.url",
    ]
    backups = list((lib.path / ".chatlib" / "backups").iterdir())
    assert len(backups) == 1 and backups[0].name.endswith("Z_sync.zip")
    tidy = (lib.path / "tags.json").read_bytes()
    lib.put(tags=lib.tags)  # all on one line, as another program may save it
    assert lib.sync_ok().result == "done" and (lib.path / "tags.json").read_bytes() == tidy
    assert len(list((lib.path / ".chatlib" / "backups").iterdir())) == 2  # every write makes one, also this small one


def test_a_second_sync_changes_nothing(lib: Library) -> None:
    before = snapshot(lib.path)
    report = lib.sync_ok()
    assert report.result.startswith("nothing to do") and not lines(report, "DONE") and not report.changed
    unchanged(before, lib.path)


def test_tagstudios_own_refresh_finds_nothing_to_do(lib: Library) -> None:
    engine = tagstudio_refresh(lib.path)
    assert (engine.new_file_count, engine.relinked_entries_count, engine.unlinked_entries_count) == (0, 0, 0)
    assert lib.sync_ok().result.startswith("nothing to do")


def test_an_empty_library(real: Real, monkeypatch: pytest.MonkeyPatch) -> None:
    report = Library(real).sync_ok()
    assert report.result.startswith("nothing to do") and not report.lines
    code = dataclasses.replace(real.code, qt="stand-in")
    monkeypatch.setattr(chatlib, "load_tagstudio", lambda *args: code)
    assert Library(real).sync_ok().lines == [("NOTE", chatlib.STAND_IN)]  # it's said when Qt doesn't work


# --------------------------------------------------------------------------- edits in our files go through without asking


def edit_rename_tag(lib: Library) -> None:
    lib.edit_tag("Mods", name="Modding", aliases=["Modding (VS)"])
    lib.edit_chat(0, tags=[VS, CODE, "Modding (VS)"])


def edit_shorthand(lib: Library) -> None:  # changes how a child is shown, too
    lib.edit_tag(VS, shorthand="VStory")
    lib.edit_chat(0, tags=[VS, CODE, "Mods (VStory)"])


def edit_new_parent(lib: Library) -> None:
    lib.put(tags=[*lib.tags, a_tag("Games"), a_tag("Top", category=True)])
    lib.edit_tag("Games", parents=["Top"])
    lib.edit_tag(VS, parents=["Games"], category=False)


def edit_swap_disambiguation(lib: Library) -> None:
    lib.edit_tag("Mods", parents=[CODE], disambiguation=CODE, aliases=[])
    lib.edit_chat(0, tags=[VS, "Mods (Code)"])


def edit_drop_parent(lib: Library) -> None:
    lib.edit_tag("Mods", parents=[], disambiguation=None)
    lib.edit_chat(0, tags=[VS, CODE, "Mods"])


@pytest.mark.parametrize(
    "edit",
    [
        edit_rename_tag,
        edit_shorthand,
        edit_new_parent,
        edit_swap_disambiguation,
        edit_drop_parent,
        lambda lib: lib.edit_tag(RIFT, aliases=["Rift", "RL", "Launcher"], shorthand="R"),
        lambda lib: lib.edit_tag(RIFT, aliases=[]),
        lambda lib: lib.edit_tag(CODE, category=True, parents=[RIFT]),
        lambda lib: lib.edit_chat(0, title="[VS] New: title?"),
        lambda lib: lib.edit_chat(0, title="[vintage story] keylock fork cleanup"),
        lambda lib: lib.edit_chat(1, url="https://claude.ai/chat/other", file=None),  # typed anew, without its file
        lambda lib: lib.edit_chat(1, tags=[MODS]),
        lambda lib: lib.edit_chat(0, tags=[]),
        lambda lib: lib.edit_chat(0, fields={"Language": "Rust", "New": "a\nb"}),
        lambda lib: lib.edit_chat(0, title="Other", url="https://claude.ai/chat/z", tags=[CODE], fields={}),
        lambda lib: lib.put(chats=[*lib.chats, a_chat(3, "[New] by hand", [CODE], A="b")]),
    ],
)
def test_edits_in_our_files_go_through(lib: Library, edit) -> None:
    ids = {t["name"]: t["ts_id"] for t in lib.tags}
    entries = {n: lib.entry_id(n) for n in range(3)}
    edit(lib)
    report = lib.sync_ok()
    assert lines(report, "DONE") and not lines(report, "ASK")
    assert_in_step(lib.path)
    assert ids.items() <= {**{t["name"]: t["ts_id"] for t in lib.tags}, **({"Mods": ids["Mods"]} if edit is edit_rename_tag else {})}.items()
    assert entries == {n: lib.entry_id(n) for n in range(3)}  # the same entries, not new ones
    before = snapshot(lib.path)
    assert lib.sync_ok().result.startswith("nothing to do")
    unchanged(before, lib.path)


def test_edits_one_after_the_other(lib: Library) -> None:
    """Each write is remembered, so the next edit of the same thing isn't taken for one made in TagStudio."""
    for text in ("one", "two"):
        lib.edit_tag(CODE, aliases=[text], shorthand=text)
        lib.edit_chat(0, title=f"[VS] {text}", fields={"Language": text})
        lib.sync_ok()
    assert_in_step(lib.path)


def test_a_renamed_tag_with_a_lost_number_is_not_made_twice(lib: Library) -> None:
    number = lib.tag(RIFT)["ts_id"]
    lib.edit_tag(RIFT, ts_id=None, aliases=["changed by hand"])
    lib.sync_ok()
    assert lib.tag(RIFT)["ts_id"] == number and len(assert_in_step(lib.path)["tags"]) == 7


# --------------------------------------------------------------------------- files


def test_a_missing_file_is_made_again(lib: Library) -> None:
    entry = lib.entry_id(0)
    lib.file(0).unlink()
    report = lib.sync_ok()
    assert any("its file was missing" in t for t in lines(report, "NOTE"))
    assert_in_step(lib.path)
    assert lib.entry_id(0) == entry
    assert tagstudio_refresh(lib.path).unlinked_entries_count == 0


def test_a_missing_entry_is_added_again(lib: Library) -> None:
    with lib.window() as window:
        window.remove_entries([lib.entry_id(0)])
    report = lib.sync_ok()
    assert any("had no entry for its file" in t for t in lines(report, "NOTE"))
    assert_in_step(lib.path)


def test_a_file_without_a_link_is_written_again(lib: Library) -> None:
    lib.file(0).write_bytes(b"")
    lib.sync_ok()
    actual = assert_in_step(lib.path)
    entry = actual["entries"][lib.entry_id(0)]
    assert entry["size"] == lib.file(0).stat().st_size and entry["modified"] == lib.file(0).stat().st_mtime


@pytest.mark.parametrize("synced_there", [False, True])
def test_a_file_renamed_outside_and_then_kept(lib: Library, synced_there: bool) -> None:
    """G1: found again by the short id in its name and the link inside."""
    entry = lib.entry_id(1)
    there_file_renamed(lib)
    if synced_there:
        tagstudio_refresh(lib.path)
    lib.edit_chat(1, title="my own name")
    lib.sync_ok()
    assert_in_step(lib.path)
    assert lib.entry_id(1) == entry


def test_a_file_with_underscores_before_its_id_is_found_again(lib: Library) -> None:
    lib.edit_chat(1, title="[Rift] What now?")
    lib.sync_ok()
    assert lib.file(1).name == "[Rift] What now___14444444.url"
    entry = lib.entry_id(1)
    os.rename(lib.file(1), lib.path / "chats" / "[Rift] What then___14444444.url")
    lib.edit_chat(1, title="[Rift] What then?")
    report = lib.sync_ok()
    assert "file made again" not in report.render()
    assert_in_step(lib.path)
    assert lib.entry_id(1) == entry


def test_two_entries_after_a_rename_tagstudio_could_not_follow_are_merged(lib: Library) -> None:
    from tagstudio.core.library.alchemy.fields import TextField

    entry = lib.entry_id(1)
    with lib.window() as window:
        window.add_field_to_entries(entry, TextField(name="Mine", value="keep me"))
    there_file_renamed(lib)
    new = lib.path / "chats" / "my own name__14444444.url"
    os.utime(new, ns=(1, 1))  # another time: TagStudio takes it for a new file
    tagstudio_refresh(lib.path)
    assert len(read_library(lib.path)["entries"]) == 4
    lib.edit_chat(1, title="[Rift] new")
    report = lib.sync()  # both sides changed the name
    assert [t.splitlines()[0] for t in lines(report, "ASK")] == ["[Rift] new, file name"]
    report = lib.sync_ok(overwrite=code_of(report))
    assert any("two entries" in t for t in lines(report, "NOTE"))
    actual = assert_in_step(lib.path)
    assert lib.entry_id(1) == entry and ("Mine", "keep me") in actual["entries"][entry]["fields"]


def test_swapped_files_are_noticed(lib: Library) -> None:
    a, b = lib.file(0), lib.file(1)
    os.rename(a, lib.path / "x")
    os.rename(b, a)
    os.rename(lib.path / "x", b)
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT and len(lines(report, "ASK")) == 2
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_files_of_no_chat_are_left_alone_and_mentioned(lib: Library) -> None:
    (lib.path / "chats" / "bookmark.url").write_bytes(chatlib.url_file_content("https://example.com"))
    tagstudio_refresh(lib.path)
    report = lib.sync_ok()
    assert any("1 .url file in chats/ in no chat of chat.json: bookmark.url" in t for t in lines(report, "NOTE"))
    assert_in_step(lib.path, strays=1)
    names = [f"mark {n}.url" for n in range(10, 19)]
    for name in names:
        (lib.path / "chats" / name).write_bytes(chatlib.url_file_content(f"https://example.com/{name[5:7]}"))
    path = lib.path / ".chatlib" / "files-of-no-chat.txt"
    assert any("10 .url files" in t and str(path) in t for t in lines(lib.sync_ok(), "NOTE"))
    assert path.read_text("utf-8").splitlines() == ["bookmark.url", *names]


def test_same_title_and_same_short_id(lib: Library) -> None:
    twin = {**a_chat(0, "[Vintage Story] KeyLock fork cleanup", [CODE]), "id": "04444444-aaaa", "url": "https://claude.ai/chat/04444444-aaaa"}
    lib.put(chats=[*lib.chats, twin])
    lib.sync_ok()
    actual = assert_in_step(lib.path)
    assert "[Vintage Story] KeyLock fork cleanup__04444444-aaa.url" in actual["files"]
    lib.put(chats=[{**c, "file": None} for c in lib.chats])  # both places forgotten: the links tell them apart
    shutil.rmtree(lib.path / ".chatlib" / "backups")
    (lib.path / ".chatlib" / "last-sync.json").unlink()
    lib.sync_ok()
    assert len(assert_in_step(lib.path)["files"]) == 4


def test_several_files_with_one_chats_link_need_you(lib: Library) -> None:
    for name in ("copy a__14444444.url", "copy b__14444444.url"):
        shutil.copy(lib.file(1), lib.path / "chats" / name)
    assert lib.sync_ok().result.startswith("nothing to do")  # copies are no problem
    place = lib.file(1)
    place.unlink()
    before = snapshot(lib.path)
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert f"Delete all but one, or move the right one back to chats/{place.name}" in report.render()
    unchanged(before, lib.path)
    os.rename(place.with_name("copy a__14444444.url"), place)  # as it says: the other copy can stay
    lib.sync_ok()
    tagstudio_refresh(lib.path)
    assert_in_step(lib.path, strays=1)


# --------------------------------------------------------------------------- --dry-run


def test_dry_run_shows_everything_and_changes_nothing(lib: Library) -> None:
    lib.edit_chat(0, title="[VS] other", tags=[CODE], fields={})
    lib.put(tags=[*lib.tags, a_tag("New")])
    before = snapshot(lib.path)
    report = lib.sync_ok(dry_run=True)
    would = "\n".join(lines(report, "WOULD"))
    for expected in ("tag made: New", "chat renamed: ", "tag taken off a chat: [VS] other: Mods (VS)", "field removed: [VS] other: Date"):
        assert expected in would
    assert report.result == "nothing was changed (--dry-run)"
    unchanged(before, lib.path)
    assert lines(lib.sync_ok(), "DONE") == lines(report, "WOULD")
    assert_in_step(lib.path)


# --------------------------------------------------------------------------- messages


def test_what_to_do_in_an_open_window_fits_the_change(lib: Library) -> None:
    """Selecting a chat reads its tags and fields again; the lists of tags and of files are read only at opening."""

    def hints() -> list[str]:
        return [t for t in lines(lib.sync_ok(), "NOTE") if "to have this library open" in t]

    with lib.window():
        for select, edit in (
            (True, lambda: lib.edit_chat(0, tags=[CODE], fields={"Language": "Rust"})),
            (False, lambda: lib.edit_chat(0, title="[VS] another title")),
            (False, lambda: lib.edit_tag(RIFT, aliases=[])),
            (False, lambda: lib.put(tags=[*lib.tags, a_tag("New")])),
            (False, lambda: lib.put(chats=[*lib.chats, a_chat(3, "[New] chat", [CODE])])),
        ):
            edit()
            (hint,) = hints()
            assert ("select the chat again" in hint, "reopen it there" in hint) == (select, not select)
        lib.put(tags=lib.tags)  # only the lists change
        assert not hints() and not hints()  # and then nothing
    lib.edit_chat(0, tags=[])
    assert not hints()  # no window is open


def test_a_killed_program_is_not_taken_for_an_open_window(lib: Library, scratch: Path) -> None:
    """It leaves the same helper file (-wal) beside the database as an open window."""
    with lib.window() as window:
        window.add_tags_to_entries(lib.entry_id(2), 1)
        shutil.copytree(lib.path, scratch / "killed", ignore=shutil.ignore_patterns("*-shm", "lock"))
    killed = Library(Real(lib.real.root, lib.real.base, scratch / "killed"))
    assert chatlib.tagstudio_seems_open(killed.path)
    killed.edit_chat(0, tags=[CODE])
    assert not any("reopen it there" in t for t in lines(killed.sync_ok(), "NOTE"))
    assert 1 in assert_in_step(killed.path, own_tags=("Favorite",))["entries"][killed.entry_id(2)]["tags"]


def test_the_printed_command_repeats_yours(lib: Library, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", lib.real.base)
    there_untagged(lib)
    assert chatlib.main(["sync", "--library", str(lib.path), "--overwrite", "zzzz"]) == chatlib.EXIT_CONFLICT
    out = capsys.readouterr().out
    script = (lib.real.base / "chatlib.py").as_posix()
    printed = next(line.strip() for line in out.splitlines() if "--overwrite" in line and "py -3.14" in line)
    assert re.fullmatch(rf'py -3\.14 "{re.escape(script)}" sync --library .+ --overwrite [0-9a-f]{{4}}', printed), printed
    assert chatlib.main(["sync", "--library", str(lib.path), "--overwrite", printed[-4:]]) == chatlib.EXIT_OK
    assert_in_step(lib.path)


def test_a_library_that_is_not_ready_stops(real: Real) -> None:
    (real.library / "chat.json").unlink()
    with pytest.raises(chatlib.CheckStop, match="chat.json not found"):
        Library(real).sync()
    shutil.rmtree(real.library / ".chatlib")
    with pytest.raises(chatlib.CheckStop, match="run `init`"):
        Library(real).sync()
