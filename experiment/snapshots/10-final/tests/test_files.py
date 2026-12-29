"""Files, links and ids that were changed outside chatlib: renamed, moved, copied, mixed up in chat.json.
The user's own tags and notes must stay with the right chat, and nothing is taken for another chat's."""

import os
import shutil
import unicodedata

import pytest

import chatlib
from helpers import (
    CHATS, CODE, TAGS, Library, Real, a_chat, assert_in_step, chat_id, code_of, lines, read_library, tagstudio_refresh, unchanged, snapshot,
)  # fmt: skip


def give_own_things(lib: Library, n: int, text: str) -> None:
    """What a user adds in TagStudio's window: a tag of their own and a note."""
    from tagstudio.core.library.alchemy.fields import TextField
    from tagstudio.core.library.alchemy.models import Tag

    entry = lib.entry_id(n)
    with lib.window() as window:
        window.add_tags_to_entries(entry, window.add_tag(Tag(f"Own {text}")).id)
        window.add_field_to_entries(entry, TextField(name="My notes", value=text))


def own_things_of(lib: Library, n: int) -> list[str]:
    """The user's own notes on a chat now."""
    actual = read_library(lib.path)
    path = next(c["file"] for c in lib.chats if c["title"] == CHATS[n]["title"] or c["id"] == chat_id(n))
    entry = next(e for e in actual["entries"].values() if e["path"] == path)
    names = {actual["tags"][t]["name"] for t in entry["tags"]}
    notes = [value for name, value in entry["fields"] if name == "My notes"]
    assert names & {f"Own {text}" for text in notes} == {f"Own {text}" for text in notes}
    return notes


@pytest.fixture
def owned(lib: Library) -> Library:
    """The small library, with own things on the first two chats."""
    give_own_things(lib, 0, "zero")
    give_own_things(lib, 1, "one")
    return lib


OWN = ("Own zero", "Own one")


# --------------------------------------------------------------------------- mixed up in chat.json


def test_exchanged_files_in_chat_json_do_no_harm(owned: Library) -> None:
    a, b = owned.chats[0]["file"], owned.chats[1]["file"]
    owned.edit_chat(0, file=b)
    owned.edit_chat(1, file=a)
    owned.sync_ok()
    assert (own_things_of(owned, 0), own_things_of(owned, 1)) == (["zero"], ["one"])
    assert (owned.chats[0]["file"], owned.chats[1]["file"]) == (a, b)  # put right
    assert_in_step(owned.path, own_tags=OWN)


def test_a_file_in_chat_json_that_belongs_to_nobody_is_not_taken(owned: Library) -> None:
    bookmark = owned.path / "chats" / "my bookmark.url"
    bookmark.write_bytes(chatlib.url_file_content("https://example.com/mine"))
    tagstudio_refresh(owned.path)
    owned.edit_chat(0, file="chats/my bookmark.url")
    owned.sync_ok()
    assert bookmark.exists() and own_things_of(owned, 0) == ["zero"]
    assert_in_step(owned.path, own_tags=OWN, strays=1)


def test_a_corrected_id_is_the_same_chat(owned: Library) -> None:
    entry, new_id = owned.entry_id(0), "04444444-4444-4444-4444-444444444445"
    owned.put(chats=[{**c, "id": new_id} if c["id"] == chat_id(0) else c for c in owned.chats])
    report = owned.sync_ok()
    assert any("id" in t and new_id in t for t in lines(report, "NOTE"))
    assert next(i for i, e in read_library(owned.path)["entries"].items() if e["path"] == owned.chats[0]["file"]) == entry
    assert own_things_of(owned, 0) == ["zero"]
    assert_in_step(owned.path, own_tags=OWN)
    assert owned.sync_ok().result.startswith("nothing to do")


def test_a_corrected_id_and_link(owned: Library) -> None:
    new_id = "94444444-4444-4444-4444-444444444444"
    owned.edit_chat(0, id=new_id, url=f"https://claude.ai/chat/{new_id}")
    owned.sync_ok()
    assert owned.chats[0]["file"].endswith("__94444444.url") and own_things_of(owned, 0) == ["zero"]
    assert_in_step(owned.path, own_tags=OWN)


def test_exchanged_ids(owned: Library) -> None:
    """The link decides which chat is which."""
    a, b = chat_id(0), chat_id(1)
    owned.put(chats=[{**c, "id": {a: b, b: a}.get(c["id"], c["id"])} for c in owned.chats])
    owned.sync_ok()
    actual = assert_in_step(owned.path, own_tags=OWN)
    notes = {e["path"]: [v for n, v in e["fields"] if n == "My notes"] for e in actual["entries"].values()}
    titles = {c["title"]: notes[c["file"]] for c in owned.chats}
    assert titles[CHATS[0]["title"]] == ["zero"] and titles[CHATS[1]["title"]] == ["one"]


def test_a_chat_block_copied_by_hand_is_a_new_chat(owned: Library) -> None:
    """Copied in chat.json from another chat, with every line changed, also `file`."""
    copy = {**owned.chats[0], **a_chat(5, "[New] copied block", [CODE]), "file": "chats/[New] copied block__54444444.url"}
    owned.put(chats=[*owned.chats, copy])
    owned.sync_ok()
    assert_in_step(owned.path, own_tags=OWN)


# --------------------------------------------------------------------------- ids that start alike


@pytest.fixture
def alike(real: Real) -> Library:
    """Ids made of words, as some websites have them: two chats with the short id "how-do-i"."""
    lib = Library(real)
    install = {**a_chat(0, "Installing mods", [CODE]), "id": "how-do-i-install-mods", "url": "https://example.com/how-do-i-install-mods"}
    remove = {**a_chat(1, "Removing mods", [CODE]), "id": "how-do-i-remove-mods", "url": "https://example.com/how-do-i-remove-mods"}
    lib.put(TAGS, [install, remove])
    lib.sync_ok()
    return lib


@pytest.mark.parametrize("what", ["renamed twice", "moved"])
def test_ids_that_start_alike_do_not_mix_chats(alike: Library, what: str) -> None:
    from tagstudio.core.library.alchemy.fields import TextField

    install, remove = (alike.path / c["file"] for c in alike.chats)
    with alike.window() as window:
        entry = next(i for i, e in read_library(alike.path)["entries"].items() if e["path"].startswith("chats/Removing"))
        window.add_field_to_entries(entry, TextField(name="My notes", value="belongs to removing"))
    if what == "moved":
        (alike.path / "chats" / "games").mkdir()
        os.rename(remove, alike.path / "chats" / "games" / remove.name)
        tagstudio_refresh(alike.path)
    else:
        os.rename(remove, remove.with_name("first__how-do-i.url"))
        tagstudio_refresh(alike.path)
        os.rename(remove.with_name("first__how-do-i.url"), remove.with_name("second__how-do-i.url"))
    report = alike.sync()
    if report.exit_code == chatlib.EXIT_CONFLICT:
        report = alike.sync(overwrite=code_of(report))
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    notes = {e["path"]: [v for n, v in e["fields"] if n == "My notes"] for e in read_library(alike.path)["entries"].values()}
    assert notes[alike.chats[0]["file"]] == []  # "Installing" didn't get the other one's note
    assert ["belongs to removing"] in notes.values()  # and it still exists


# --------------------------------------------------------------------------- renamed or moved


@pytest.mark.parametrize("synced_there", [False, True])
@pytest.mark.parametrize("name", ["KeyLock.url", "games/KeyLock.url", "games/{}", "../Other/{}"])
def test_a_renamed_or_moved_file_is_asked_about_and_brought_back(owned: Library, name: str, synced_there: bool) -> None:
    old = owned.file(0)
    new = (owned.path / "chats" / name.format(old.name)).resolve()
    new.parent.mkdir(exist_ok=True)
    os.rename(old, new)
    if synced_there:
        tagstudio_refresh(owned.path)
    elif ".." in name:
        pytest.skip("outside chats/, chatlib knows a file only through TagStudio")
    before = snapshot(owned.path)
    report = owned.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT, report.render()
    asked = "\n".join(lines(report, "ASK"))
    assert "KeyLock fork cleanup, file name" in asked and new.relative_to(owned.path / "chats", walk_up=True).as_posix() in asked
    assert "deleted" not in asked and "in no chat of" not in report.render()
    unchanged(before, owned.path)
    owned.sync_ok(overwrite=code_of(report))
    assert old.exists() and not new.exists() and own_things_of(owned, 0) == ["zero"]
    assert_in_step(owned.path, own_tags=OWN)


@pytest.mark.parametrize("synced_there", [False, True])
def test_a_file_name_without_the_id_can_be_kept_as_the_title(owned: Library, synced_there: bool) -> None:
    os.rename(owned.file(0), owned.path / "chats" / "KeyLock.url")
    if synced_there:
        tagstudio_refresh(owned.path)
    report = owned.sync()
    assert f'rename {chat_id(0)} KeyLock --library' in "\n".join(lines(report, "ASK"))
    chatlib.run_write("rename", chatlib.edit_rename(chat_id(0), "KeyLock"), owned.real.base, library=owned.path)
    assert owned.chats[0]["file"] == "chats/KeyLock__04444444.url" and owned.file(0).exists()
    assert own_things_of(owned, 0) == ["zero"]
    assert owned.sync_ok().result.startswith("nothing to do")
    assert_in_step(owned.path, own_tags=OWN)


def test_other_commands_leave_a_renamed_file_and_sync_still_asks(lib: Library) -> None:
    os.rename(lib.file(1), lib.path / "chats" / "my own name__14444444.url")
    report = chatlib.run_write("untag", chatlib.edit_untag(chat_id(1), [CODE]), lib.real.base, library=lib.path)
    assert any("file name" in t and "Left as it is" in t for t in lines(report, "NOTE"))
    assert (lib.path / "chats" / "my own name__14444444.url").exists()
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT and "file name" in "\n".join(lines(report, "ASK"))
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_both_sides_renamed(lib: Library) -> None:
    os.rename(lib.file(1), lib.path / "chats" / "my own name__14444444.url")
    lib.edit_chat(1, title="[Rift] new title")
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT
    assert "the file: my own name__14444444.url\nchatlib:  [Rift] new title__14444444.url" in "\n".join(lines(report, "ASK"))


def test_only_small_and_capital_letters_renamed(lib: Library) -> None:
    os.rename(lib.file(1), lib.file(1).with_name("[RIFTLAUNCHER] installation backup__14444444.url"))
    assert lib.sync().exit_code == chatlib.EXIT_CONFLICT


def test_a_name_with_split_accents_is_put_right(lib: Library) -> None:
    """macOS, some zip and some cloud programs write è as e + accent: another name for Windows and TagStudio."""
    old = lib.file(2)
    os.rename(old, old.with_name(unicodedata.normalize("NFD", old.name)))
    with lib.window() as window:
        window.remove_entries([lib.entry_id(2)])
    lib.sync_ok()
    assert [p.name for p in (lib.path / "chats").iterdir() if "Caff" in p.name] == [old.name]
    assert_in_step(lib.path)


def test_a_copy_in_another_folder_is_left_alone(owned: Library) -> None:
    from tagstudio.core.library.alchemy.fields import TextField

    copy = owned.path / "chats" / "favourites" / owned.file(0).name
    copy.parent.mkdir()
    shutil.copy(owned.file(0), copy)
    tagstudio_refresh(owned.path)
    copied = copy.relative_to(owned.path).as_posix()
    entry = next(i for i, e in read_library(owned.path)["entries"].items() if e["path"] == copied)
    with owned.window() as window:
        window.add_field_to_entries(entry, TextField(name="My notes", value="on the copy"))
    before = read_library(owned.path)["entries"][entry]
    owned.edit_chat(0, tags=[CODE])
    owned.sync_ok()
    os.rename(owned.file(0), owned.path / "chats" / "Renamed.url")  # that's the chat's file then, not the copy
    owned.sync_ok(overwrite=code_of(owned.sync()))
    assert copy.exists() and read_library(owned.path)["entries"][entry] == before
    assert own_things_of(owned, 0) == ["zero"]
    # and deleting the chat doesn't touch the copy either
    chatlib.run_write("remove", chatlib.edit_remove(chat_id(0)), owned.real.base, library=owned.path)
    report = owned.sync()
    assert copy.exists() and read_library(owned.path)["entries"][entry] == before, report.render()


def test_removing_a_chat_leaves_a_moved_file_where_it_is(owned: Library) -> None:
    moved = owned.path / "chats" / "archive" / "old.url"
    moved.parent.mkdir()
    os.rename(owned.file(0), moved)
    tagstudio_refresh(owned.path)
    report = chatlib.run_write("remove", chatlib.edit_remove(chat_id(0)), owned.real.base, library=owned.path)
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert any("archive/old.url" in t for t in lines(report, "NOTE")) and moved.exists()
    assert ["zero"] in [[v for n, v in e["fields"] if n == "My notes"] for e in read_library(owned.path)["entries"].values()]


# --------------------------------------------------------------------------- the chats/ folder


def test_a_missing_chats_folder_is_made_again(owned: Library) -> None:
    shutil.rmtree(owned.path / "chats")
    owned.sync_ok()
    assert (own_things_of(owned, 0), own_things_of(owned, 1)) == (["zero"], ["one"])
    assert_in_step(owned.path, own_tags=OWN)


def test_a_renamed_chats_folder(owned: Library) -> None:
    os.rename(owned.path / "chats", owned.path / "my chats")
    tagstudio_refresh(owned.path)
    report = owned.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT and "deleted" not in "\n".join(lines(report, "ASK")), report.render()
    owned.sync_ok(overwrite=code_of(report))
    assert (own_things_of(owned, 0), own_things_of(owned, 1)) == (["zero"], ["one"])
    assert_in_step(owned.path, own_tags=OWN)


def test_a_chats_folder_in_capitals(lib: Library) -> None:
    os.rename(lib.path / "chats", lib.path / "x")
    os.rename(lib.path / "x", lib.path / "Chats")
    tagstudio_refresh(lib.path)
    lib.put(chats=[*lib.chats, a_chat(5, "[New] one", [CODE])])
    lib.sync_ok()
    tagstudio_refresh(lib.path)
    assert len(read_library(lib.path)["entries"]) == 4
    assert lib.sync_ok().result.startswith("nothing to do")


# --------------------------------------------------------------------------- too long


def test_a_path_that_is_too_long_is_refused_before_anything_changes(lib: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """Many Windows installations can't handle paths over 259 characters."""
    monkeypatch.setattr(chatlib, "_long_paths_work", lambda: False)
    monkeypatch.setattr(chatlib, "PATH_LIMIT", len(str(lib.path)) + 80)
    lib.put(chats=[*lib.chats, a_chat(5, "x" * 90, [CODE])])
    lib.edit_chat(0, title="[VS] renamed")
    before = snapshot(lib.path)
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CHECK and "too long for Windows" in report.render()
    unchanged(before, lib.path)


# --------------------------------------------------------------------------- the link in the file


@pytest.mark.parametrize(
    "content",
    [
        "[InternetShortcut]\r\nURL=https://example.com/new\r\n".encode("utf-16"),
        b"[InternetShortcut]\r\nURL = https://example.com/new\r\n",
        b"[InternetShortcut]\r\nIconIndex=0\r\nurl=https://example.com/new",
        b"[internetshortcut]\nURL=https://example.com/new\n[Other]\nURL=x",
    ],
)
def test_a_link_changed_in_the_file_is_asked_about_in_every_form(lib: Library, content: bytes) -> None:
    lib.file(1).write_bytes(content)
    assert chatlib.read_url_file(lib.file(1)) == "https://example.com/new"
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT and "https://example.com/new" in "\n".join(lines(report, "ASK"))


@pytest.mark.parametrize(("content", "asked"), [(b"", False), (b"[InternetShortcut]\r\n", False), (b"[InternetShortcut]\r\nURL=\r\n", False), (b"my own words", True)])
def test_only_an_empty_file_is_written_again_without_asking(lib: Library, content: bytes, asked: bool) -> None:
    lib.file(1).write_bytes(content)
    report = lib.sync()
    assert (report.exit_code == chatlib.EXIT_CONFLICT) == asked, report.render()
    lib.sync_ok(**({"overwrite": code_of(report)} if asked else {}))
    assert_in_step(lib.path)


# --------------------------------------------------------------------------- cut off in the middle


class Crash(BaseException):
    pass


@pytest.mark.parametrize("name", ["KeyLock.url", "games/KeyLock.url", "games/{}", "../Other/{}"])
@pytest.mark.parametrize("crash", [True, False])
def test_own_things_stay_when_moving_a_file_back_is_cut_off(owned: Library, name: str, crash: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    """TagStudio had followed the file, so the entry has its other path, where no file is any more after the
    first step. crash=False: no crash, but TagStudio saves something just then, and chatlib looks again."""
    old = owned.file(0)
    new = (owned.path / "chats" / name.format(old.name)).resolve()
    new.parent.mkdir(exist_ok=True)
    os.rename(old, new)
    tagstudio_refresh(owned.path)
    code = code_of(owned.sync())
    entry = next(i for i, e in read_library(owned.path)["entries"].items() if e["path"] == new.relative_to(owned.path).as_posix())

    def at_this_point(step: str) -> None:
        if step == "move an entry" and crash:
            raise Crash
        if step == "rename a file" and not crash:
            give_own_things(owned, 1, "meanwhile")

    with monkeypatch.context() as patch:
        patch.setattr(chatlib, "checkpoint", at_this_point)
        try:
            owned.sync_ok(overwrite=code)
        except Crash:
            assert crash
    owned.sync_ok()
    assert old.exists() and not new.exists() and own_things_of(owned, 0) == ["zero"] and owned.entry_id(0) == entry
    assert_in_step(owned.path, own_tags=(*OWN, "Own meanwhile"))


def test_a_cut_off_removal_of_a_renamed_file(alike: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """Its short id fits another chat, too, so only the record says whose entry it is."""
    path = alike.path / alike.chats[1]["file"]
    os.rename(path, path.with_name("first__how-do-i.url"))
    tagstudio_refresh(alike.path)

    def crash(step: str) -> None:
        if step == "remove entries":
            raise Crash

    with monkeypatch.context() as patch, pytest.raises(Crash):
        patch.setattr(chatlib, "checkpoint", crash)
        chatlib.run_write("remove", chatlib.edit_remove("how-do-i-remove-mods"), alike.real.base, library=alike.path)
    alike.sync_ok()
    assert len(read_library(alike.path)["entries"]) == 1
    assert_in_step(alike.path)


# --------------------------------------------------------------------------- found by reading the code again


def test_a_new_link_goes_into_the_file_where_it_is_now(owned: Library) -> None:
    """The file was moved to another folder, and a command other than `sync` leaves it there."""
    moved = owned.path / "chats" / "games" / owned.file(0).name
    moved.parent.mkdir()
    os.rename(owned.file(0), moved)
    tagstudio_refresh(owned.path)
    owned.edit_chat(0, url="https://claude.ai/chat/new-link")
    report = chatlib.run_write("tag", chatlib.edit_tag(chat_id(0), ["RiftLauncher"]), owned.real.base, library=owned.path)
    assert report.exit_code == chatlib.EXIT_OK and any("file name" in t and "Left as it is" in t for t in lines(report, "NOTE"))
    assert chatlib.read_url_file(moved) == "https://claude.ai/chat/new-link"
    assert not (owned.path / "chats" / moved.name).exists()
    report = owned.sync()
    assert [t.splitlines()[0] for t in lines(report, "ASK")] == ["[Vintage Story] KeyLock fork cleanup, file name"]
    owned.sync_ok(overwrite=code_of(report))
    assert own_things_of(owned, 0) == ["zero"]
    assert_in_step(owned.path, own_tags=OWN)


def test_a_new_name_that_an_old_entry_has(alike: Library) -> None:
    """An entry without a file, which could be either chat's: the new name gets a longer id."""
    stray = alike.path / "chats" / "New title__how-do-i.url"
    stray.write_bytes(chatlib.url_file_content("https://example.com/stray"))
    tagstudio_refresh(alike.path)
    stray.unlink()
    alike.put(chats=[{**alike.chats[0], "title": "New title"}, alike.chats[1]])
    alike.sync_ok()
    assert alike.chats[0]["file"] == "chats/New title__how-do-i-ins.url"
    assert alike.sync_ok().result.startswith("nothing to do")


# --------------------------------------------------------------------------- which chat is which: id, link, title and file together


def notes_by_title(lib: Library) -> dict[str, list[str]]:
    notes = {e["path"]: [v for n, v in e["fields"] if n == "My notes"] for e in read_library(lib.path)["entries"].values()}
    return {c["title"]: notes[c["file"]] for c in lib.chats}


def test_exchanged_links_are_a_correction_of_the_links(owned: Library) -> None:
    """Ids, titles and files stay, so the chats do, too."""
    a, b = owned.chats[0]["url"], owned.chats[1]["url"]
    owned.put(chats=[{**c, "url": {a: b, b: a}.get(c["url"], c["url"])} for c in owned.chats])
    report = owned.sync_ok()
    assert not any("its id was changed" in t for t in lines(report, "NOTE")), report.render()
    notes = notes_by_title(owned)
    assert notes[CHATS[0]["title"]] == ["zero"] and notes[CHATS[1]["title"]] == ["one"]
    assert_in_step(owned.path, own_tags=OWN)


@pytest.mark.parametrize("other", ["deleted", "another link"])
def test_a_link_that_another_chat_had_before(owned: Library, other: str) -> None:
    taken = owned.chats[1]["url"]
    second = [] if other == "deleted" else [{**owned.chats[1], "url": "https://claude.ai/chat/new-one"}]
    owned.put(chats=[{**owned.chats[0], "url": taken}, *second, owned.chats[2]])
    report = owned.sync()
    asked = "\n".join(lines(report, "ASK"))
    assert "KeyLock" not in asked and ("installation backup" in asked) == (other == "deleted"), report.render()
    if other == "deleted":
        owned.sync_ok(overwrite=code_of(report))
    assert notes_by_title(owned)[CHATS[0]["title"]] == ["zero"]
    assert_in_step(owned.path, own_tags=OWN)


def test_files_exchanged_in_explorer_can_be_kept_as_advised(owned: Library) -> None:
    a, b = owned.file(0), owned.file(1)
    os.rename(a, owned.path / "x")
    os.rename(b, a)
    os.rename(owned.path / "x", b)
    report = owned.sync()
    asked = lines(report, "ASK")
    assert len(asked) == 2 and all("in chat.json, give this chat that url" in t for t in asked)
    links = [chatlib.read_url_file(a), chatlib.read_url_file(b)]
    owned.put(chats=[{**owned.chats[0], "url": links[0]}, {**owned.chats[1], "url": links[1]}, owned.chats[2]])
    assert not lines(owned.sync_ok(), "ASK")
    assert_in_step(owned.path, own_tags=OWN)


def test_an_id_taken_by_another_chat(owned: Library) -> None:
    """Chat 0 gets the id of chat 1, which was deleted: the advice for chat 1 must be possible to follow."""
    owned.put(chats=[{**owned.chats[0], "id": chat_id(1)}, owned.chats[2]])
    report = owned.sync()
    (asked,) = lines(report, "ASK")
    assert asked.startswith("chat [RiftLauncher] installation backup") and "(before)" not in asked
    assert "has its id now" in asked and "KeyLock fork cleanup" in asked
    owned.sync_ok(overwrite=code_of(report))
    assert notes_by_title(owned)[CHATS[0]["title"]] == ["zero"]
    assert_in_step(owned.path, own_tags=OWN)


def test_a_file_name_with_half_an_emoji(lib: Library) -> None:
    """Windows allows it, and some programs cut names in the middle of one. No other text can hold it."""
    os.rename(lib.file(1), lib.path / "chats" / "cut \ud83d__14444444.url")
    report = lib.sync()
    assert "file name" in lines(report, "ASK")[0]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


SAVED_AGAIN = ("chats/in between__04444444.url", "chats/KeyLock.url")


@pytest.mark.parametrize(
    "path", [("chats/KeyLock.url", "chats/KeyLock speed.url"), ("Other/a.url", "Another/b.url"), ("Other/{}", "Another/{}"), SAVED_AGAIN]
)
def test_renamed_twice_and_tagstudio_looked_only_in_between(owned: Library, path: tuple[str, str]) -> None:
    """Its entry has a path without a file and without the chat's id: found by size and time, as TagStudio does it.
    If the file was also saved again, only the chat's id in the entry's path is left to go by."""
    old = owned.file(0)
    first, second = (owned.path / p.format(old.name) for p in path)
    for folder in (first.parent, second.parent):
        folder.mkdir(exist_ok=True)
    os.rename(old, first)
    tagstudio_refresh(owned.path)
    entry = next(i for i, e in read_library(owned.path)["entries"].items() if e["path"] == first.relative_to(owned.path).as_posix())
    os.rename(first, second)
    if path is SAVED_AGAIN:
        os.utime(second)
    report = owned.sync()
    assert "file name" in "\n".join(lines(report, "ASK")) and "deleted" not in "\n".join(lines(report, "ASK")), report.render()
    owned.sync_ok(overwrite=code_of(report))
    assert own_things_of(owned, 0) == ["zero"] and owned.entry_id(0) == entry
    assert_in_step(owned.path, own_tags=OWN)
