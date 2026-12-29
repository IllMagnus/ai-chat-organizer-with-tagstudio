"""What the user changes while chatlib is working, or after a write was cut off: in TagStudio's window,
in chat.json and tags.json. Nothing of it may be lost, and chatlib must never get stuck."""

import json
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


def test_only_saving_the_file_again_is_no_edit(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """E.g. by an editor that lays it out differently. chatlib's own keys in it are older than the write."""
    lib.edit_chat(0, title="[A] renamed")
    crash_in_sync(lib, monkeypatch, "write chat.json")
    path = lib.path / "chat.json"
    path.write_text(chatlib.json.dumps(chatlib.read_json(path), indent=4), encoding="utf-8")
    assert not any("was edited" in t for t in lines(lib.sync_ok(), "NOTE"))
    assert_in_step(lib.path)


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


@pytest.mark.parametrize("damage", [{"target": None}, {"format": 2}, {"target": {"tags": [], "chats": [a_chat(0, "[A] one", [CODE])]}}])
def test_an_unreadable_record_names_the_file_to_delete(lib: Library, monkeypatch: pytest.MonkeyPatch, damage: dict) -> None:
    lib.edit_chat(0, tags=[])
    crash_in_sync(lib, monkeypatch, "write chat.json")
    path = lib.path / ".chatlib" / "unfinished.json"
    path.write_text(json.dumps({**chatlib.read_json(path), **damage}), encoding="utf-8")
    with pytest.raises(chatlib.CheckStop, match="can't be read") as caught:
        lib.sync()
    assert f"delete this file and nothing else: {path}" in str(caught.value)
    path.unlink()
    lib.sync_ok()
    assert_in_step(lib.path)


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


# --------------------------------------------------------------------------- saved in TagStudio while the write is well under way


def add_own_field(lib: Library, n: int, name: str, text: str) -> None:
    from tagstudio.core.library.alchemy.fields import TextField

    with lib.window() as window:
        window.add_field_to_entries(lib.entry_id(n), TextField(name=name, value=text))


@pytest.mark.parametrize("what", ["change", "remove", "add"])
def test_a_field_saved_there_in_the_middle_of_a_write(lib: Library, monkeypatch: pytest.MonkeyPatch, what: str) -> None:
    """After chatlib's last look, but before its change: a long write needs seconds between the two."""
    fields = {"change": {"L": "2"}, "remove": {}, "add": {"L": "1", "M": "ours"}}[what]
    lib.edit_chat(0, tags=[VS], fields=fields)  # `untag chats` comes before the fields
    there = (lambda: add_own_field(lib, 0, "M", "mine")) if what == "add" else (lambda: set_field(lib, 0, "mine"))
    with monkeypatch.context() as patch:
        at(patch, "untag chats", there)
        report = lib.sync_ok()
    texts = [value for _name, value in read_library(lib.path)["entries"][lib.entry_id(0)]["fields"]]
    assert "mine" in texts and "2" not in texts and "ours" not in texts
    assert any("field" in t and "Left as it is" in t for t in lines(report, "NOTE")), report.render()
    report = lib.sync()
    assert "TagStudio: 'mine'" in lines(report, "ASK")[0]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_a_tag_saved_there_in_the_middle_of_a_write(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.put(tags=[*lib.tags, a_tag("New")])
    lib.edit_tag(RIFT, aliases=["Rift", "here"])
    with monkeypatch.context() as patch:
        at(patch, "make a tag", lambda: lib.save_tag(RIFT, aliases=["Rift", "there"]))
        report = lib.sync_ok()
    assert read_library(lib.path)["tags"][lib.tag(RIFT)["ts_id"]]["aliases"] == {"Rift", "there"}
    assert any("tag 'RiftLauncher', aliases" in t and "Left as it is" in t for t in lines(report, "NOTE")), report.render()
    lib.sync_ok(overwrite=code_of(lib.sync()))
    assert_in_step(lib.path)


def test_a_chat_gets_a_note_in_the_middle_of_its_removal(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    lib.put(tags=[*lib.tags, a_tag("New")], chats=lib.chats[1:])
    code = code_of(lib.sync())
    entry = next(i for i, e in read_library(lib.path)["entries"].items() if "[A] one" in e["path"])

    def note() -> None:
        from tagstudio.core.library.alchemy.fields import TextField

        with lib.window() as window:
            window.add_field_to_entries(entry, TextField(name="My notes", value="important"))

    with monkeypatch.context() as patch:
        at(patch, "make a tag", note)
        lib.sync_ok(overwrite=code)
    assert ("My notes", "important") in read_library(lib.path)["entries"][entry]["fields"]
    report = lib.sync()
    assert "My notes" in lines(report, "ASK")[0]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_a_file_saved_in_the_middle_of_a_write(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """The user puts another link into the very file that chatlib is about to write."""
    lib.edit_chat(0, title="[A] renamed")  # a file is renamed first
    lib.edit_chat(1, url="https://claude.ai/chat/ours")
    with monkeypatch.context() as patch:
        at(patch, "rename a file", lambda: lib.file(1).write_bytes(chatlib.url_file_content("https://example.com/theirs")))
        report = lib.sync_ok()
    assert chatlib.read_url_file(lib.file(1)) == "https://example.com/theirs", report.render()
    report = lib.sync()
    assert "the file: https://example.com/theirs" in lines(report, "ASK")[0]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


# --------------------------------------------------------------------------- what chatlib writes, it must be able to read


def test_a_file_name_chatlib_would_refuse_itself(lib: Library) -> None:
    """A pasted title with a no-break space in front. chatlib leaves the name, but doesn't put it into chat.json."""
    os.rename(lib.file(1), lib.path / "chats" / "\u00a0my own name__14444444.url")
    assert command(lib, "tag", chatlib.edit_tag(chat_id(1), [CODE])).exit_code == chatlib.EXIT_OK
    chatlib.load_catalog(lib.path)
    report = lib.sync()
    assert "file name" in lines(report, "ASK")[0]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_files_exchanged_by_hand_and_a_command_on_one_of_them(lib: Library) -> None:
    a, b = lib.chats[0]["file"], lib.chats[1]["file"]
    lib.edit_chat(0, file=b)
    lib.edit_chat(1, file=a)
    assert command(lib, "field", chatlib.edit_field(chat_id(0), ["L=2"])).exit_code == chatlib.EXIT_OK
    chatlib.load_catalog(lib.path)
    assert lib.chats[0]["file"] == a and lib.chats[1]["file"] is None
    lib.sync_ok()
    assert [c["file"] for c in lib.chats[:2]] == [a, b]
    assert_in_step(lib.path)


def test_file_dates_a_zip_cannot_hold(lib: Library) -> None:
    """E.g. from another program, or a clock that was wrong: every backup would fail."""
    os.utime(lib.path / "chat.json", (0, 0))
    os.utime(lib.path / "tags.json", (2**33, 2**33))
    lib.edit_chat(0, tags=[])
    lib.sync_ok()
    assert_in_step(lib.path)


@pytest.mark.parametrize("damage", [{"parents": None}, {"tags": None}, {"fields": []}, {"file": 5}, {"name": None}, {"id": "x"}])
def test_a_damaged_record_of_the_last_write(lib: Library, damage: dict) -> None:
    path = lib.path / ".chatlib" / "last-sync.json"
    data = chatlib.read_json(path)
    for entry in [*data["tags"], *data["chats"]]:
        entry.update({k: v for k, v in damage.items() if k in entry and not (k == "id" and isinstance(entry[k], str))})
    path.write_text(json.dumps(data), encoding="utf-8")
    report = lib.sync_ok()
    assert any("last-sync.json can't be used" in t for t in lines(report, "NOTE")), report.render()
    assert not lines(report, "DONE") and not any("can't be used" in t for t in lines(lib.sync_ok(), "NOTE"))
    assert_in_step(lib.path)


def test_a_cut_off_command_in_a_rebuilt_library(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """New tags get numbers that others had before: the record of the write must stay readable."""
    import shutil

    shutil.rmtree(lib.path / ".TagStudio")
    chatlib.run_init(lib.real.base, library=lib.path)
    edit = chatlib.edit_tag(chat_id(2), [CODE])
    report = command(lib, "tag", edit)
    with monkeypatch.context() as patch, pytest.raises(Crash):
        at(patch, "add entries", crash)
        command(lib, "tag", edit, overwrite=code_of(report))
    report = lib.sync()
    assert any("was cut off" in t for t in lines(report, "NOTE"))
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


# --------------------------------------------------------------------------- lists made again, ids corrected


def test_a_lost_list_after_a_cut_off_write(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """`init` makes it as the cut-off write wanted it, with the edits by hand that were in it."""
    lib.edit_chat(0, title="[A] typed by hand", fields={"L": "typed by hand"})
    wanted = lib.chats
    crash_in_sync(lib, monkeypatch, "write chat.json")
    (lib.path / "chat.json").unlink()
    report = chatlib.run_init(lib.real.base, library=lib.path)
    assert any("chat.json" in t and "cut off" in t for t in lines(report, "MADE")), report.render()
    report = lib.sync_ok()
    assert not any("was edited" in t for t in lines(report, "NOTE"))
    assert [(c["title"], c["fields"]) for c in lib.chats] == [(c["title"], c["fields"]) for c in wanted]
    assert_in_step(lib.path)


@pytest.mark.parametrize("how", ["a lost number", "exchanged numbers"])
@pytest.mark.parametrize("what", ["init", "add"])
def test_lists_made_again_name_the_right_tags(lib: Library, how: str, what: str) -> None:
    """tags.json was edited by hand meanwhile: a tag without its number, or two with exchanged ones."""
    before = {c["id"]: c["tags"] for c in lib.chats}
    code, rift = lib.tag(CODE)["ts_id"], lib.tag(RIFT)["ts_id"]
    numbers = {code: None} if how == "a lost number" else {code: rift, rift: code}
    lib.put(tags=[{**t, "ts_id": numbers.get(t["ts_id"], t["ts_id"])} for t in lib.tags])
    if what == "init":
        (lib.path / "chat.json").unlink()
        chatlib.run_init(lib.real.base, library=lib.path)
    else:
        chat = lib.chats[0]
        lib.put(chats=lib.chats[1:])
        assert command(lib, "add", chatlib.edit_add(chat["url"], chat["title"])).exit_code == chatlib.EXIT_OK
    assert {c["id"]: c["tags"] for c in lib.chats} == before
    assert not lines(lib.sync_ok(), "ASK")
    assert_in_step(lib.path)


def test_removing_a_chat_whose_id_was_just_corrected(lib: Library) -> None:
    lib.put(chats=[{**c, "id": "the-right-id"} if c["id"] == chat_id(1) else c for c in lib.chats])
    report = command(lib, "remove", chatlib.edit_remove("the-right-id"))
    assert any("chat removed" in t for t in lines(report, "DONE")), report.render()
    assert len(assert_in_step(lib.path)["files"]) == 2
    assert lib.sync_ok().result.startswith("nothing to do")
