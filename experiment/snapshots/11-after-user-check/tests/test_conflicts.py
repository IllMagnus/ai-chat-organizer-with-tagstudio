"""Finish line A5: a write never overwrites an edit made in TagStudio without asking (W1), and what is
yours in TagStudio stays. Also libraries without last-sync.json, and rebuilt ones.
"""

import shlex
import shutil

import pytest

import chatlib
from helpers import (
    CODE,
    MODS,
    RIFT,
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
    read_library,
    snapshot,
    tagstudio_refresh,
    there_file_renamed,
    there_untagged,
    unchanged,
)

# --------------------------------------------------------------------------- edits in TagStudio are never overwritten silently (A5)


def there_rename_tag(lib: Library) -> None:
    lib.save_tag(RIFT, name="Rift Launcher 2")


def there_alias(lib: Library) -> None:
    lib.save_tag(RIFT, aliases=["Rift", "added there"])


def there_own_parent(lib: Library) -> None:
    from tagstudio.core.library.alchemy.models import Tag

    with lib.window() as window:
        own = window.add_tag(Tag("Holiday")).id
    lib.save_tag(CODE, add_parents=(own,))


def there_drop_parent(lib: Library) -> None:
    lib.save_tag("Mods", drop_parents=(lib.tag(VS)["ts_id"],))


def there_delete_tag(lib: Library) -> None:
    with lib.window() as window:
        window.remove_tag(lib.tag(RIFT)["ts_id"])


def there_tagged(lib: Library) -> None:
    with lib.window() as window:
        window.add_tags_to_entries(lib.entry_id(2), lib.tag(CODE)["ts_id"])


def there_field(lib: Library) -> None:
    with lib.window() as window:
        entry = lib.entry_id(0)
        window.update_text_field(entry, field_of(window, entry, "Language"), "Language", "C++", False)


def there_field_removed(lib: Library) -> None:
    with lib.window() as window:
        entry = lib.entry_id(0)
        window.remove_entry_field(field_of(window, entry, "Date"), [entry])


def there_chat_deleted(lib: Library) -> None:
    with lib.window() as window:
        window.remove_entries([lib.entry_id(1)])
    lib.file(1).unlink()


def there_other_link(lib: Library) -> None:
    lib.file(1).write_bytes(chatlib.url_file_content("https://example.com/other"))


THERE = {
    there_rename_tag: ["tag 'RiftLauncher', name", "TagStudio: Rift Launcher 2", "chatlib:   RiftLauncher", '"name": "Rift Launcher 2"'],
    there_alias: ["tag 'RiftLauncher', aliases", "TagStudio: Rift, added there", "chatlib:   Rift", '"aliases": ["Rift", "added there"]'],
    there_own_parent: ["tag 'Code', parents", "TagStudio: Holiday", "chatlib:   none", "add 'Holiday' to tags.json first"],
    there_drop_parent: ["tag 'Mods (VS)', parents", "TagStudio: none", "chatlib:   Vintage Story", '"parents": []'],
    there_delete_tag: ["tag 'RiftLauncher'", "TagStudio: deleted", "chatlib:   in tags.json", "remove it from tags.json"],
    there_tagged: ["[Translation] Caffè 🎮 notes, tag 'Code'", "TagStudio: tagged", "chatlib:   not tagged", f'chatlib.py" tag {chat_id(2)} Code --library'],
    there_untagged: ["KeyLock fork cleanup, tag 'Code'", "TagStudio: not tagged", "chatlib:   tagged", f'chatlib.py" untag {chat_id(0)} Code --library'],
    there_field: ["KeyLock fork cleanup, field 'Language'", "TagStudio: 'C++'", "chatlib:   'C#'", f'chatlib.py" field {chat_id(0)} Language=C++ --library'],
    there_field_removed: ["KeyLock fork cleanup, field 'Date'", "TagStudio: no such field", "chatlib:   '2026-12-08'", "--remove Date --library"],
    there_chat_deleted: ["chat [RiftLauncher] installation backup", "TagStudio: deleted", "chatlib:   in chat.json", f'chatlib.py" remove {chat_id(1)} --library'],
    there_file_renamed: ["installation backup, file name", "the file: my own name__14444444.url", "chatlib:  [RiftLauncher]", f'chatlib.py" rename {chat_id(1)} "my own name" --library'],
    there_other_link: ["installation backup, link in its file", "the file: https://example.com/other", "chatlib:  https://claude.ai", "give this chat that url"],
}  # fmt: skip


@pytest.mark.parametrize("edit", THERE, ids=lambda f: f.__name__)
def test_an_edit_in_tagstudio_is_asked_about_and_overwritten_only_with_its_code(lib: Library, edit) -> None:
    edit(lib)
    before = snapshot(lib.path)
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT, report.render()
    asked = "\n".join(lines(report, "ASK"))
    for expected in THERE[edit]:
        assert expected in asked, asked
    assert "nothing was changed" in report.result
    unchanged(before, lib.path)

    wrong = lib.sync(overwrite="zzzz")
    assert wrong.exit_code == chatlib.EXIT_CONFLICT and "other differences than there are now" in wrong.render()
    unchanged(before, lib.path)

    lib.sync_ok(overwrite=code_of(report))
    own = ("Holiday",) if edit is there_own_parent else ()
    assert_in_step(lib.path, own_tags=own)
    assert lib.sync_ok().result.startswith("nothing to do")


@pytest.mark.parametrize(
    ("edit", "keep"),
    [
        (there_rename_tag, lambda lib: (lib.edit_tag(RIFT, name="Rift Launcher 2"), lib.edit_chat(1, tags=["Rift Launcher 2", CODE]))),
        (there_alias, lambda lib: lib.edit_tag(RIFT, aliases=["added there", "Rift"])),
        (there_drop_parent, lambda lib: (lib.edit_tag("Mods", parents=[], disambiguation=None), lib.edit_chat(0, tags=[VS, CODE, "Mods"]))),
        (there_own_parent, lambda lib: (lib.put(tags=[*lib.tags, a_tag("Holiday")]), lib.edit_tag(CODE, parents=["Holiday"]))),
        (there_delete_tag, lambda lib: (lib.put(tags=[t for t in lib.tags if t["name"] != RIFT]), lib.edit_chat(1, tags=[CODE]))),
        (there_tagged, lambda lib: lib.edit_chat(2, tags=[CODE])),
        (there_untagged, lambda lib: lib.edit_chat(0, tags=[VS, MODS])),
        (there_field, lambda lib: lib.edit_chat(0, fields={"Language": "C++", "Date": "2026-12-08"})),
        (there_field_removed, lambda lib: lib.edit_chat(0, fields={"Language": "C#"})),
        (there_chat_deleted, lambda lib: lib.put(chats=[c for c in lib.chats if c["id"] != chat_id(1)])),
        (there_file_renamed, lambda lib: lib.edit_chat(1, title="my own name")),
        (there_other_link, lambda lib: lib.edit_chat(1, url="https://example.com/other")),
    ],
    ids=lambda f: getattr(f, "__name__", "keep"),
)
def test_keeping_tagstudios_side_by_editing_our_files(lib: Library, edit, keep) -> None:
    edit(lib)
    there = read_library(lib.path)
    assert lib.sync().exit_code == chatlib.EXIT_CONFLICT
    keep(lib)
    report = lib.sync_ok()
    now = assert_in_step(lib.path)
    assert now["tags"] == there["tags"] and now["files"] == there["files"]  # TagStudio's side stayed as it was
    paths = {i: (e["tags"], e["fields"]) for i, e in there["entries"].items()}
    assert {i: (e["tags"], e["fields"]) for i, e in now["entries"].items()} == paths
    assert not lines(report, "ASK")


def test_the_code_fits_only_the_differences_that_were_shown(lib: Library) -> None:
    there_untagged(lib)
    code = code_of(lib.sync())
    there_field(lib)  # another edit after the report
    report = lib.sync(overwrite=code)
    assert report.exit_code == chatlib.EXIT_CONFLICT and len(lines(report, "ASK")) == 2
    assert code_of(report) != code


def test_long_texts_that_differ_only_at_the_end_have_different_codes(lib: Library) -> None:
    def write_there(text: str) -> None:
        with lib.window() as window:
            entry = lib.entry_id(0)
            window.update_text_field(entry, field_of(window, entry, "Language"), "Language", text, False)

    write_there("x" * 300 + " first")
    code = code_of(lib.sync())
    write_there("x" * 300 + " second")
    assert lib.sync(overwrite=code).exit_code == chatlib.EXIT_CONFLICT
    assert code_of(lib.sync()) != code


def test_many_differences_are_all_written_down(lib: Library) -> None:
    lib.put(tags=[*lib.tags, *(a_tag(f"T{n}") for n in range(40))])
    lib.sync_ok()
    with lib.window() as window:
        for tag in lib.tags[-40:]:
            window.remove_tag(tag["ts_id"])
    report = lib.sync()
    path = lib.path / ".chatlib" / "differences.txt"
    assert f"... and 10 more. All 40 are in {path}" in lines(report, "ASK")[-1]
    text = path.read_text("utf-8")
    assert all(f"tag 'T{n}'\nTagStudio: deleted" in text for n in range(40))
    lib.sync_ok(overwrite=code_of(report))
    assert not path.exists()  # solved, so the list is gone


def test_an_emptied_chat_json_is_never_recommended(lib: Library) -> None:
    lib.put(chats=[])
    report = lib.sync()
    assert "THIS DELETES 3 CHATS FROM TAGSTUDIO AND chats/" in report.result and "recommended" not in report.result
    assert "`sync` would delete 3 chats that are no longer in chat.json" in report.result and "A. keep the chats:" in report.result
    assert "If chat.json was emptied or damaged by mistake: rename it, then run" in report.result
    asked = lines(report, "ASK")[0]
    assert "to keep the chat: py" in asked and "to keep the first" not in asked
    before = snapshot(lib.path)
    report = lib.sync(overwrite="all")
    assert report.exit_code == chatlib.EXIT_CONFLICT and any("never deletes chats" in t for t in lines(report, "NOTE"))
    unchanged(before, lib.path)
    assert f'chatlib.py" add https://claude.ai/chat/{chat_id(0)} "[Vintage Story] KeyLock fork cleanup" --library' in asked


def test_adding_a_chat_again_brings_everything_back(lib: Library) -> None:
    """Also long notes, which don't fit in a command."""
    long = "first line\n" + "x" * 500
    lib.edit_chat(2, tags=[CODE], fields={"Note": long, "Language": "C#"})
    lib.sync_ok()
    chat, before = lib.chats[2], read_library(lib.path)
    lib.put(chats=lib.chats[:2])
    assert lib.sync().exit_code == chatlib.EXIT_CONFLICT
    report = chatlib.run_write("add", chatlib.edit_add(chat["url"], chat["title"]), lib.real.base, library=lib.path)
    assert report.exit_code == chatlib.EXIT_OK and any("tags and fields" in t for t in lines(report, "NOTE")), report.render()
    assert lib.chats[2] == chat and read_library(lib.path) == before
    assert lib.sync_ok().result.startswith("nothing to do")


def test_deletions_are_listed_first(lib: Library) -> None:
    lib.put(tags=[*lib.tags, *(a_tag(f"T{n}") for n in range(40))])
    lib.sync_ok()
    with lib.window() as window:
        for tag in lib.tags[-40:]:
            window.remove_tag(tag["ts_id"])
    lib.put(chats=lib.chats[1:])
    report = lib.sync()
    assert lines(report, "ASK")[0].startswith("chat [Vintage Story] KeyLock fork cleanup\n")
    assert "emptied or damaged" not in report.result  # only one is gone


def test_chats_with_the_same_title_are_told_apart(real: Real) -> None:
    lib = Library(real)
    lib.put(TAGS, [a_chat(n, "New chat", [CODE], Note="x") for n in range(3)])
    lib.sync_ok()
    with lib.window() as window:
        window.remove_tags_from_entries(lib.entry_id(0), lib.tag(CODE)["ts_id"])
    code = code_of(lib.sync())
    with lib.window() as window:  # the same edit on another one
        window.remove_tags_from_entries(lib.entry_id(1), lib.tag(CODE)["ts_id"])
    report = lib.sync(overwrite=code)
    asked = lines(report, "ASK")
    assert report.exit_code == chatlib.EXIT_CONFLICT and len(asked) == 2
    assert chat_id(0) in asked[0].splitlines()[0] and chat_id(1) in asked[1].splitlines()[0]
    lib.sync_ok(overwrite=code_of(report))
    lib.put(chats=lib.chats[2:])
    report = lib.sync()
    assert len(lines(report, "ASK")) == 2 and "THIS DELETES 2 CHATS" in report.result


def test_a_code_works_only_until_the_next_write(lib: Library) -> None:
    there_untagged(lib)
    code = code_of(lib.sync())
    assert code_of(lib.sync()) == code
    lib.sync_ok(overwrite=code)
    there_untagged(lib)  # days later, the same edit, this time on purpose
    report = lib.sync(overwrite=code)
    assert report.exit_code == chatlib.EXIT_CONFLICT and code_of(report) != code
    report = lib.sync_ok(overwrite="all")  # in one step, without a code: the report still says what was overwritten
    (note,) = [t for t in lines(report, "NOTE") if t.startswith("overwriting 1 change")]
    assert "tag 'Code'\nTagStudio: not tagged\nchatlib:   tagged" in note
    assert_in_step(lib.path)


@pytest.mark.parametrize(
    ("there", "here", "shown"),
    [
        ("same start " * 20 + "one", "same start " * 20 + "two", ("one'", "two'")),
        ("a\nb", "a b", (r"'a\nb'", "'a b'")),
        ("text " * 60 + "\nadded line", "text " * 60, ("added line", "text")),
    ],
)
def test_the_difference_in_a_text_can_be_seen(lib: Library, there: str, here: str, shown: tuple[str, str]) -> None:
    lib.edit_chat(0, fields={"Language": here.strip(), "Date": "2026-12-08"})
    lib.sync_ok()
    with lib.window() as window:
        entry = lib.entry_id(0)
        window.update_text_field(entry, field_of(window, entry, "Language"), "Language", there, True)
    _what, first, second, *_ = lines(lib.sync(), "ASK")[0].splitlines()
    assert shown[0] in first and shown[1] in second and first.split(":", 1)[1].strip() != second.split(":", 1)[1].strip()


def test_a_field_removed_there_and_changed_here(lib: Library) -> None:
    there_field_removed(lib)
    lib.edit_chat(0, fields={"Language": "C#", "Date": "2027-01-01"})
    report = lib.sync()
    assert "TagStudio: no such field\nchatlib:   '2027-01-01'" in "\n".join(lines(report, "ASK"))
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_all_questions_come_at_once(lib: Library) -> None:
    """A deleted chat whose file has another link, and a deleted tag: one code for everything."""
    there_other_link(lib)
    there_delete_tag(lib)
    there_untagged(lib)
    lib.put(chats=[c for c in lib.chats if c["id"] != chat_id(1)])
    report = lib.sync()
    assert "link in its file" in "\n".join(lines(report, "ASK"))
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_keeping_a_new_name_says_where_else_it_must_be_changed(lib: Library) -> None:
    there_rename_tag(lib)
    asked = "\n".join(lines(lib.sync(), "ASK"))
    assert '"name": "Rift Launcher 2"' in asked and "chat.json" in asked and "'RiftLauncher'" in asked


def test_the_same_edit_on_both_sides_is_no_conflict(lib: Library) -> None:
    there_rename_tag(lib)
    lib.edit_tag(RIFT, name="Rift Launcher 2")
    lib.edit_chat(1, tags=["Rift Launcher 2", CODE])
    there_tagged(lib)
    lib.edit_chat(2, tags=[CODE])
    assert not lines(lib.sync_ok(), "DONE")
    assert_in_step(lib.path)


def test_only_tagstudios_part_is_asked_about_when_both_sides_changed(lib: Library) -> None:
    there_alias(lib)
    lib.edit_tag(RIFT, shorthand="RL")
    lib.edit_chat(2, tags=[RIFT])
    report = lib.sync()
    assert [t.splitlines()[0] for t in lines(report, "ASK")] == ["tag 'RiftLauncher', aliases"]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_a_field_changed_differently_on_both_sides(lib: Library) -> None:
    there_field(lib)
    lib.edit_chat(0, fields={"Language": "Rust", "Date": "2026-12-08"})
    report = lib.sync()
    assert "TagStudio: 'C++'\nchatlib:   'Rust'" in lines(report, "ASK")[0]
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_a_shorthand_saved_as_empty_or_text_with_other_line_ends_is_no_edit(lib: Library) -> None:
    lib.save_tag(RIFT)  # opened and saved without a change
    with lib.window() as window:
        entry = lib.entry_id(2)
        window.update_text_field(entry, field_of(window, entry, "Note"), "Note", "two\r\nlines", True)
    assert lib.sync_ok().result.startswith("nothing to do")


# --------------------------------------------------------------------------- what is yours in TagStudio stays


def test_own_tags_fields_and_looks_stay(lib: Library) -> None:
    from tagstudio.core.library.alchemy.fields import DatetimeField, TextField
    from tagstudio.core.library.alchemy.models import Tag

    with lib.window() as window:
        own = window.add_tag(Tag("My own", shorthand="MO")).id
        entry = lib.entry_id(0)
        window.add_tags_to_entries(entry, [1, own])  # 1 = Favorite
        window.add_field_to_entries(entry, TextField(name="Mine", value="x"))
        window.add_field_to_entries(entry, DatetimeField(name="Date", value="2026-01-01"))
        tag = window.get_tag(lib.tag(CODE)["ts_id"])
        tag.color_namespace, tag.color_slug, tag.is_hidden = "tagstudio-standard", "red", True
        window.update_tag(tag)
    lib.edit_chat(0, tags=[VS], fields={"Language": "Rust"}, title="[VS] renamed")
    lib.edit_tag(CODE, aliases=["Programming"])
    report = lib.sync_ok()
    assert any("you added yourself" in t for t in lines(report, "NOTE"))
    actual = assert_in_step(lib.path, own_tags=("Favorite", "My own"))
    entry = actual["entries"][lib.entry_id(0)]
    assert entry["tags"] == {1, own, lib.tag(VS)["ts_id"]}
    assert ("Mine", "x") in entry["fields"]
    code = actual["tags"][lib.tag(CODE)["ts_id"]]
    assert code["color"] == "red" and code["hidden"] and code["aliases"] == {"Programming"}


def test_a_tag_deleted_from_tags_json_stays_in_tagstudio(lib: Library) -> None:
    number = lib.tag(CODE)["ts_id"]
    lib.put([t for t in lib.tags if t["name"] != CODE], [{**c, "tags": [t for t in c["tags"] if t != CODE]} for c in lib.chats])
    report = lib.sync_ok()
    assert any("TagStudio keeps the tag itself: Code" in t for t in lines(report, "NOTE"))
    actual = assert_in_step(lib.path)
    assert actual["tags"][number]["name"] == CODE and not any(number in e["tags"] for e in actual["entries"].values())
    assert lib.sync_ok().result.startswith("nothing to do")
    with lib.window() as window:  # it's yours now: chatlib doesn't mind it any more
        window.add_tags_to_entries(lib.entry_id(0), number)
    assert lib.sync_ok().result.startswith("nothing to do")


# --------------------------------------------------------------------------- chats deleted from chat.json


def test_a_chat_deleted_from_chat_json_goes_only_after_asking(lib: Library) -> None:
    lib.put(chats=lib.chats[1:])
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT
    assert "chat [Vintage Story] KeyLock fork cleanup\nTagStudio: still there" in lines(report, "ASK")[0]
    assert_in_step_after = lib.sync_ok(overwrite=code_of(report))
    assert any("chat removed" in t for t in lines(assert_in_step_after, "DONE"))
    assert len(assert_in_step(lib.path)["files"]) == 2


def test_restoring_old_files_never_deletes_newer_chats_by_itself(lib: Library) -> None:
    old = (lib.path / "chat.json").read_bytes()
    lib.put(chats=[*lib.chats, a_chat(3, "[New] added later", [CODE])])
    lib.sync_ok()
    (lib.path / "chat.json").write_bytes(old)
    assert lib.sync().exit_code == chatlib.EXIT_CONFLICT
    assert len(read_library(lib.path)["files"]) == 4


# --------------------------------------------------------------------------- without last-sync.json, and rebuilt libraries


@pytest.mark.parametrize("damage", ["missing", "broken", "wrong"])
def test_without_last_sync_everything_still_works(lib: Library, damage: str) -> None:
    path = lib.path / ".chatlib" / "last-sync.json"
    if damage == "missing":
        path.unlink()
    else:
        path.write_text("{" if damage == "broken" else '{"format": 1, "tags": [{"id": 5}], "chats": []}', encoding="utf-8")
    assert not lines(lib.sync_ok(), "DONE")
    assert_in_step(lib.path)
    path.unlink()
    lib.edit_tag(RIFT, aliases=[])  # now chatlib can't know who changed these two, so it asks
    lib.edit_chat(2, title="[Translation] another title")
    report = lib.sync()
    alias, name = lines(report, "ASK")
    assert "TagStudio: Rift\nchatlib:   none" in alias and name.startswith("[Translation] another title, file name")
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def rebuild(lib: Library) -> None:
    """.TagStudio/ deleted and made anew, as you'd do with a broken library."""
    shutil.rmtree(lib.path / ".TagStudio")
    assert chatlib.run_init(lib.real.base, library=lib.path).exit_code == chatlib.EXIT_OK


@pytest.mark.parametrize("opened_first", [False, True])
def test_a_rebuilt_library_is_filled_again(lib: Library, opened_first: bool) -> None:
    rebuild(lib)
    if opened_first:
        tagstudio_refresh(lib.path)  # TagStudio adds the files itself, without tags
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CONFLICT
    assert any("looks new or rebuilt" in t for t in lines(report, "NOTE"))
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)


def test_in_a_rebuilt_library_your_own_tags_are_not_mistaken_for_ours(lib: Library) -> None:
    from tagstudio.core.library.alchemy.models import Tag

    rebuild(lib)
    with lib.window() as window:
        for name in ("Holiday", "Family", "Work", "Cats", CODE):  # they get the numbers 1000 to 1004
            window.add_tag(Tag(name))
    assert {t["ts_id"] for t in lib.tags} == {1000, 1001, 1002, 1003}
    report = lib.sync_ok(overwrite=code_of(lib.sync()))
    assert any("tag 'Code' found again by its name: number 1003 -> 1004" in t for t in lines(report, "NOTE"))
    actual = assert_in_step(lib.path)
    assert [actual["tags"][n]["name"] for n in range(1000, 1005)] == ["Holiday", "Family", "Work", "Cats", CODE]
    assert lib.tag(CODE)["ts_id"] == 1004  # found again by its name


def test_two_fitting_tags_need_you(lib: Library) -> None:
    from tagstudio.core.library.alchemy.models import Tag

    with lib.window() as window:
        window.add_tag(Tag("Twice"))
        window.add_tag(Tag("Twice"))
    lib.put(tags=[*lib.tags, a_tag("Twice")])
    report = lib.sync()
    assert report.exit_code == chatlib.EXIT_CHECK and "several tags shown as 'Twice'" in report.render()


def test_a_tag_you_made_in_tagstudio_is_taken_over(lib: Library) -> None:
    from tagstudio.core.library.alchemy.models import Tag

    with lib.window() as window:
        own = window.add_tag(Tag("Blender")).id
    lib.put(tags=[*lib.tags, a_tag("Blender")])
    assert not lines(lib.sync_ok(), "DONE")
    assert lib.tag("Blender")["ts_id"] == own
    assert_in_step(lib.path)


@pytest.mark.parametrize("there", ["C# and Lua ", " C++\n", "", "  "])
def test_keeping_a_field_as_advised_ends_the_question(lib: Library, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture, there: str) -> None:
    """Also when the text has spaces around it, or was cleared in TagStudio's window."""
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", lib.real.base)
    with lib.window() as window:
        entry = lib.entry_id(0)
        window.update_text_field(entry, field_of(window, entry, "Language"), "Language", there, False)
    (asked,) = lines(lib.sync(), "ASK")
    keep = asked.split("to keep the first: ")[1]
    words = shlex.split(keep) if "field" in keep.split(" ")[-1] or "chatlib.py" in keep else []
    if words:
        assert chatlib.main(words[3:]) == chatlib.EXIT_OK, capsys.readouterr()
    else:  # too long or with line breaks for a command: written into chat.json
        lib.edit_chat(0, fields={**lib.chats[0]["fields"], "Language": there.strip()})
    assert lib.sync_ok().result.startswith("nothing to do")
    assert ("Language" in lib.chats[0]["fields"]) == bool(there.strip())


def test_an_id_that_starts_with_a_dash(lib: Library, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    """Character.AI has such ids. Every printed command must work with them."""
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", lib.real.base)
    odd = "-aB3cD5eF7gH9iJ1kL3mN5oP7qR9sT1uV3wX5yZ7_0"
    url = f"https://character.ai/chat/{odd}"
    where = ["--library", str(lib.path)]
    assert chatlib.main(["add", url, "[Roleplay] made up", "--tag", CODE, *where]) == chatlib.EXIT_OK
    assert chatlib.main(["tag", odd, RIFT, *where]) == chatlib.EXIT_OK  # typed by hand
    path = lib.chats[3]["file"]
    entry = next(i for i, e in read_library(lib.path)["entries"].items() if e["path"] == path)
    with lib.window() as window:
        window.remove_tags_from_entries(entry, lib.tag(CODE)["ts_id"])
    (asked,) = lines(lib.sync(), "ASK")
    assert chatlib.main(shlex.split(asked.split("to keep the first: ")[1])[3:]) == chatlib.EXIT_OK, capsys.readouterr()
    assert lib.sync_ok().result.startswith("nothing to do")
    lib.put(chats=lib.chats[:3])
    (asked,) = lines(lib.sync(), "ASK")
    assert chatlib.main(shlex.split(asked.split("to keep the chat: ")[1])[3:]) == chatlib.EXIT_OK, capsys.readouterr()
    assert lib.chats[3]["id"] == odd and lib.sync_ok().result.startswith("nothing to do")
