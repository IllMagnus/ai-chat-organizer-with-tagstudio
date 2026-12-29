"""Tests for the layer that talks to TagStudio (M3), with TagStudio's real code on scratch libraries.

Needs the TagStudio source copy and the venv of the active release (README "Running the tests").
"""

import dataclasses
import os
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import chatlib
from chatlib import NewEntry
from helpers import RELEASE, REPO, SOURCE_ROOT, Real, make_real, tagstudio_refresh

SOURCE = SOURCE_ROOT / RELEASE


@pytest.fixture
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Don't wait the full 5 seconds for another program."""
    monkeypatch.setattr(chatlib, "WAIT_SECONDS", 0.6)
    monkeypatch.setattr(chatlib, "WAIT_PAUSE", 0.05)


# --------------------------------------------------------------------------- loading TagStudio's code


def test_the_loaded_code_must_be_the_tested_copy(real: Real, scratch: Path) -> None:
    assert real.code.qt == "real"
    for source, version, db in ((scratch, "9.7.0rc1", 502), (SOURCE, "9.7.0rc2", 502), (SOURCE, "9.7.0rc1", 503)):
        with pytest.raises(chatlib.CheckStop, match="wrong TagStudio code"):
            chatlib.load_tagstudio(source, version, db)


STAND_IN_RUN = """\
import sys
sys.modules["PySide6"] = None  # as if Qt weren't installed (D1)
sys.path.insert(0, sys.argv[1])
from pathlib import Path
import chatlib
code = chatlib.load_tagstudio(Path(sys.argv[2]), "9.7.0rc1", 502)
library = Path(sys.argv[3])
(library / ".chatlib").mkdir(parents=True)
chatlib.make_tagstudio_library(code, library)
with chatlib.OpenLibrary(code, library) as lib:
    tag = lib.add_tag("Code")
    print(code.qt, lib.tags()[tag].name, any(m.startswith("PySide6.") for m in sys.modules))
"""


def test_works_without_qt(scratch: Path) -> None:
    script = scratch / "stand_in.py"
    script.write_text(STAND_IN_RUN, encoding="utf-8")
    args = [sys.executable, str(script), str(REPO), str(SOURCE), str(scratch / "lib")]
    result = subprocess.run(args, capture_output=True, text=True, timeout=60)
    assert result.stdout.strip() == "stand-in Code False", result.stderr


@pytest.mark.parametrize("label", ["&File", "a && b", "&&&x", "no marker", "", "&", "a&", "&&"])
def test_the_stand_in_helper_gives_the_same_as_tagstudios(real: Real, label: str) -> None:
    real.code  # noqa: B018  (loads TagStudio)
    from tagstudio.qt.helpers.mnemonics import remove_mnemonic_marker

    assert chatlib._remove_mnemonic_marker(label) == remove_mnemonic_marker(label)


# --------------------------------------------------------------------------- making a library


def test_init_makes_a_library_tagstudio_can_open(real: Real) -> None:
    assert chatlib.read_library_db_version(real.library) == 502
    assert chatlib.ts_ignore_has_chatlib(real.library)
    engine = tagstudio_refresh(real.library)
    assert engine.new_file_count == 0 and engine.unlinked_entries_count == 0
    with real.open() as lib:
        assert lib.entry_paths() == {}  # neither chat.json, tags.json nor .chatlib/ is indexed
        assert {t.name for t in lib.tags().values()} == {"Archived", "Favorite", "Meta Tags"}


def test_a_crash_while_making_a_library_leaves_none(scratch: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    setup = make_real(scratch)

    def crash(*_args: object) -> None:
        raise RuntimeError("crash")

    real_replace = os.replace
    monkeypatch.setattr(chatlib.os, "replace", crash)
    with pytest.raises(RuntimeError):
        chatlib.run_init(setup.base, library=setup.library)
    assert not (setup.library / ".TagStudio").exists()
    monkeypatch.setattr(chatlib.os, "replace", real_replace)
    assert chatlib.run_init(setup.base, library=setup.library).exit_code == chatlib.EXIT_OK  # init again repairs it
    assert [p.name for p in (setup.library / ".chatlib").iterdir()] == ["lock"]


# --------------------------------------------------------------------------- tags


def test_add_and_read_tags(real: Real) -> None:
    with real.open() as lib:
        vs = lib.add_tag("Vintage Story", shorthand="VS", category=True)
        mods = lib.add_tag("Mods", parents=[vs], disambiguation=vs, aliases=["Mods (VS)", "Modding"])
        assert vs >= 1000 and mods > vs
    with real.open() as lib:
        tags = lib.tags()
        assert tags[vs] == chatlib.TsTag(vs, "Vintage Story", "VS", frozenset(), frozenset(), None, True)
        assert tags[mods] == chatlib.TsTag(
            mods, "Mods", None, frozenset({"Mods (VS)", "Modding"}), frozenset({vs}), vs, False
        )
        assert lib.lib.tag_display_name(lib.lib.get_tag(mods)) == "Mods (VS)"


def test_a_refused_tag_leaves_nothing(real: Real) -> None:
    with real.open() as lib:
        before = lib.tags()
        with pytest.raises(chatlib.TagStudioError, match="refused the tag 'x'"):
            lib.add_tag("x", parents=[99999])
        assert lib.tags() == before


def test_changing_a_tag_keeps_what_chatlib_does_not_manage(real: Real) -> None:
    with real.open() as lib:
        vs, mc = lib.add_tag("Vintage Story", shorthand="VS", category=True), lib.add_tag("Minecraft")
        mods = lib.add_tag("Mods", parents=[vs], disambiguation=vs, aliases=["keep", "drop"])
        tag = lib.lib.get_tag(mods)
        tag.color_namespace, tag.color_slug, tag.is_hidden, tag.icon = "tagstudio-standard", "red", True, "star"
        lib.lib.update_tag(tag, exclusion_ids={vs})
        keep_id = next(a.id for a in lib.lib.get_tag(mods).aliases if a.name == "keep")
        lib.change_tag(mods, {
            "name": "Modding", "shorthand": "MD", "category": True, "parents": [vs, mc], "disambiguation": mc,
            "aliases": ["keep", "new"],
        })  # fmt: skip
        changed = lib.lib.get_tag(mods)
        assert (changed.color_slug, changed.is_hidden, changed.icon) == ("red", True, "star")
        assert changed.exclusion_ids == [vs]
        assert next(a.id for a in changed.aliases if a.name == "keep") == keep_id  # not deleted and made again
    with real.open() as lib:
        assert lib.tags()[mods] == chatlib.TsTag(
            mods, "Modding", "MD", frozenset({"keep", "new"}), frozenset({vs, mc}), mc, True
        )


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"name": "Only the name"}, {"name": "Only the name"}),
        ({"shorthand": None}, {"shorthand": None}),
        ({"aliases": []}, {"aliases": frozenset()}),
        ({"aliases": ["a", "b"]}, {}),
        ({"parents": [], "disambiguation": None}, {"parents": frozenset(), "disambiguation": None}),
    ],
)
def test_changing_one_property_leaves_the_others(real: Real, changes: dict, expected: dict) -> None:
    with real.open() as lib:
        parent = lib.add_tag("Parent")
        tag = lib.add_tag("Tag", shorthand="T", parents=[parent], disambiguation=parent, aliases=["a", "b"], category=True)
        before = lib.tags()[tag]
        lib.change_tag(tag, changes)
    with real.open() as lib:
        assert lib.tags()[tag] == dataclasses.replace(before, **expected)


def test_a_shorthand_saved_as_empty_reads_as_none(real: Real) -> None:
    with real.open() as lib:
        tag = lib.add_tag("Tag")
        t = lib.lib.get_tag(tag)
        t.shorthand = ""  # what TagStudio's window saves for a tag without one
        lib.lib.update_tag(t)
    with real.open() as lib:
        assert lib.tags()[tag].shorthand is None


def test_changing_a_deleted_tag_does_nothing(real: Real) -> None:
    with real.open() as lib:
        tag = lib.add_tag("Tag")
        lib.lib.remove_tag(tag)
        lib.change_tag(tag, {"name": "x"})
        assert tag not in lib.tags()


# --------------------------------------------------------------------------- entries


def test_chats_are_added_complete_in_one_step(real: Real) -> None:
    names = [f"[Topic {n}] Caffè 🎮 {n}__{n:08}.url" for n in range(1, 1201)]  # more than one batch
    with real.open() as lib:
        top = lib.add_tag("Top")
        tags = [lib.add_tag(f"Tag {n}", parents=[top], aliases=[f"t{n}"]) for n in range(20)]
        new = []
        for n, name in enumerate(names):
            path = real.write_chat_file(name)
            new.append(NewEntry(path, frozenset({tags[n % 20], tags[(n * 7 + 1) % 20], top}), {"Language": "C#", "Note": f"a\n{n}"}))
        lib.add_entries(new)
    with real.open() as lib:
        entries = {e.path: e for e in lib.entries(lib.entry_paths()).values()}
        assert len(entries) == 1200
        for n in new:
            entry = entries[n.path]
            assert entry.tags == n.tags and entry.filename == Path(n.path).name
            assert {f.name: f.value for f in entry.fields} == n.fields
        note = next(f.source for f in entries[new[0].path].fields if f.name == "Note")
        language = next(f.source for f in entries[new[0].path].fields if f.name == "Language")
        assert note.is_multiline and not language.is_multiline
        assert lib.tags()[tags[3]].aliases == {"t3"}  # storing entries changed no tag
    engine = tagstudio_refresh(real.library)
    assert (engine.new_file_count, engine.unlinked_entries_count, engine.relinked_entries_count) == (0, 0, 0)


def test_a_file_tagstudio_added_first_refuses_only_its_batch(real: Real, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "ENTRY_BATCH", 2)
    first = real.write_chat_file("a__1.url")
    tagstudio_refresh(real.library)
    others = [real.write_chat_file(f"{c}__{c}.url") for c in "bcde"]
    with real.open() as lib:
        top = lib.add_tag("Top")
        tag = lib.add_tag("Tag", parents=[top], aliases=["T"])
        lib.add_entries([NewEntry(p, frozenset({tag, top}), {"F": p}) for p in (first, *others)])
        entries = {e.path: e for e in lib.entries(lib.entry_paths()).values()}
        assert set(entries) == {first, *others[1:]}  # b was in a's batch
        assert entries[first].tags == frozenset() and all(entries[p].tags == {tag, top} for p in others[1:])


def test_renaming_keeps_tags_and_fields_and_sorts_by_the_new_name(real: Real) -> None:
    from tagstudio.core.library.alchemy.enums import BrowsingState, SortingModeEnum

    with real.open() as lib:
        tag = lib.add_tag("Tag")
        paths = [real.write_chat_file(f"{c}__{c}.url") for c in "abc"]
        lib.add_entries([NewEntry(p, frozenset({tag}), {"F": p}) for p in paths])
        ids = {path: i for i, path in lib.entry_paths().items()}
        os.replace(real.library / paths[0], real.library / "chats/zzz è__a.url")
        lib.move_entry(ids[paths[0]], "chats/zzz è__a.url")
        entry = lib.entries([ids[paths[0]]])[ids[paths[0]]]
        assert entry.path == "chats/zzz è__a.url" and entry.filename == "zzz è__a.url"
        assert entry.tags == {tag} and [(f.name, f.value) for f in entry.fields] == [("F", paths[0])]
        state = BrowsingState(ascending=True, sorting_mode=SortingModeEnum.FILE_NAME)
        assert lib.lib.search_library(state, page_size=None).ids == [ids[paths[1]], ids[paths[2]], ids[paths[0]]]
        before = lib.entries([ids[paths[1]]])
        lib.move_entry(ids[paths[1]], paths[2])  # taken: nothing may change
        assert lib.entries([ids[paths[1]]]) == before
    assert tagstudio_refresh(real.library).new_file_count == 0


def test_renaming_only_upper_and_lower_case(real: Real) -> None:
    with real.open() as lib:
        old = real.write_chat_file("title__1.url")
        lib.add_entries([NewEntry(old, frozenset(), {})])
        entry_id = next(iter(lib.entry_paths()))
        os.replace(real.library / old, real.library / "chats/TITLE__1.url")
        lib.move_entry(entry_id, "chats/TITLE__1.url")
        assert lib.entry_paths() == {entry_id: "chats/TITLE__1.url"}
    assert [p.name for p in (real.library / "chats").iterdir()] == ["TITLE__1.url"]


def test_merging_an_untagged_double_into_the_real_entry(real: Real) -> None:
    with real.open() as lib:
        tag, extra = lib.add_tag("Tag"), lib.add_tag("Extra")
        lib.add_entries([NewEntry(real.write_chat_file("a__1.url"), frozenset({tag}), {"F": "1"})])
        lib.add_entries([NewEntry(real.write_chat_file("b__1.url"), frozenset({extra}), {"G": "2"})])
        old, double = sorted(lib.entry_paths())
        lib.merge_entries(double, old)
        merged = lib.entries([old, double])
        assert set(merged) == {old}
        assert merged[old].tags == {tag, extra} and {f.name: f.value for f in merged[old].fields} == {"F": "1", "G": "2"}


def test_removing_entries_leaves_the_others(real: Real) -> None:
    with real.open() as lib:
        tag = lib.add_tag("Tag")
        lib.add_entries([NewEntry(real.write_chat_file(f"{n}__{n}.url"), frozenset({tag}), {"F": "x"}) for n in range(5)])
        ids = sorted(lib.entry_paths())
        lib.remove_entries(ids[1:3])
        left = lib.entries(ids)
        assert sorted(left) == [ids[0], *ids[3:]] and all(e.tags == {tag} and e.fields for e in left.values())


def test_tagging_and_untagging(real: Real) -> None:
    with real.open() as lib:
        a, b = lib.add_tag("A"), lib.add_tag("B")
        lib.add_entries([NewEntry(real.write_chat_file(f"{n}__{n}.url"), frozenset({a}), {}) for n in range(3)])
        ids = sorted(lib.entry_paths())
        lib.tag_entries(b, ids[:2])
        lib.tag_entries(b, ids[:2])  # again: harmless
        lib.untag_entries(a, [ids[0]])
        assert [lib.entries([i])[i].tags for i in ids] == [{b}, {a, b}, {a}]
        with pytest.raises(chatlib.TagStudioError, match="couldn't tag chats"):
            lib.tag_entries(99999, ids)


# --------------------------------------------------------------------------- fields


def test_fields_are_changed_in_place_and_only_the_right_one_is_removed(real: Real) -> None:
    with real.open() as lib:
        lib.add_entries([NewEntry(real.write_chat_file(f"{n}__{n}.url"), frozenset(), {"Lang": "C#", "Note": "n"}) for n in range(2)])
        first, second = sorted(lib.entry_paths())
        old = {f.name: f for f in lib.entries([first])[first].fields}
        lib.change_field(first, old["Lang"], "Rust\nand C")
        lib.add_field(first, "New", "x")
        lib.remove_field(first, old["Note"])
        entries = lib.entries([first, second])
        now = {f.name: f for f in entries[first].fields}
        assert {n: f.value for n, f in now.items()} == {"Lang": "Rust\nand C", "New": "x"}
        assert now["Lang"].source.id == old["Lang"].source.id and now["Lang"].source.is_multiline
        assert {f.name: f.value for f in entries[second].fields} == {"Lang": "C#", "Note": "n"}


@pytest.mark.parametrize("value", ["x", "two\nlines", "tab\there", "🎮 è 日本語", "'; DROP TABLE tags; --", pytest.param("x" * 40_000, id="long")])
def test_field_texts_are_stored_unchanged(real: Real, value: str) -> None:
    with real.open() as lib:
        lib.add_entries([NewEntry(real.write_chat_file("a__1.url"), frozenset(), {"F": value})])
    with real.open() as lib:
        assert next(iter(lib.entries(lib.entry_paths()).values())).fields[0].value == value


# --------------------------------------------------------------------------- when TagStudio is busy


def hold_the_database(library: Path) -> sqlite3.Connection:
    """Another program in the middle of a write."""
    con = sqlite3.connect(chatlib.library_db_path(library), isolation_level=None, check_same_thread=False)
    con.execute("BEGIN IMMEDIATE")
    return con


def test_a_busy_database_stops_with_a_message(real: Real, quick: None) -> None:
    with real.open() as lib:
        tag = lib.add_tag("Tag")
        busy = hold_the_database(real.library)
        started = time.monotonic()
        try:
            for action in (lambda: lib.add_tag("x"), lambda: lib.change_tag(tag, {"aliases": ["y"]})):
                with pytest.raises(chatlib.LockedError, match="TagStudio is busy") as caught:
                    action()
                assert caught.value.exit_code == chatlib.EXIT_LOCKED
        finally:
            busy.close()
        assert time.monotonic() - started < 5
        assert lib.tags()[tag].aliases == frozenset() and len(lib.tags()) == 4


def test_a_short_wait_is_enough_when_the_database_is_freed(real: Real) -> None:
    with real.open() as lib:
        tag = lib.add_tag("Tag")
        busy = hold_the_database(real.library)
        threading.Timer(0.5, busy.close).start()
        lib.change_tag(tag, {"aliases": ["y"]})  # one of the calls that TagStudio lets fail at once
        assert lib.tags()[tag].aliases == {"y"}


def test_reading_works_while_tagstudio_writes(real: Real, quick: None) -> None:
    with real.open() as lib:
        lib.add_tag("Tag")
    busy = hold_the_database(real.library)
    try:
        with real.open() as lib:
            assert len(lib.tags()) == 4 and lib.entry_paths() == {}
    finally:
        busy.close()


def test_an_open_window_is_recognised(real: Real) -> None:
    real.code  # noqa: B018  (loads TagStudio)
    from tagstudio.core.library.alchemy.library import Library

    assert not chatlib.tagstudio_seems_open(real.library)
    window = Library()
    window.open_library(real.library)
    assert chatlib.tagstudio_seems_open(real.library)
    window.close()
    assert not chatlib.tagstudio_seems_open(real.library)
    con = sqlite3.connect(chatlib.library_db_path(real.library))
    con.execute("PRAGMA journal_mode=DELETE")  # as on a network share: no sign either way
    con.close()
    assert chatlib.tagstudio_seems_open(real.library)


def test_an_open_window_needs_the_library_reopened(real: Real) -> None:
    """Why the message says "reopen the library": a sync isn't enough (facts W1, W13)."""
    from tagstudio.core.library.alchemy.library import Library

    window = Library()
    assert window.open_library(real.library).success
    try:
        tagstudio_refresh(real.library, window)
        with real.open() as lib:
            tag = lib.add_tag("Made by chatlib")
            lib.add_entries([NewEntry(real.write_chat_file("a__1.url"), frozenset({tag}), {})])
        real.write_chat_file("the user's own file.url")
        tagstudio_refresh(real.library, window)
        assert window.get_tag_ids_by_name("Made by chatlib") == set()
        assert len(window.get_paths()) == 1  # the user's own file wasn't added
        window.close()
        assert window.open_library(real.library).success
        tagstudio_refresh(real.library, window)
        assert window.get_tag_ids_by_name("Made by chatlib") == {tag} and len(window.get_paths()) == 2
    finally:
        window.close()
