"""What the user changes while chatlib is working, or after a write was cut off: in TagStudio's window,
in chat.json and tags.json. Nothing of it may be lost, and chatlib must never get stuck."""

import os
import stat

import pytest

import chatlib
from helpers import (
    CODE, RIFT, VS, Library, a_chat, a_tag, assert_in_step, chat_id, code_of, field_of, lines, read_library, snapshot, unchanged,
)  # fmt: skip


@pytest.fixture
def lib(lib: Library) -> Library:
    chats = [a_chat(0, "[A] one", [VS, CODE], L="1"), a_chat(1, "[B] two", [RIFT], L="1"), a_chat(2, "[C] three", [])]
    lib.put(chats=[{**c, "file": old["file"]} for c, old in zip(chats, lib.chats)])
    lib.sync_ok()
    return lib


class Crash(BaseException):
    pass


def at(monkeypatch: pytest.MonkeyPatch, step: str, action, *, once: bool = True) -> None:
    """Do something just before chatlib's first step of this kind."""
    done = []

    def checkpoint(what: str) -> None:
        if what == step and not (once and done):
            done.append(what)
            action()

    monkeypatch.setattr(chatlib, "checkpoint", checkpoint)


def crash() -> None:
    raise Crash


def crash_in_sync(lib: Library, monkeypatch: pytest.MonkeyPatch, step: str, **options: object) -> None:
    with monkeypatch.context() as patch:
        at(patch, step, crash)
        with pytest.raises(Crash):
            lib.sync(**options)


def set_field(lib: Library, n: int, text: str) -> None:
    entry = lib.entry_id(n)
    with lib.window() as window:
        window.update_text_field(entry, field_of(window, entry, "L"), "L", text, False)


def untag(lib: Library, n: int, tag: str) -> None:
    with lib.window() as window:
        window.remove_tags_from_entries(lib.entry_id(n), lib.tag(tag)["ts_id"])


def command(lib: Library, name: str, edit, **options: object) -> chatlib.Report:
    return chatlib.run_write(name, edit, lib.real.base, library=lib.path, **options)


def no_leftovers(lib: Library) -> None:
    assert {p.name for p in (lib.path / ".chatlib").iterdir()} == {"lock", "backups", "last-sync.json"}


# --------------------------------------------------------------------------- saved in TagStudio while chatlib works


@pytest.mark.parametrize("step", ["make a backup", "save unfinished.json"])
def test_saved_between_the_look_and_the_first_change(lib: Library, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    lib.edit_chat(0, fields={"L": "2"})
    if step == "save unfinished.json":  # after chatlib's last check: left alone, and asked about by the next sync
        lib.edit_chat(0, fields={"L": "2"}, tags=[VS])
    with monkeypatch.context() as patch:
        at(patch, step, lambda: set_field(lib, 0, "mine") if step == "make a backup" else untag(lib, 1, RIFT))
        report = lib.sync()
    if step == "make a backup":
        assert report.exit_code == chatlib.EXIT_CONFLICT and "TagStudio: 'mine'" in "\n".join(lines(report, "ASK")), report.render()
        assert ("L", "mine") in read_library(lib.path)["entries"][lib.entry_id(0)]["fields"]
        assert "nothing was changed" in report.result
        lib.sync_ok(overwrite=code_of(report))
    else:
        assert report.exit_code == chatlib.EXIT_OK, report.render()
        assert any("tag 'RiftLauncher'" in t and "Left as it is" in t for t in lines(report, "NOTE")), report.render()
        report = lib.sync()
        assert [t.splitlines()[0] for t in lines(report, "ASK")] == ["[B] two, tag 'RiftLauncher'"]
        lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)
    no_leftovers(lib)


def test_an_edit_in_the_middle_is_left_and_can_be_kept(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """The question comes with the next sync, and following its advice works (it used to get stuck here)."""
    lib.edit_chat(0, tags=[VS], fields={"L": "2"})
    with monkeypatch.context() as patch:
        at(patch, "change a field", lambda: set_field(lib, 1, "mine"))
        report = lib.sync_ok()
    assert any("[B] two, field 'L'" in t and "Left as it is" in t for t in lines(report, "NOTE")), report.render()
    report = lib.sync()
    assert "[B] two, field 'L'\nTagStudio: 'mine'\nchatlib:   '1'" in lines(report, "ASK")[0]
    assert command(lib, "field", chatlib.edit_field(chat_id(1), ["L=mine"])).exit_code == chatlib.EXIT_OK
    assert lib.sync_ok().result.startswith("nothing to do")
    assert_in_step(lib.path)


def test_a_field_removed_here_and_changed_there_meanwhile(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, tags=[VS], fields={})
    with monkeypatch.context() as patch:
        at(patch, "untag chats", lambda: set_field(lib, 0, "mine"))
        report = lib.sync_ok()
    text = read_library(lib.path)["entries"][lib.entry_id(0)]["fields"]
    if text:  # changed before chatlib removed it: left, and asked about
        assert text == [("L", "mine")] and any("Left as it is" in t for t in lines(report, "NOTE"))
        assert "field 'L'" in "\n".join(lines(lib.sync(), "ASK"))


def test_a_chat_being_removed_gets_a_note_meanwhile(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    from tagstudio.core.library.alchemy.fields import TextField

    entry = lib.entry_id(0)

    def add_note() -> None:
        with lib.window() as window:
            window.add_field_to_entries(entry, TextField(name="My notes", value="important"))

    with monkeypatch.context() as patch:
        at(patch, "make a backup", add_note)
        report = command(lib, "remove", chatlib.edit_remove(chat_id(0)))
    assert report.exit_code == chatlib.EXIT_CONFLICT and "My notes" in report.render()
    assert ("My notes", "important") in read_library(lib.path)["entries"][entry]["fields"]


def test_after_a_cut_off_removal_a_note_keeps_the_chat(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    from tagstudio.core.library.alchemy.fields import TextField

    entry = lib.entry_id(0)
    with monkeypatch.context() as patch:
        at(patch, "remove entries", crash)
        with pytest.raises(Crash):
            command(lib, "remove", chatlib.edit_remove(chat_id(0)))
    with lib.window() as window:
        window.add_field_to_entries(entry, TextField(name="My notes", value="important"))
    report = lib.sync()  # finishes, leaves the chat's entry, and asks
    assert report.exit_code == chatlib.EXIT_CONFLICT and "My notes" in "\n".join(lines(report, "ASK")), report.render()
    assert ("My notes", "important") in read_library(lib.path)["entries"][entry]["fields"]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_a_tag_deleted_there_while_chats_with_it_are_added(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.put(chats=[*lib.chats, a_chat(5, "[N] new", [CODE, VS])])
    number = lib.tag(CODE)["ts_id"]

    def delete_tag() -> None:
        with lib.window() as window:
            window.remove_tag(number)

    with monkeypatch.context() as patch:
        at(patch, "add entries", delete_tag)
        report = lib.sync_ok()
    assert any("tag 'Code'" in t for t in lines(report, "NOTE")), report.render()
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT and "tag 'Code'" in "\n".join(lines(report, "ASK"))
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_tagstudio_saving_all_the_time(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, fields={"L": "2"})
    before = read_library(lib.path)["entries"][lib.entry_id(0)]["fields"]
    texts = iter(range(100))
    with monkeypatch.context() as patch:
        at(patch, "make a backup", lambda: set_field(lib, 1, f"there {next(texts)}"), once=False)
        report = None
        try:
            report = lib.sync()
        except chatlib.LockedError as e:
            assert "Nothing was changed" in str(e)
    assert report is None or report.exit_code == chatlib.EXIT_CONFLICT
    assert read_library(lib.path)["entries"][lib.entry_id(0)]["fields"] == before


# --------------------------------------------------------------------------- after a cut-off write


def test_an_edit_in_tagstudio_after_the_crash_is_left_and_asked_about(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, tags=[VS], fields={"L": "2"})
    crash_in_sync(lib, monkeypatch, "change a field")
    set_field(lib, 0, "mine")
    report = lib.sync()
    assert any("was cut off" in t for t in lines(report, "NOTE"))
    assert report.exit_code == chatlib.EXIT_CONFLICT and "TagStudio: 'mine'\nchatlib:   '2'" in lines(report, "ASK")[0]
    assert not (lib.path / ".chatlib" / "unfinished.json").exists()
    before = snapshot(lib.path)
    assert lib.sync().exit_code == chatlib.EXIT_CONFLICT
    unchanged(before, lib.path)
    assert command(lib, "field", chatlib.edit_field(chat_id(0), ["L=mine"])).exit_code == chatlib.EXIT_OK  # keep it
    assert lib.sync_ok().result.startswith("nothing to do")
    assert_in_step(lib.path)


def test_another_command_after_the_crash_does_its_own_work_too(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, tags=[VS], fields={"L": "2"})
    crash_in_sync(lib, monkeypatch, "change a field")
    untag(lib, 1, RIFT)
    report = command(lib, "tag", chatlib.edit_tag(chat_id(2), [CODE]))
    assert report.exit_code == chatlib.EXIT_OK and any("tag added to a chat: [C] three: Code" in t for t in lines(report, "DONE")), report.render()
    assert [t.splitlines()[0] for t in lines(lib.sync(), "ASK")] == ["[B] two, tag 'RiftLauncher'"]


def test_a_tag_made_again_as_agreed_comes_back_to_its_chats_after_a_crash(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    with lib.window() as window:
        window.remove_tag(lib.tag(CODE)["ts_id"])
    crash_in_sync(lib, monkeypatch, "tag chats", overwrite=code_of(lib.sync()))
    assert lib.sync().exit_code == chatlib.EXIT_OK
    assert_in_step(lib.path)


@pytest.mark.parametrize("which", ["chat.json", "tags.json"])
def test_files_edited_after_the_crash_win(lib: Library, monkeypatch: pytest.MonkeyPatch, which: str) -> None:
    lib.put(tags=[*lib.tags, a_tag("New")])
    lib.edit_chat(0, tags=[CODE, "New"])
    crash_in_sync(lib, monkeypatch, "untag chats")
    if which == "chat.json":
        lib.edit_chat(1, title="[B] edited afterwards")
    else:
        lib.edit_tag(CODE, aliases=["Programming"])
    report = lib.sync_ok()
    assert any(f"{which} was edited" in t for t in lines(report, "NOTE")), report.render()
    if which == "chat.json":
        assert lib.chats[1]["title"] == "[B] edited afterwards"
    else:
        assert lib.tag(CODE)["aliases"] == ["Programming"]
    assert_in_step(lib.path)
    assert [t["name"] for t in lib.tags].count("New") == 1
    no_leftovers(lib)


def test_an_edit_survives_two_crashes(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.edit_chat(0, tags=[CODE], fields={"L": "2"})
    crash_in_sync(lib, monkeypatch, "untag chats")
    lib.edit_chat(1, title="[B] edited afterwards")
    crash_in_sync(lib, monkeypatch, "change a field")
    lib.sync_ok()
    assert lib.chats[1]["title"] == "[B] edited afterwards"
    assert_in_step(lib.path)


def test_a_cut_off_command_can_be_repeated_after_an_edit(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    edit = chatlib.edit_tag(chat_id(2), [CODE])
    with monkeypatch.context() as patch:
        at(patch, "write chat.json", crash)
        with pytest.raises(Crash):
            command(lib, "tag", edit, request="tag 24444444 Code")
    lib.edit_chat(1, title="[B] edited afterwards")
    report = command(lib, "tag", edit, request="tag 24444444 Code")
    assert report.exit_code == chatlib.EXIT_OK and any("tag 24444444 Code" in t for t in lines(report, "NOTE")), report.render()
    assert lib.chats[2]["tags"] == [CODE] and lib.chats[1]["title"] == "[B] edited afterwards"
    lib.sync_ok()
    assert_in_step(lib.path)


# --------------------------------------------------------------------------- saved in an editor while chatlib works


@pytest.mark.parametrize("step", ["untag chats", "write tags.json", "write chat.json"])
def test_saved_in_an_editor_meanwhile(lib: Library, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    lib.put(tags=[*lib.tags, a_tag("New")])
    lib.edit_chat(0, tags=[CODE, "New"])
    with monkeypatch.context() as patch:
        at(patch, step, lambda: lib.edit_chat(1, title="[B] saved in this very moment"))
        report = lib.sync_ok()
    assert any("chat.json was edited" in t for t in lines(report, "NOTE")), report.render()
    assert lib.chats[1]["title"] == "[B] saved in this very moment"
    no_leftovers(lib)
    lib.sync_ok()
    assert_in_step(lib.path)


def test_saved_in_an_editor_that_holds_the_file(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """The editor has chat.json open while it saves: chatlib can't replace the file for a moment, and mustn't
    replace the new one afterwards."""
    lib.edit_chat(0, tags=[CODE])
    real_write = chatlib.write_file
    held = []

    def write_file(path, *args, **options):
        if path.name == "chat.json" and not held:
            held.append(1)
            lib.edit_chat(1, title="[B] just saved")
            raise PermissionError(13, "held by an editor")
        return real_write(path, *args, **options)

    monkeypatch.setattr(chatlib, "write_file", write_file)
    lib.sync_ok()
    assert held and lib.chats[1]["title"] == "[B] just saved"


def test_nothing_to_do_but_chat_json_saved_meanwhile(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    (lib.path / ".chatlib" / "last-sync.json").unlink()  # so that this file has to be written
    real_run = chatlib.Planner.run

    def run(self):
        lib.edit_chat(1, title="[B] saved in this very moment")
        return real_run(self)

    with monkeypatch.context() as patch:
        patch.setattr(chatlib.Planner, "run", run)
        lib.sync_ok()
    no_leftovers(lib)
    assert lib.chats[1]["title"] == "[B] saved in this very moment"


def test_a_write_protected_file_never_leads_to_a_crash_loop(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "WAIT_SECONDS", 0.3)
    lib.put(tags=[*lib.tags, a_tag("New")])
    path = lib.path / "tags.json"
    path.chmod(stat.S_IREAD)
    try:
        for _ in range(3):
            with pytest.raises(chatlib.LockedError, match="in use by another program, or write-protected"):
                lib.sync()
    finally:
        path.chmod(stat.S_IREAD | stat.S_IWRITE)
    lib.sync_ok()
    assert_in_step(lib.path)


def test_two_crashes_with_a_new_tag(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.put(tags=[*lib.tags, a_tag("New")])
    crash_in_sync(lib, monkeypatch, "write tags.json")
    crash_in_sync(lib, monkeypatch, "write tags.json")
    lib.sync_ok()
    assert_in_step(lib.path)


# --------------------------------------------------------------------------- the way out


def test_an_unreadable_record_names_the_file_to_delete(lib: Library) -> None:
    path = lib.path / ".chatlib" / "unfinished.json"
    path.write_text('{"format": 1}', encoding="utf-8")
    with pytest.raises(chatlib.CheckStop, match="can't be read") as caught:
        lib.sync()
    assert f"delete this file and nothing else: {path}" in str(caught.value)
    path.unlink()
    assert lib.sync_ok().result.startswith("nothing to do")


def test_a_note_file_of_your_own_in_chatlibs_folder_stays(lib: Library) -> None:
    folder = lib.path / ".chatlib"
    (folder / "backup-before-cleanup").mkdir()
    (folder / "backup-before-cleanup" / "chat.json").write_text("mine")
    (folder / "new-tags.json").write_text("mine")
    (folder / "old.tmp").write_text("mine")
    lib.edit_chat(0, tags=[])
    lib.sync_ok()
    assert (folder / "backup-before-cleanup" / "chat.json").exists() and (folder / "new-tags.json").exists() and (folder / "old.tmp").exists()
    assert not (folder / "tmp").exists()


def test_chats_as_a_file_is_refused(lib: Library) -> None:
    for path in (lib.path / "chats").iterdir():
        path.unlink()
    os.rmdir(lib.path / "chats")
    (lib.path / "chats").write_text("x")
    with pytest.raises(chatlib.CheckStop, match="is a file, not a folder"):
        lib.sync()


def test_a_new_tag_renamed_there_after_the_crash_is_not_made_twice(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """The write that was cut off had made it already: the record has its number."""
    lib.put(tags=[*lib.tags, a_tag("Blender")])
    lib.edit_chat(0, tags=[VS, CODE, "Blender"])
    crash_in_sync(lib, monkeypatch, "tag chats")
    rename_there(lib, "Blender", "Blender 3D")
    report = lib.sync()
    assert [t.splitlines()[:2] for t in lines(report, "ASK")] == [["tag 'Blender', name", "TagStudio: Blender 3D"]], report.render()
    names = [t["name"] for t in read_library(lib.path)["tags"].values()]
    assert names.count("Blender 3D") == 1 and "Blender" not in names
    lib.edit_tag("Blender", name="Blender 3D")  # keep it
    lib.edit_chat(0, tags=[VS, CODE, "Blender 3D"])
    assert not lines(lib.sync_ok(), "DONE")
    assert_in_step(lib.path)


def test_a_new_tag_deleted_there_after_the_crash_is_asked_about(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.put(tags=[*lib.tags, a_tag("Blender")])
    lib.edit_chat(0, tags=[VS, CODE, "Blender"])
    crash_in_sync(lib, monkeypatch, "tag chats")
    number = next(i for i, t in read_library(lib.path)["tags"].items() if t["name"] == "Blender")
    with lib.window() as window:
        window.remove_tag(number)
    report = lib.sync()
    assert [t.splitlines()[:2] for t in lines(report, "ASK")] == [["tag 'Blender'", "TagStudio: deleted"]], report.render()
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def rename_there(lib: Library, old: str, new: str) -> None:
    number = next(i for i, t in read_library(lib.path)["tags"].items() if t["name"] == old)
    with lib.window() as window:
        tag = window.get_tag(number)
        tag.name = new
        window.update_tag(tag)


def test_tagstudio_saving_other_things_all_the_time(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """Nothing to ask about, but never a quiet moment for the first change."""
    from tagstudio.core.library.alchemy.models import Tag

    lib.edit_chat(0, fields={"L": "2"})
    names = iter(range(100))

    def busy() -> None:
        with lib.window() as window:
            window.add_tag(Tag(f"Own {next(names)}"))

    backups = len(chatlib.list_backups(lib.path))
    with monkeypatch.context() as patch:
        at(patch, "make a backup", busy, once=False)
        with pytest.raises(chatlib.LockedError, match="keeps saving something(.|\n)*Nothing was changed"):
            lib.sync()
    assert ("L", "1") in read_library(lib.path)["entries"][lib.entry_id(0)]["fields"]
    assert len(chatlib.list_backups(lib.path)) == backups
    no_leftovers(lib)
    lib.sync_ok()


def test_saved_in_tagstudio_while_files_are_renamed(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """Many renames take a while: chatlib looks again before it changes anything in TagStudio itself."""
    lib.edit_chat(0, title="[A] renamed", fields={"L": "2"})
    with monkeypatch.context() as patch:
        at(patch, "rename a file", lambda: set_field(lib, 0, "mine"))
        report = lib.sync_ok()
    assert any("field 'L': 'mine' in TagStudio, but '2' here. Left as it is" in t for t in lines(report, "NOTE")), report.render()
    assert ("L", "mine") in read_library(lib.path)["entries"][lib.entry_id(0)]["fields"]
    report = lib.sync()
    assert "TagStudio: 'mine'\nchatlib:   '2'" in lines(report, "ASK")[0]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_the_list_of_differences_goes_when_they_are_solved(lib: Library) -> None:
    lib.put(tags=[*lib.tags, *(a_tag(f"T{n}") for n in range(40))])
    lib.sync_ok()
    with lib.window() as window:
        for tag in lib.tags[-40:]:
            window.remove_tag(tag["ts_id"])
    report = lib.sync()
    assert (lib.path / ".chatlib" / "differences.txt").exists()
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)  # also: nothing else in .chatlib/
