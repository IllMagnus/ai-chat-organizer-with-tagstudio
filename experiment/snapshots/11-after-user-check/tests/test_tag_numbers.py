"""Which tag in TagStudio is which tag in tags.json, when names, numbers (ts_id) or the whole database
changed. A tag of the user's own must never be taken for one of chatlib's."""

import shutil

import pytest

import chatlib
from helpers import (
    CHATS, CODE, MODS, RIFT, TAGS, VS, Library, Real, a_chat, a_tag, assert_in_step, code_of, lines, read_library, tagstudio_refresh,
)  # fmt: skip


def own_tag(lib: Library, name: str, *chats: int) -> int:
    """A tag the user makes in TagStudio's window, and puts on some chats."""
    from tagstudio.core.library.alchemy.models import Tag

    with lib.window() as window:
        number = window.add_tag(Tag(name)).id
        for n in chats:
            window.add_tags_to_entries(lib.entry_id(n), number)
    return number


def names_on(lib: Library, n: int) -> set[str]:
    actual = read_library(lib.path)
    entry = actual["entries"][lib.entry_id(n)]
    return {actual["tags"][t]["name"] for t in entry["tags"]}


def all_names(lib: Library) -> list[str]:
    return sorted(t["name"] for i, t in read_library(lib.path)["tags"].items() if i >= 1000)


def rebuild(lib: Library, *, opened: bool = True) -> None:
    """The user deletes .TagStudio/ and starts a new library in the same folder."""
    shutil.rmtree(lib.path / ".TagStudio")
    assert chatlib.run_init(lib.real.base, library=lib.path).exit_code == 0
    if opened:
        tagstudio_refresh(lib.path)


def finish(lib: Library) -> int:
    """Sync, saying yes to every question; returns how often it asked."""
    for asked in range(4):
        report = lib.sync(overwrite=code_of(report)) if asked else lib.sync()
        if report.exit_code != chatlib.EXIT_CONFLICT:
            assert report.exit_code == chatlib.EXIT_OK, report.render()
            return asked
    raise AssertionError(report.render())


def test_an_own_tag_with_an_old_number_in_a_rebuilt_library(lib: Library) -> None:
    rebuild(lib)
    assert own_tag(lib, "To read again", 0, 1) == 1000 == lib.tag(VS)["ts_id"]
    assert finish(lib) == 1
    assert "To read again" in names_on(lib, 0) & names_on(lib, 1) and all_names(lib).count("To read again") == 1
    assert_in_step(lib.path, own_tags=("To read again",))


def test_an_own_tag_with_an_old_number_after_an_older_database_was_put_back(lib: Library) -> None:
    db = chatlib.library_db_path(lib.path)
    old = db.read_bytes()
    lib.put(tags=[*lib.tags, a_tag("Blender")])
    lib.edit_chat(0, tags=[VS, CODE, MODS, "Blender"])
    lib.sync_ok()
    db.write_bytes(old)
    assert own_tag(lib, "Holiday", 1) == lib.tag("Blender")["ts_id"]
    report = lib.sync()
    asked = "\n".join(lines(report, "ASK"))
    assert "tag 'Blender'" in asked and "is now the tag 'Holiday'" in asked, report.render()
    assert finish(lib) == 1
    assert "Holiday" in names_on(lib, 1) and "Blender" in names_on(lib, 0) and "Blender" not in names_on(lib, 1)
    assert_in_step(lib.path, own_tags=("Holiday",))


@pytest.mark.parametrize("opened", [False, True])
def test_a_rebuilt_library_whose_old_numbers_had_gaps(real: Real, opened: bool) -> None:
    """The new numbers of some tags are the old ones of others."""
    lib = Library(real)
    lib.put(TAGS, CHATS)
    lib.sync_ok()
    own_tag(lib, "gap one")
    own_tag(lib, "gap two")
    lib.put(tags=[*lib.tags, a_tag("Lua"), a_tag("Blender"), a_tag("Godot")])
    lib.edit_chat(0, tags=[VS, CODE, MODS, "Lua"])
    lib.edit_chat(1, tags=[RIFT, "Blender", "Godot"])
    lib.sync_ok()
    rebuild(lib, opened=opened)
    assert finish(lib) == 1
    assert all_names(lib) == sorted(["Vintage Story", "Mods", "RiftLauncher", "Code", "Lua", "Blender", "Godot"])
    assert_in_step(lib.path)


def test_tags_made_again_by_hand_in_another_order(lib: Library) -> None:
    rebuild(lib)
    own_tag(lib, CODE, 0, 1)
    own_tag(lib, RIFT, 1)
    finish(lib)
    assert all_names(lib) == ["Code", "Mods", "RiftLauncher", "Vintage Story"]
    assert_in_step(lib.path)


def test_exchanged_numbers_in_tags_json(lib: Library) -> None:
    code, rift = lib.tag(CODE)["ts_id"], lib.tag(RIFT)["ts_id"]
    before = read_library(lib.path)["tags"]
    lib.put(tags=[{**t, "ts_id": {code: rift, rift: code}.get(t["ts_id"], t["ts_id"])} for t in lib.tags])
    report = lib.sync_ok()
    assert any("numbers" in t and "'Code'" in t and "'RiftLauncher'" in t for t in lines(report, "NOTE")), report.render()
    assert read_library(lib.path)["tags"] == before
    assert (lib.tag(CODE)["ts_id"], lib.tag(RIFT)["ts_id"]) == (code, rift)
    assert_in_step(lib.path)


def test_exchanged_numbers_and_one_of_the_two_deleted_there(lib: Library) -> None:
    """The first new tag gets a new number: the exchange must stay put right in the looks after that."""
    code, rift = lib.tag(CODE)["ts_id"], lib.tag(RIFT)["ts_id"]
    lib.put(tags=[{**t, "ts_id": {code: rift, rift: code}.get(t["ts_id"], t["ts_id"])} for t in lib.tags])
    with lib.window() as window:
        window.remove_tag(code)
    report = lib.sync()
    assert [t.splitlines()[0] for t in lines(report, "ASK")] == ["tag 'Code'"]
    report = lib.sync_ok(overwrite=code_of(report))
    assert not any("taken off" in t for t in lines(report, "DONE")), report.render()
    assert lib.tag(RIFT)["ts_id"] == rift
    assert_in_step(lib.path)


def test_names_moved_on_from_tag_to_tag_are_real_renames(lib: Library) -> None:
    """Code becomes Programming, and RiftLauncher becomes Code: no mix-up of numbers."""
    rift = lib.tag(RIFT)["ts_id"]
    names = {CODE: "Programming", RIFT: CODE}
    lib.put(
        tags=[{**t, "name": names.get(t["name"], t["name"])} for t in lib.tags],
        chats=[{**c, "tags": [names.get(t, t) for t in c["tags"]]} for c in lib.chats],
    )
    lib.sync_ok()
    assert lib.tag(CODE)["ts_id"] == rift
    assert_in_step(lib.path)


def test_a_number_chatlib_never_gave(lib: Library) -> None:
    """A line of tags.json copied by hand, with "the next number", which is one of the user's own tags."""
    number = own_tag(lib, "Holiday", 1)
    lib.put(tags=[*lib.tags, {**lib.tag(CODE), "name": "Blender", "ts_id": number}])
    lib.sync_ok()
    assert "Holiday" in names_on(lib, 1) and lib.tag("Blender")["ts_id"] != number
    assert_in_step(lib.path, own_tags=("Holiday",))


def few_tags(real: Real) -> Library:
    lib = Library(real)
    lib.put([a_tag("Code"), a_tag("Ideas")], [a_chat(0, "[A] chat", ["Code"])])
    lib.sync_ok()
    lib.save_tag("Ideas", name="Good ideas")
    return lib


def test_renamed_in_tagstudio_with_few_tags(real: Real) -> None:
    lib = few_tags(real)
    number = lib.tag("Ideas")["ts_id"]
    report = lib.sync()
    asked = "\n".join(lines(report, "ASK"))
    assert f"its number {number} is now the tag 'Good ideas'" in asked and '"name": "Good ideas"' in asked
    assert "recommended" not in report.result
    lib.edit_tag("Ideas", name="Good ideas")  # as the question says
    lib.sync_ok()
    assert all_names(lib) == ["Code", "Good ideas"]
    assert_in_step(lib.path)


def test_renamed_in_tagstudio_with_few_tags_and_overwritten(real: Real) -> None:
    lib = few_tags(real)
    assert finish(lib) == 1
    assert all_names(lib) == ["Code", "Good ideas", "Ideas"]  # the renamed one is left alone
    assert_in_step(lib.path)


def test_a_renamed_tag_is_never_recommended_to_be_overwritten(lib: Library) -> None:
    lib.save_tag(RIFT, name="Rift Launcher 2")
    report = lib.sync()
    assert "recommended" not in report.result and '"ts_id": null' in "\n".join(lines(report, "ASK"))
    # it was another tag of the user's own: say so in tags.json
    lib.edit_tag(RIFT, ts_id=None)
    assert finish(lib) == 1
    assert "Rift Launcher 2" in names_on(lib, 1) and RIFT in names_on(lib, 1)
    assert_in_step(lib.path, own_tags=("Rift Launcher 2",))


@pytest.mark.parametrize("name", ["My code", CODE])  # renamed there, or deleted and made again with the same name
def test_a_dropped_tag_that_changed_there_is_the_users_own(lib: Library, name: str) -> None:
    if name != CODE:
        lib.save_tag(CODE, name=name)
    else:
        with lib.window() as window:
            window.remove_tag(lib.tag(CODE)["ts_id"])
        own_tag(lib, CODE, 0, 1)
    lib.put(tags=[t for t in lib.tags if t["name"] != CODE], chats=[{**c, "tags": [t for t in c["tags"] if t != CODE]} for c in lib.chats])
    lib.sync_ok()
    assert name in names_on(lib, 0) & names_on(lib, 1)


# --------------------------------------------------------------------------- TagStudio's built-in tags, and aliases


def test_a_built_in_parent_is_the_users_own_business(lib: Library) -> None:
    lib.save_tag(CODE, add_parents=(2,))  # Meta Tags
    assert lib.sync_ok().result.startswith("nothing to do")
    lib.edit_tag(CODE, parents=[VS])
    lib.sync_ok()
    there = read_library(lib.path)["tags"][lib.tag(CODE)["ts_id"]]
    assert there["parents"] == {2, lib.tag(VS)["ts_id"]}
    assert lib.sync_ok().result.startswith("nothing to do")


def test_an_alias_in_capitals_can_be_kept(lib: Library) -> None:
    lib.save_tag(RIFT, aliases=["Rift", "RIFT"])
    assert lib.sync().exit_code == chatlib.EXIT_CONFLICT
    lib.edit_tag(RIFT, aliases=["Rift", "RIFT"])
    assert lib.sync_ok()
    assert_in_step(lib.path)


def test_a_single_command_in_a_rebuilt_library(lib: Library) -> None:
    """It makes only the tag it needs, which gets a number that another tag had before."""
    rebuild(lib)
    edit = chatlib.edit_tag(CHATS[2]["id"], [CODE])
    report = chatlib.run_write("tag", edit, lib.real.base, library=lib.path)
    assert report.exit_code == chatlib.EXIT_CONFLICT and [t.splitlines()[0] for t in lines(report, "ASK")] == ["tag 'Code'"]
    code = report.result.split("--overwrite ")[1][:4]
    assert chatlib.run_write("tag", edit, lib.real.base, library=lib.path, overwrite=code).exit_code == chatlib.EXIT_OK
    numbers = [t["ts_id"] for t in lib.tags if t["ts_id"]]
    assert len(numbers) == len(set(numbers)) and lib.tag(CODE)["ts_id"] == 1000
    chatlib.load_catalog(lib.path)
    finish(lib)
    assert all_names(lib) == ["Code", "Mods", "RiftLauncher", "Vintage Story"]
    assert_in_step(lib.path)


def test_a_name_in_brackets_that_no_alias_finds_is_mentioned(lib: Library) -> None:
    assert not any("search doesn't find" in t for t in lines(lib.sync_ok(), "NOTE"))
    lib.edit_tag(VS, shorthand="VStory")  # the tag is shown as "Mods (VStory)" now, but its alias is still "Mods (VS)"
    lib.edit_chat(0, tags=[VS, CODE, "Mods (VStory)"])
    assert any("doesn't find 'Mods (VStory)' by that name" in t for t in lines(lib.sync_ok(), "NOTE"))
    with lib.window() as window:
        assert window.get_tag_ids_by_name("Mods (VStory)") == set()
    lib.edit_tag("Mods", aliases=["Mods (VStory)"])
    assert not any("search doesn't find" in t for t in lines(lib.sync_ok(), "NOTE"))
    with lib.window() as window:
        assert window.get_tag_ids_by_name("Mods (VStory)") == {lib.tag("Mods")["ts_id"]}


def untag(lib: Library, n: int, tag: str) -> chatlib.Report:
    return chatlib.run_write("untag", chatlib.edit_untag(CHATS[n]["id"], [tag]), lib.real.base, library=lib.path)


def test_a_renamed_tag_is_recognised_when_another_one_was_deleted(lib: Library) -> None:
    """Deleting a tag also changes how its children are shown. That's no sign of a rebuilt library."""
    with lib.window() as window:
        window.remove_tag(lib.tag(VS)["ts_id"])
    lib.save_tag(CODE, name="Programming")
    untag(lib, 1, CODE)
    assert "Programming" not in names_on(lib, 1) and "Programming" in names_on(lib, 0)
    asked = [t.splitlines()[0] for t in lines(lib.sync(), "ASK")]
    assert "tag 'Vintage Story'" in asked and "tag 'Code', name" in asked


def test_taking_off_a_tag_that_cant_be_found_says_so(real: Real) -> None:
    lib = Library(real)
    lib.put([a_tag("Code"), a_tag("Ideas")], [a_chat(0, "[A] chat", ["Code"])])
    lib.sync_ok()
    lib.save_tag("Code", name="Programming")  # with so few tags, chatlib can't be sure it's the same one
    report = untag(lib, 0, "Code")
    assert any("'Code'" in t and "deleted or renamed in TagStudio" in t for t in lines(report, "NOTE")), report.render()


def test_a_few_tags_made_again_by_hand_dont_prove_the_other_numbers(real: Real) -> None:
    """A rebuilt library with a long list: two tags got their old numbers by chance, the third is another one."""
    lib = Library(real)
    lib.put([a_tag(f"T{n}") for n in range(12)], [a_chat(0, "[A] chat", ["T2"])])
    lib.sync_ok()
    rebuild(lib, opened=False)
    assert [own_tag(lib, name) for name in ("T0", "T1", "Cats")] == [1000, 1001, 1002]
    report = lib.sync()
    assert "deleted, or renamed: its number 1002 is now the tag 'Cats'" in "\n".join(lines(report, "ASK"))
    assert finish(lib) == 1
    assert "Cats" in all_names(lib) and lib.tag("T2")["ts_id"] != 1002
    assert_in_step(lib.path)


def test_a_deleted_parent_is_one_question_and_can_be_kept(lib: Library) -> None:
    """Its children lose it, too: that's no edit of its own. (The advice for them used to end in a circle.)"""
    lib.put(tags=[*lib.tags, a_tag("Minecraft", shorthand="MC"), a_tag("Mods", parents=["Minecraft"], disambiguation="Minecraft", aliases=["Mods (MC)"])])
    lib.sync_ok()
    with lib.window() as window:
        window.remove_tag(lib.tag(VS)["ts_id"])
    report = lib.sync()
    (asked,) = lines(report, "ASK")
    assert asked.startswith("tag 'Vintage Story'\nTagStudio: deleted")
    assert "'Mods (VS)', 'RiftLauncher'" in asked and "disambiguation" in asked  # what else has to change
    # keep it: as the question says
    lib.put(
        tags=[{**t, "parents": [CODE], "disambiguation": CODE} if t["aliases"] == ["Mods (VS)", "Modding"] else {**t, "parents": [p for p in t["parents"] if p != VS]}
              for t in lib.tags if t["name"] != VS],
        chats=[{**c, "tags": ["Mods (Code)" if t == MODS else t for t in c["tags"] if t != VS]} for c in lib.chats],
    )  # fmt: skip
    assert not lines(lib.sync_ok(), "ASK")
    assert_in_step(lib.path)


def test_a_deleted_parent_made_again(lib: Library) -> None:
    with lib.window() as window:
        window.remove_tag(lib.tag(VS)["ts_id"])
    lib.put(tags=[*lib.tags, a_tag("New below it", parents=[VS])])
    report = lib.sync()
    assert len(lines(report, "ASK")) == 1
    lib.sync_ok(overwrite=code_of(report))
    assert_in_step(lib.path)  # with its children under it again


def test_taking_off_the_brackets_there_can_be_kept_as_advised(lib: Library) -> None:
    lib.save_tag("Mods", disambiguation_id=None)
    (asked,) = lines(lib.sync(), "ASK")
    assert '"disambiguation": null' in asked and "'Mods (VS)' -> 'Mods'" in asked
    lib.edit_tag("Mods", disambiguation=None)
    lib.edit_chat(0, tags=["Mods" if t == MODS else t for t in lib.chats[0]["tags"]])
    assert not lines(lib.sync_ok(), "ASK")
    assert_in_step(lib.path)


def test_brackets_that_tell_two_tags_apart_cant_be_taken_off(lib: Library) -> None:
    lib.put(tags=[*lib.tags, a_tag("Minecraft", shorthand="MC"), a_tag("Mods", parents=["Minecraft"], disambiguation="Minecraft")])
    lib.sync_ok()
    lib.save_tag("Mods", disambiguation_id=None)
    (asked,) = lines(lib.sync(), "ASK")
    assert "to keep the first: not possible while there's another tag of that name ('Mods (MC)')" in asked


# --------------------------------------------------------------------------- commands while tags differ in TagStudio


def test_newtag_with_the_name_a_tag_got_in_tagstudio(lib: Library) -> None:
    """The user renamed Code there, and then follows chatlib's own advice for a name it doesn't know."""
    number = lib.tag(CODE)["ts_id"]
    lib.save_tag(CODE, name="Programming")
    report = chatlib.run_write("newtag", chatlib.edit_newtag("Programming"), lib.real.base, library=lib.path)
    assert report.exit_code == chatlib.EXIT_CONFLICT, report.render()
    (asked,) = lines(report, "ASK")
    assert "the tag 'Code', renamed there" in asked and '"name": "Programming"' in asked and "recommended" not in report.result
    assert [t["name"] for t in lib.tags] == ["Vintage Story", "Mods", "RiftLauncher", "Code"] and lib.tag(CODE)["ts_id"] == number
    asked = [t.splitlines()[0] for t in lines(lib.sync(), "ASK")]
    assert asked == ["tag 'Code', name"]


def test_a_command_in_between_doesnt_hide_a_deleted_tag(lib: Library) -> None:
    """RiftLauncher deleted there, and Code renamed to RiftLauncher: a tag has another one's number now."""
    code = lib.tag(CODE)["ts_id"]
    with lib.window() as window:
        window.remove_tag(lib.tag(RIFT)["ts_id"])
        tag = window.get_tag(code)
        tag.name = RIFT
        window.update_tag(tag)
    before = [t.splitlines()[0] for t in lines(lib.sync(), "ASK")]
    for n in range(3):
        edit = chatlib.edit_field(CHATS[2]["id"], [f"Date={n}"])
        assert chatlib.run_write("field", edit, lib.real.base, library=lib.path).exit_code == chatlib.EXIT_OK
        chatlib.load_catalog(lib.path)
        assert [t.splitlines()[0] for t in lines(lib.sync(), "ASK")] == before
    (lib.path / "tags.json").unlink()  # made again from the record, where the deleted tag has no real number now
    assert chatlib.run_init(lib.real.base, library=lib.path).exit_code == chatlib.EXIT_OK
    assert [t.splitlines()[0] for t in lines(lib.sync(), "ASK")] == before
    finish(lib)
    assert_in_step(lib.path)


def test_a_copied_line_never_renames_the_original(lib: Library) -> None:
    """Code copied as Programming, with its number; then the number is taken out of the wrong line."""
    code, before = lib.tag(CODE), read_library(lib.path)["tags"]
    lib.put(tags=[*lib.tags[:3], {**code, "name": "Programming"}, code])
    with pytest.raises(chatlib.CheckStop, match="ts_id 1003 is also the id of 'Programming': take it out of the new one"):
        chatlib.load_catalog(lib.path)
    lib.put(tags=[*lib.tags[:4], {**code, "ts_id": None}])
    report = lib.sync_ok()
    assert any("put right by name: 'Code'" in t for t in lines(report, "NOTE")), report.render()
    now = read_library(lib.path)["tags"]
    assert now[code["ts_id"]] == before[code["ts_id"]] and all_names(lib).count(CODE) == 1 and "Programming" in all_names(lib)
    assert_in_step(lib.path)


def test_under_an_own_tag_with_brackets(lib: Library) -> None:
    """The user's own "Lore (Own World)" isn't chatlib's "Lore"."""
    from tagstudio.core.library.alchemy.models import Tag

    lib.put(tags=[*lib.tags, a_tag("Lore")])
    lib.edit_tag(CODE, parents=["Lore"])
    lib.sync_ok()
    with lib.window() as window:
        world = window.add_tag(Tag("Own World")).id
        lore = window.add_tag(Tag("Lore", disambiguation_id=world), parent_ids={world}).id
    lib.save_tag(CODE, add_parents=(lore,), drop_parents=(lib.tag("Lore")["ts_id"],), disambiguation_id=lore)
    parents, brackets = sorted(lines(lib.sync(), "ASK"), key=lambda question: '"disambiguation": ' in question)
    assert "TagStudio: Lore (Own World)\nchatlib:   Lore\n" in parents and '"parents": ["Lore (Own World)"]' in parents
    assert "TagStudio: Lore (Own World)\nchatlib:   none\n" in brackets and '"disambiguation": "Lore (Own World)"' in brackets
    assert all("add 'Own World' and 'Lore (Own World)' to tags.json first" in question for question in (parents, brackets))
    assert f"'{CODE}' -> '{CODE} (Lore)'" in brackets
    lib.save_tag(CODE, add_parents=(lib.tag("Lore")["ts_id"],))
    lib.put(tags=[{**t, "parents": []} for t in lib.tags if t["name"] in (CODE, VS)], chats=[{**c, "tags": []} for c in lib.chats])
    parents = next(question for question in lines(lib.sync(), "ASK") if '"parents": ' in question)
    assert "add 'Lore' and 'Own World' and 'Lore (Own World)' to tags.json first" in parents  # deleted there meanwhile


def test_a_new_own_tag_with_the_old_name_of_a_renamed_one(lib: Library) -> None:
    """Code renamed on both sides, and a new tag of the user's own called Code: the number still tells them apart."""
    number = lib.tag(CODE)["ts_id"]
    lib.save_tag(CODE, name="Other")
    own = own_tag(lib, CODE)
    lib.put(tags=[{**t, "name": "Prog"} if t["name"] == CODE else t for t in lib.tags],
            chats=[{**c, "tags": ["Prog" if t == CODE else t for t in c["tags"]]} for c in lib.chats])  # fmt: skip
    (asked,) = lines(lib.sync(), "ASK")
    assert asked.startswith("tag 'Prog', name\nTagStudio: Other\nchatlib:   Prog")
    assert finish(lib) == 1
    now = read_library(lib.path)["tags"]
    assert now[number]["name"] == "Prog" and now[own]["name"] == CODE
    assert_in_step(lib.path)
