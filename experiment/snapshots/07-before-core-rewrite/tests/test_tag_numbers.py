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


def test_a_dropped_tag_renamed_there_is_the_users_own(lib: Library) -> None:
    lib.save_tag(CODE, name="My code")
    lib.put(tags=[t for t in lib.tags if t["name"] != CODE], chats=[{**c, "tags": [t for t in c["tags"] if t != CODE]} for c in lib.chats])
    lib.sync_ok()
    assert "My code" in names_on(lib, 0) & names_on(lib, 1)


def test_a_dropped_tag_deleted_and_made_again_there_is_the_users_own(lib: Library) -> None:
    with lib.window() as window:
        window.remove_tag(lib.tag(CODE)["ts_id"])
    own_tag(lib, CODE, 0, 1)
    lib.put(tags=[t for t in lib.tags if t["name"] != CODE], chats=[{**c, "tags": [t for t in c["tags"] if t != CODE]} for c in lib.chats])
    lib.sync_ok()
    assert CODE in names_on(lib, 0) & names_on(lib, 1)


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
