"""Tests for the commands (M5), run through the command line (chatlib.main) on scratch libraries."""

import json
import os
import re
import shlex
import shutil
import socket
import sqlite3
import stat
import subprocess
import zipfile
from pathlib import Path

import pytest

import chatlib
from helpers import (
    CODE,
    MODS,
    REPO,
    RIFT,
    VS,
    Library,
    Real,
    a_tag,
    assert_in_step,
    chat_id,
    compat_entry,
    field_of,
    read_library,
    snapshot,
    there_file_renamed,
    unchanged,
)

NEW = "https://claude.ai/chat/54444444-4444-4444-4444-444444444444"
CHARACTER = "Made-Up_Character0123456789-NotARealId_abcd"  # 43 characters, like the real ones


class Cli:
    """Runs commands on the scratch library as you'd type them, and keeps what they print."""

    def __init__(self, lib: Library, capsys: pytest.CaptureFixture) -> None:
        self.lib, self.capsys = lib, capsys
        self.out = self.err = ""

    def __call__(self, *words: str) -> int:
        self.capsys.readouterr()
        try:
            code = chatlib.main([*words, "--library", str(self.lib.path)])
        except SystemExit as e:
            code = e.code
        self.out, self.err = self.capsys.readouterr()
        return code

    def ok(self, *words: str) -> str:
        code = self(*words)
        assert code == chatlib.EXIT_OK, self.out + self.err
        return self.out

    def refused(self, *words: str, code: int = chatlib.EXIT_USAGE) -> str:
        before = snapshot(self.lib.path)
        assert self(*words) == code, self.out + self.err
        unchanged(before, self.lib.path)
        return self.err + self.out


@pytest.fixture
def cli(lib: Library, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> Cli:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", lib.real.base)
    return Cli(lib, capsys)


def chat(lib: Library, n: int) -> dict:
    return next(c for c in lib.chats if c["id"] == chat_id(n))


# --------------------------------------------------------------------------- add


def test_add(cli: Cli) -> None:
    out = cli.ok("add", NEW, " [New] Caffè: 🎮? ", "--tag", "vs", "Code", "--field", "language=C#", "Date=2026-12-23", "--tag", "modding")
    assert "DONE  chat added: [New] Caffè: 🎮?  [Vintage Story, Code, Mods (VS)]" in out
    assert out.rstrip().endswith("Result: done")
    assert_in_step(cli.lib.path)
    assert chat(cli.lib, 5) == {
        "id": chat_id(5), "platform": "Claude", "title": "[New] Caffè: 🎮?", "url": NEW,
        "file": "chats/[New] Caffè_ 🎮___54444444.url", "tags": [VS, CODE, MODS],
        "fields": {"Language": "C#", "Date": "2026-12-23"},  # "Language" as it's written on the other chats
    }  # fmt: skip


def test_adding_the_same_chat_again_does_nothing(cli: Cli) -> None:
    words = ("add", NEW, "[New] one", "--tag", "Code", "vs", "--field", "A=b")
    cli.ok(*words)
    before = snapshot(cli.lib.path)
    assert "nothing to do" in cli.ok(*words)
    unchanged(before, cli.lib.path)
    text = cli.refused("add", NEW, "[New] other title")
    assert "is in chat.json already: [New] one" in text and "Character.AI" not in text
    assert "is in chat.json already" in cli.refused("add", NEW, "[New] one", "--tag", "Code")
    assert "is in chat.json already" in cli.refused("add", NEW, "[New] one", "--id", "another-id")


@pytest.mark.parametrize(
    ("words", "expected"),
    [
        (("file:///C:/x.exe", "t"), "isn't a link starting with http"),
        (("https://example.com/c/1", "t"), "doesn't know the platform of example.com: add --platform"),
        (("https://www.perplexity.ai/search/how-to-x-AbCd", "t"), "id can't be read from https://www.perplexity.ai"),
        (("https://www.perplexity.ai/search/what-is-internationalization", "t"), "id can't be read"),  # a long word is no id
        (("https://claude.ai/recents", "t"), "id can't be read"),
        ((NEW, ""), "'title' must be one line"),
        ((NEW, "a\nb"), "'title' must be one line"),
        ((NEW, "t", "--tag", "Cod", "nope"), "There is no tag 'Cod' in tags.json (did you mean 'Code'?). `newtag` makes one"),
        ((NEW, "t", "--field", "novalue"), "must be NAME=TEXT"),
        ((NEW, "t", "--id", "a b"), "'id' must be the platform's chat id"),
        ((NEW, "roses", "in", "winter"), "needs quotes around it"),
        ((NEW, "t", "--id", NEW), "'id' must be the platform's chat id"),  # not the whole link
    ],
)
def test_add_refuses(cli: Cli, words: tuple, expected: str) -> None:
    assert expected in cli.refused("add", *words)


def test_one_entry_covers_all_chats_with_a_character(cli: Cli) -> None:
    """Character.AI: every chat with the same character has the same link."""
    link = f"https://character.ai/chat/{CHARACTER}"
    cli.ok("add", link, "[Roleplay] made-up character")
    assert cli.lib.chats[-1]["file"] == f"chats/[Roleplay] made-up character__{CHARACTER[:8]}.url"
    text = cli.refused("add", link, "[Roleplay] another chat with it")
    assert "is in chat.json already" in text and "one entry covers all your chats with it" in text


def test_all_unknown_tags_are_named_at_once(cli: Cli) -> None:
    text = cli.refused("add", NEW, "t", "--tag", "Cod", "Code", "nope")
    assert "'Cod'" in text and "'nope'" in text


@pytest.mark.parametrize(
    ("link", "options", "expected"),
    [
        ("https://claude.ai/chat/54444444-4444-4444-4444-444444444444?x=1", (), (chat_id(5), "Claude")),
        ("https://claude.ai/project/94444444-4444-4444-4444-444444444444/chat/54444444-4444-4444-4444-444444444444", (), (chat_id(5), "Claude")),
        ("https://www.perplexity.ai/search/54444444-4444-4444-4444-444444444444", (), (chat_id(5), "Perplexity")),
        ("https://www.perplexity.ai/session/54444444-4444-4444-4444-444444444444", (), (chat_id(5), "Perplexity")),
        ("https://www.perplexity.ai/search/made-up-question-MadeUp0Id1For2Tests3xy", (), ("MadeUp0Id1For2Tests3xy", "Perplexity")),
        (f"https://character.ai/chat/{CHARACTER}", (), (CHARACTER, "Character.AI")),
        (f"https://character.ai/chat/{CHARACTER}?hist=54444444-4444-4444-4444-444444444444", (), (chat_id(5), "Character.AI")),
        ("https://gemini.google.com/app/0123456789abcdef", (), ("0123456789abcdef", "Gemini")),
        ("https://www.perplexity.ai/search/how-to-AbCd", ("--id", "AbCd1234"), ("AbCd1234", "Perplexity")),
        ("https://example.com/54444444-4444-4444-4444-444444444444", ("--platform", "Mine"), (chat_id(5), "Mine")),
    ],
)
def test_id_and_platform_from_the_link(cli: Cli, link: str, options: tuple, expected: tuple) -> None:
    cli.ok("add", link, "[New] x", *options)
    added = cli.lib.chats[-1]
    assert (added["id"], added["platform"], added["url"]) == (*expected, link)
    assert_in_step(cli.lib.path)


# --------------------------------------------------------------------------- naming a chat


@pytest.mark.parametrize(
    "text",
    [
        chat_id(0),
        "04444444",
        "0444",
        f"https://claude.ai/chat/{chat_id(0)}",
        f"https://claude.ai/chat/{chat_id(0).upper()}?from=x",
        "[Vintage Story] KeyLock fork cleanup__04444444.url",
        "C:\\anywhere\\chats\\[vintage story] keylock fork cleanup__04444444.url",
        "[vintage story] KeyLock Fork Cleanup",
    ],
)
def test_ways_to_name_a_chat(cli: Cli, text: str) -> None:
    out = cli.ok("untag", text, "Code")
    assert "tag taken off a chat: [Vintage Story] KeyLock fork cleanup: Code" in out and "NOTE" not in out
    assert_in_step(cli.lib.path)


def test_a_link_that_was_corrected_without_the_id(cli: Cli) -> None:
    """The chat's id is still the one of the wrong link, which belongs to another chat. No command may hit the wrong one."""
    lib, wrong = cli.lib, chat(cli.lib, 0)["url"]
    lib.edit_chat(0, url=NEW)
    out = cli.ok("sync")
    assert f'its id is still the one of its old link: change "id" to {chat_id(5)}, too' in out
    assert "No chat in chat.json fits" in cli.refused("field", wrong, "Mood=x")
    for words in (("add", wrong, "[Garden] plums"), ("import", table(lib.real.root, f"url,title\n{wrong},[Garden] plums\n"))):
        text = cli.refused(*words)
        assert "has this id, but another link" in text and "KeyLock fork cleanup" in text and "is in chat.json already" not in text
    assert "still the one of its old link" not in cli.ok("sync")  # said once, when the link changed
    lib.edit_chat(0, id=chat_id(5))
    cli.ok("sync")
    cli.ok("add", wrong, "[Garden] plums")
    assert_in_step(lib.path)


def test_a_chat_that_cant_be_found(cli: Cli) -> None:
    text = cli.refused("tag", "KeyLock fork cleanup", "Code")
    assert "No chat in chat.json fits 'KeyLock fork cleanup'. Did you mean:\n- 04444444" in text
    assert "fits '044'" in cli.refused("tag", "044", "Code")  # too short to mean anything
    cli.ok("add", "https://claude.ai/chat/04444444-9999-4444-4444-444444444444", "[Other] twin")
    assert f"2 chats fit '04444444': use more of the id, or the link.\n- {chat_id(0)}" in cli.refused("untag", "04444444", "Code")


# --------------------------------------------------------------------------- tag, untag


def test_tag_and_untag(cli: Cli) -> None:
    out = cli.ok("tag", "24444444", "rift", "VS", "Code", "code")
    assert out.count("DONE  tag added to a chat") == 3 and "NOTE" not in out
    assert chat(cli.lib, 2)["tags"] == [RIFT, VS, CODE]
    assert "nothing to do" in cli.ok("tag", "24444444", "Code")
    out = cli.ok("untag", "24444444", "Code", MODS)
    assert "doesn't have the tag 'Mods (VS)'" in out and "tag taken off a chat" in out
    assert chat(cli.lib, 2)["tags"] == [RIFT, VS]
    assert_in_step(cli.lib.path)


def test_a_name_that_fits_several_tags_is_refused(cli: Cli) -> None:
    cli.ok("newtag", "Minecraft", "--shorthand", "MC")
    cli.ok("newtag", "Mods", "--parent", "MC")
    assert "2 tags fit 'Mods': 'Mods (VS)', 'Mods (MC)'. Use one of these names" in cli.refused("tag", "24444444", "Mods")
    cli.ok("tag", "24444444", "mods (mc)")
    assert_in_step(cli.lib.path)


def test_edits_elsewhere_in_tagstudio_do_not_stop_a_command(cli: Cli) -> None:
    lib = cli.lib
    lib.save_tag(RIFT, name="Renamed there")  # another tag
    with lib.window() as window:
        window.remove_tags_from_entries(lib.entry_id(0), lib.tag(VS)["ts_id"])  # the same chat, another tag
        window.update_text_field(lib.entry_id(0), field_of(window, lib.entry_id(0), "Date"), "Date", "mine", False)
    (lib.path / "chats" / "of no chat.url").write_text("[InternetShortcut]\nURL=https://example.com/", encoding="utf-8")
    there = read_library(lib.path)
    out = cli.ok("untag", "04444444", "Code")
    assert "of no chat.url" not in out  # only `sync` looks through everything
    assert "tag 'Vintage Story': not tagged in TagStudio, but tagged here. Left as it is; `sync` asks about it" in out
    assert "field 'Date': 'mine' in TagStudio, but '2026-12-08' here" in out
    now = read_library(lib.path)
    assert now["tags"] == there["tags"]
    entry = lib.entry_id(0)
    assert there["entries"][entry]["tags"] - now["entries"][entry]["tags"] == {lib.tag(CODE)["ts_id"]}
    assert now["entries"][entry]["fields"] == there["entries"][entry]["fields"]
    assert cli("sync") == chatlib.EXIT_CONFLICT and cli.out.count("  ASK ") == 3  # they're still asked about
    assert "of no chat.url" in cli.out


def test_a_command_does_what_it_names_also_when_tagstudio_differs(cli: Cli) -> None:
    lib = cli.lib
    with lib.window() as window:
        window.add_tags_to_entries(lib.entry_id(2), lib.tag(CODE)["ts_id"])  # chat.json doesn't have this one
        window.remove_tags_from_entries(lib.entry_id(0), lib.tag(VS)["ts_id"])  # and still has this one
        window.remove_entry_field(field_of(window, lib.entry_id(0), "Date"), [lib.entry_id(0)])
    assert "DONE  tag taken off a chat: [Translation] Caffè 🎮 notes: Code" in cli.ok("untag", "24444444", "Code")
    assert "DONE  tag added to a chat: [Vintage Story] KeyLock fork cleanup: Vintage Story" in cli.ok("tag", "04444444", "Vintage Story")
    assert "DONE  field added" in cli.ok("field", "04444444", "Date=2026-12-08")
    there_file_renamed(lib)
    assert "DONE  chat renamed" in cli.ok("rename", "14444444", "[RiftLauncher] installation backup")
    assert "nothing to do" in cli.ok("sync")
    assert_in_step(lib.path)


@pytest.mark.parametrize("wanted", ["C#", "Rust"])  # as chat.json has it already, or a new text
def test_a_field_with_another_text_in_tagstudio_is_asked_about_even_if_named(cli: Cli, wanted: str) -> None:
    lib = cli.lib
    with lib.window() as window:
        window.update_text_field(lib.entry_id(0), field_of(window, lib.entry_id(0), "Language"), "Language", "C++", False)
    text = cli.refused("field", "04444444", f"Language={wanted}", code=chatlib.EXIT_CONFLICT)
    assert f"TagStudio: 'C++'\n        chatlib:   '{wanted}'" in text


def test_a_tag_deleted_in_tagstudio_is_asked_about_when_you_use_it(cli: Cli) -> None:
    lib = cli.lib
    with lib.window() as window:
        window.remove_tag(lib.tag(RIFT)["ts_id"])
    text = cli.refused("tag", "24444444", RIFT, code=chatlib.EXIT_CONFLICT)
    assert "tag 'RiftLauncher'" in text and "deleted" in text
    code = re.search(r"--overwrite ([0-9a-f]{4})", text)[1]
    cli.ok("tag", "24444444", "Code")  # other tags aren't affected
    text = cli.refused("tag", "24444444", RIFT, "--overwrite", code, code=chatlib.EXIT_CONFLICT)  # that was a write in between
    code = re.findall(r"--overwrite ([0-9a-f]{4})", text)[-1]
    cli.ok("tag", "24444444", RIFT, "--overwrite", code)
    with lib.window() as window:
        assert [t.name for t in window.get_entry_full(lib.entry_id(2)).tags if t.name == RIFT]


def test_hand_edits_of_other_chats_wait_for_sync(cli: Cli) -> None:
    lib = cli.lib
    lib.edit_chat(1, title="[Rift] edited by hand", tags=[CODE])
    lib.edit_tag(RIFT, aliases=["by hand"])
    before = read_library(lib.path)
    cli.ok("tag", "24444444", "Code")
    after = read_library(lib.path)
    assert after["files"] == before["files"] and after["tags"] == before["tags"]
    out = cli.ok("sync")  # and go through then, without a question
    assert "chat renamed" in out and "tag changed: RiftLauncher" in out
    assert_in_step(lib.path)


# --------------------------------------------------------------------------- rename, field


def test_rename_keeps_everything(cli: Cli) -> None:
    from tagstudio.core.library.alchemy.fields import TextField

    lib = cli.lib
    entry = lib.entry_id(0)
    with lib.window() as window:
        window.add_tags_to_entries(entry, 1)  # Favorite
        window.add_field_to_entries(entry, TextField(name="Mine", value="x"))
    before = read_library(lib.path)["entries"][entry]
    out = cli.ok("rename", "04444444", "[VS] KeyLock: fork?")
    assert "chat renamed: [Vintage Story] KeyLock fork cleanup__04444444.url -> [VS] KeyLock_ fork___04444444.url" in out
    after = assert_in_step(lib.path, own_tags=("Favorite",))["entries"][entry]
    assert (after["tags"], after["fields"]) == (before["tags"], before["fields"])
    assert "nothing to do" in cli.ok("rename", "04444444", "[VS] KeyLock: fork?")
    out = cli.ok("rename", "04444444", "[VS] KeyLock* fork?")  # another title, but the same file name
    assert "chat renamed" not in out and chat(lib, 0)["title"] == "[VS] KeyLock* fork?"
    assert_in_step(lib.path, own_tags=("Favorite",))


def test_rename_after_the_file_was_renamed_outside(cli: Cli) -> None:
    there_file_renamed(cli.lib)
    cli.ok("rename", "14444444", "[Rift] third name")
    assert_in_step(cli.lib.path)


def test_field(cli: Cli) -> None:
    cli.ok("field", "04444444", "language=Rust", "Note=a = b\nc", "--remove", "date")
    assert chat(cli.lib, 0)["fields"] == {"Language": "Rust", "Note": "a = b\nc"}
    assert_in_step(cli.lib.path)
    assert "has no field 'Date'" in cli.ok("field", "04444444", "--remove", "Date")
    assert "Nothing to set or remove" in cli.refused("field", "04444444")


# --------------------------------------------------------------------------- remove


def test_remove(cli: Cli) -> None:
    out = cli.ok("remove", "04444444")
    assert "chat removed: [Vintage Story] KeyLock fork cleanup" in out
    assert len(assert_in_step(cli.lib.path)["files"]) == 2
    assert "No chat in chat.json fits" in cli.refused("remove", chat_id(0))


def test_remove_asks_when_the_chat_has_things_of_yours(cli: Cli) -> None:
    from tagstudio.core.library.alchemy.fields import TextField

    lib = cli.lib
    with lib.window() as window:
        window.add_tags_to_entries(lib.entry_id(1), [1, lib.tag("Mods")["ts_id"]])
        window.add_field_to_entries(lib.entry_id(1), TextField(name="Mine", value="x"))
    text = cli.refused("remove", "14444444", code=chatlib.EXIT_CONFLICT)
    assert "has things added there: tag 'Favorite', tag 'Mods (VS)', field 'Mine': 'x'" in text
    assert "would delete 1 chat that is no longer wanted, but has things added in TagStudio" in text
    assert "A. keep the chat: do nothing" in text and "run the command again" not in text
    cli.ok("remove", "14444444", "--overwrite", re.search(r"--overwrite ([0-9a-f]{4})", text)[1])
    assert len(assert_in_step(lib.path)["files"]) == 2


def test_removing_a_chat_that_never_reached_tagstudio(cli: Cli) -> None:
    cli.lib.put(chats=[*cli.lib.chats, {"id": "by-hand", "platform": "x", "title": "t", "url": "https://x.y/z", "tags": []}])
    cli.ok("remove", "by-hand")
    assert_in_step(cli.lib.path)


# --------------------------------------------------------------------------- newtag


def test_newtag(cli: Cli) -> None:
    out = cli.ok("newtag", " Minecraft ", "--shorthand", "MC", "--alias", "Mine Craft", "MCraft", "--category")
    assert "tag made: Minecraft" in out
    cli.ok("newtag", "Redstone", "--parent", "mc", "Code", "--disambiguation", "mcraft")
    game, redstone = cli.lib.tags[-2:]
    assert game == {"name": "Minecraft", "shorthand": "MC", "aliases": ["Mine Craft", "MCraft"], "parents": [],
                    "disambiguation": None, "category": True, "ts_id": game["ts_id"]}  # fmt: skip
    assert redstone["parents"] == ["Minecraft", "Code"] and redstone["disambiguation"] == "Minecraft"
    assert redstone["aliases"] == ["Redstone (MC)"]
    assert_in_step(cli.lib.path)


def test_newtag_with_a_taken_name(cli: Cli) -> None:
    cli.ok("newtag", "Minecraft", "--shorthand", "MC", "--category")
    assert "Add --disambiguation <parent>" in cli.refused("newtag", "Mods", "--parent", "mc", "Code")
    assert "'Mods (VS)' already" in cli.refused("newtag", "mods")
    out = cli.ok("newtag", "Mods", "--parent", "mc")  # one parent: that's the one
    assert "tag made: Mods (MC)" in out
    assert cli.lib.tags[-1]["disambiguation"] == "Minecraft" and cli.lib.tags[-1]["aliases"] == ["Mods (MC)"]
    cli.ok("newtag", "Mods", "--disambiguation", "Code", "--alias", "m")
    assert cli.lib.tags[-1]["parents"] == ["Code"] and cli.lib.tags[-1]["aliases"] == ["m", "Mods (Code)"]
    assert_in_step(cli.lib.path)
    with cli.lib.window() as window:  # what the alias is for: the name as it's shown finds this tag only
        assert window.get_tag_ids_by_name("Mods (MC)") == {next(t["ts_id"] for t in cli.lib.tags if t["disambiguation"] == "Minecraft")}


def test_newtag_twice_and_errors(cli: Cli) -> None:
    words = ("newtag", "Rust", "--shorthand", "RS", "--parent", "Code", "--alias", "a", "b")
    cli.ok(*words)
    assert "nothing to do" in cli.ok(*words)
    mods = ("newtag", "Mods", "--parent", "Rust")
    cli.ok(*mods)
    assert "nothing to do" in cli.ok(*mods)
    assert "'Rust' is in tags.json already" in cli.refused("newtag", "rust")
    assert "There is no tag 'nope'" in cli.refused("newtag", "x", "--parent", "nope")
    assert "built-in tag" in cli.refused("newtag", "Favorite")
    assert "'name' must be one line" in cli.refused("newtag", " ")
    assert "'Code' has no disambiguation yet" in cli.refused("newtag", "Code", "--parent", "VS")
    assert 'newtag Saves --disambiguation "Vintage Story"' in cli.refused("newtag", "Saves (VS)")
    cli.ok("newtag", "C++ (old)")  # not the name of a tag in the brackets


def test_newtag_warns_about_names_that_find_several_tags(cli: Cli) -> None:
    out = cli.ok("newtag", "Visual Studio", "--shorthand", "VS", "--alias", "Rift")
    assert "searching 'VS' in TagStudio will also find 'Vintage Story'" in out
    assert "searching 'Rift' in TagStudio will also find 'RiftLauncher'" in out
    assert_in_step(cli.lib.path)


def test_newtag_takes_over_your_own_tag_only_if_it_is_the_same(cli: Cli) -> None:
    from tagstudio.core.library.alchemy.models import Tag, TagAlias

    with cli.lib.window() as window:
        plain = window.add_tag(Tag("Blender")).id
        window.add_tag(Tag("Krita"), aliases=[TagAlias("paint")])
        window.add_tag(Tag("Gimp", shorthand="GP"))
    assert "tag made" not in cli.ok("newtag", "Blender")
    assert cli.lib.tag("Blender")["ts_id"] == plain
    text = cli.refused("newtag", "Krita", "--alias", "drawing", code=chatlib.EXIT_CONFLICT)
    assert "tag 'Krita', aliases" in text and "paint" in text
    assert "run your command again with --shorthand GP" in cli.refused("newtag", "Gimp", "--shorthand", "G", code=chatlib.EXIT_CONFLICT)
    assert_in_step(cli.lib.path)


# --------------------------------------------------------------------------- import


def table(folder: Path, text: str, encoding: str = "utf-8", name: str = "chats.csv") -> str:
    path = folder / name
    path.write_bytes(text.encode(encoding))
    return str(path)


ROWS = [
    ("url", "Title", "tags", "Language", "id", "platform"),
    (NEW, "[New] five, with comma", "Vintage Story; code", "C#", "", ""),
    ("https://x.test/abc", "[X] Caffè", "", "", "abc", "Mine"),
    ("", "", "", "", "", ""),
    ("https://claude.ai/chat/64444444-4444-4444-4444-444444444444", '[New] "six"', "rift", "", "", ""),
]


def as_csv(delimiter: str, eol: str = "\r\n") -> str:
    def cell(text: str) -> str:
        return '"' + text.replace('"', '""') + '"' if any(c in text for c in f'{delimiter}"\n') else text

    return eol.join(delimiter.join(map(cell, row)) for row in ROWS) + eol


@pytest.mark.parametrize(
    ("text", "encoding"),
    [
        (as_csv(","), "utf-8"),
        (as_csv(";"), "utf-8-sig"),  # Excel with a comma as decimal sign, "CSV UTF-8"
        (as_csv(";"), "cp1252"),  # Excel's plain "CSV"
        ("sep=;\r\n" + as_csv(";"), "utf-8"),
        (as_csv("\t", "\n"), "utf-16"),  # Excel's "Unicode text"
    ],
    ids=["comma", "semicolon", "ansi", "sep", "unicode-text"],
)
def test_import_a_table(cli: Cli, text: str, encoding: str) -> None:
    out = cli.ok("import", table(cli.lib.real.root, text, encoding))
    assert out.count("DONE  chat added") == 3 and " of 3 " not in out  # no note about chats it had already
    assert_in_step(cli.lib.path)
    five, x, six = cli.lib.chats[-3:]
    assert five["title"] == "[New] five, with comma" and five["tags"] == [VS, CODE] and five["fields"] == {"Language": "C#"}
    assert (x["id"], x["platform"], x["title"], x["fields"]) == ("abc", "Mine", "[X] Caffè", {})
    assert six["title"] == '[New] "six"' and six["tags"] == [RIFT] and six["platform"] == "Claude"
    before = snapshot(cli.lib.path)
    again = cli.ok("import", str(cli.lib.real.root / "chats.csv"))
    assert "3 chats of 3 in the list already" in again and "nothing to do" in again
    unchanged(before, cli.lib.path)


def test_import_lists_every_mistake_and_imports_nothing(cli: Cli) -> None:
    rows = ["url,title,tags", f"{NEW},ok,Code", f"{NEW},twice,", "nolink,x,", f"https://claude.ai/chat/{chat_id(6)},,", f"https://claude.ai/chat/{chat_id(7)},t,nope;Cod"]
    text = cli.refused("import", table(cli.lib.real.root, "\n".join(rows)))
    for expected in ("Nothing was imported, because chats.csv has mistakes", "line 3: the same chat as line 2", "line 4: 'nolink' isn't a link",
                     "line 5: a chat needs a url and a title", "line 6: There is no tag 'nope'", "line 6: There is no tag 'Cod'"):  # fmt: skip
        assert expected in text, text


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "must name the columns, among them url and title"),
        ("link,tags\nx,y\n", "Missing: title"),
        ("url,link,title\na,b,c\n", "two columns for url"),
        (f"url,title\n{NEW},a,b\n", "line 2 has more cells than the first line"),
        (f'url,title\n{NEW},"never closed\n', "can't be read"),
        ("[1]", "must hold a list of chats"),
        ("{", "isn't valid JSON"),
        ('[{"url": "https://claude.ai/chat/x", "titel": "t"}]', "unknown key 'titel'"),
        ('[{"url": 5, "title": "t"}]', "needs a url and a title"),
        ('[{"url": "u", "title": "t", "tags": "Code"}]', "tags must be a list"),
        ('[{"url": "u", "title": "t", "platform": 5}]', "id and platform must be texts"),
    ],
)
def test_import_refuses_files_it_cannot_read(cli: Cli, text: str, expected: str) -> None:
    assert expected in cli.refused("import", table(cli.lib.real.root, text))


def test_import_says_what_to_do_about_typical_mistakes(cli: Cli) -> None:
    folder = cli.lib.real.root
    text = cli.refused("import", table(folder, f"url;title;tags\n{NEW};x;VS;Code\n"))  # Excel puts quotes there, people don't
    assert "a cell with a ';' in it needs quotes around it" in text
    text = cli.refused("import", table(folder, "url,title\nhttps://www.perplexity.ai/search/how-to,x\nhttps://example.com/54444444-4444-4444-4444-444444444444,y\n"))
    assert 'fill in the column "id"' in text and 'fill in the column "platform"' in text and "--id" not in text and "--platform" not in text
    text = cli.refused("import", table(folder, f"url,title,id\nhttps://claude.ai/chat/{chat_id(0)},x,{chat_id(1)}\n"))
    assert "its id belongs to [RiftLauncher] installation backup, but its link to [Vintage Story] KeyLock fork cleanup" in text
    out = cli.ok("import", table(folder, f"url,title,labels,Dat\n{NEW},x,Code,2026-12-24\n"), "--dry-run")
    assert "columns that become fields: labels, Dat\n" in out


def test_import_missing_and_zip_files(cli: Cli, scratch: Path) -> None:
    assert "can't be read" in cli.refused("import", str(scratch / "no.csv"))
    shutil.make_archive(str(scratch / "export"), "zip", cli.lib.real.base)
    assert "unzip it" in cli.refused("import", str(scratch / "export.zip"))
    shutil.copy(scratch / "export.zip", scratch / "chats.xlsx")  # an Excel file is a zip file, too
    text = cli.refused("import", str(scratch / "chats.xlsx"))
    assert "save it as CSV" in text and "unzip" not in text


def test_import_a_list_like_chat_json(cli: Cli, scratch: Path) -> None:
    other = {"format": 1, "chats": [{**chat(cli.lib, 0), "id": "n-1", "url": "https://claude.ai/chat/n-1", "file": "chats/elsewhere__n-1.url", "tags": ["code"]}]}
    cli.ok("import", table(scratch, json.dumps(other), name="list.json"))
    added = cli.lib.chats[-1]
    assert added["file"] == "chats/[Vintage Story] KeyLock fork cleanup__n-1.url" and added["tags"] == [CODE]
    assert_in_step(cli.lib.path)


def test_importing_a_chat_that_was_deleted_by_hand_brings_its_tags_back(cli: Cli, scratch: Path) -> None:
    lib = cli.lib
    before, old = read_library(lib.path), lib.chats[0]
    lib.put(chats=lib.chats[1:])
    out = cli.ok("import", table(scratch, f"url,title\n{old['url']},{old['title']}\n{lib.chats[0]['url']},x\n"))
    assert "1 chat of 2 deleted from chat.json since the last write: they get their tags and fields back" in out
    assert lib.chats[-1] == old and read_library(lib.path) == before
    assert "nothing to do" in cli.ok("sync")


def test_import_claudes_export(cli: Cli, scratch: Path) -> None:
    """Made up after public descriptions of the file: never tried with a real export."""
    export = [
        {"uuid": chat_id(5), "name": "Fixing  a\nbug ", "created_at": "2026-08-25T07:02:28.200392Z", "updated_at": "x", "account": {"uuid": "a"}, "chat_messages": [{"text": "hi"}]},
        {"uuid": chat_id(6), "name": "", "created_at": None, "chat_messages": []},
        {"uuid": chat_id(0), "name": "In the list already", "created_at": "2026-01-01T00:00:00Z", "chat_messages": []},
    ]  # fmt: skip
    out = cli.ok("import", table(scratch, json.dumps(export), name="conversations.json"))
    assert "1 chat of 3 in the list already" in out
    five, six = cli.lib.chats[-2:]
    assert (five["title"], five["url"], five["platform"], five["fields"]) == ("Fixing a bug", NEW, "Claude", {"Date": "2026-08-25"})
    assert six["title"] == "[Untitled] 64444444" and six["fields"] == {}
    assert_in_step(cli.lib.path)


# --------------------------------------------------------------------------- for every command


EVERY = {
    "add": ("add", NEW, "[New] x", "--tag", "Code", "Fresh", "--field", "A=b"),
    "tag": ("tag", "24444444", RIFT, "Fresh"),
    "untag": ("untag", "04444444", "Code", VS),
    "rename": ("rename", "04444444", "[VS] other"),
    "field": ("field", "04444444", "Language=Rust", "New=1", "--remove", "Date"),
    "remove": ("remove", "04444444"),
    "newtag": ("newtag", "Mods", "--parent", "Code", "--alias", "x"),
    "import": ("import", "many.csv"),
    "sync": ("sync",),
}


def prepare(cli: Cli, name: str) -> tuple[str, ...]:
    """A tag that isn't in TagStudio yet, so that `add` and `tag` have to make it on the way."""
    cli.lib.put(tags=[*cli.lib.tags, a_tag("Above"), a_tag("Fresh", parents=["Above"])])
    words = EVERY[name]
    if name == "import":
        words = ("import", table(cli.lib.real.root, f"url,title,tags\n{NEW},a,Fresh\nhttps://claude.ai/chat/{chat_id(6)},b,\n", name="many.csv"))
    return words


@pytest.mark.parametrize("name", EVERY)
def test_dry_run_changes_nothing_and_no_command_uses_the_network(cli: Cli, name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Finish line A8e: a slow or lost connection can't slow down or stop a write."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a network connection was opened")

    for function in ("connect", "connect_ex", "sendto"):
        monkeypatch.setattr(socket.socket, function, refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    words = prepare(cli, name)
    before = snapshot(cli.lib.path)
    out = cli.ok(*words, "--dry-run")
    assert "WOULD" in out and "nothing was changed (--dry-run)" in out
    unchanged(before, cli.lib.path)
    done = cli.ok(*words)
    assert re.findall(r"(?m)^  WOULD (.*)$", out) == re.findall(r"(?m)^  DONE  (.*)$", done)
    if name == "sync":
        assert "Result: nothing to do" in cli.ok("sync", "--dry-run")


def test_no_command_writes_after_an_update_of_tagstudio(cli: Cli) -> None:
    """An app version that isn't in compat.json stops every one of them, before it changes anything."""
    cli.ok("tag", "24444444", "Code")
    backup = backups(cli.ok("restore"))[0]
    commands = [*{**EVERY, "import": prepare(cli, "import")}.values(), ("restore", backup), ("init",)]
    app = cli.lib.real.root / "app" / "_internal"
    (app / "tagstudio-9.7.0rc1.dist-info").rename(app / "tagstudio-9.8.0.dist-info")
    for words in commands:
        text = cli.refused(*words, code=chatlib.EXIT_CHECK)
        assert "9.8.0" in text and "Nothing was changed" in text, words


class Crash(BaseException):
    pass


@pytest.mark.parametrize("name", EVERY)
def test_every_command_can_be_cut_off_anywhere_and_repeated(cli: Cli, name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    words = prepare(cli, name)
    start = cli.lib.real.root / "start"
    shutil.copytree(cli.lib.path, start)
    cli.ok(*words)
    if name != "sync":
        cli.ok("sync")  # the prepared tags that this command didn't need
    expected = (read_library(cli.lib.path)["files"], [{**c} for c in cli.lib.chats], [{**t, "ts_id": 0} for t in cli.lib.tags])
    points = 0
    while True:
        shutil.rmtree(cli.lib.path)
        shutil.copytree(start, cli.lib.path)
        passed = 0

        def checkpoint(_step: str) -> None:
            nonlocal passed
            if passed == points:
                raise Crash
            passed += 1

        with monkeypatch.context() as patch:
            patch.setattr(chatlib, "checkpoint", checkpoint)
            try:
                assert cli(*words) == chatlib.EXIT_OK
                break  # not cut off any more: every point has had its turn
            except Crash:
                pass
        assert "reopen it there" not in cli.ok(*words)  # the same command again; no window is open
        cli.ok("sync")
        assert_in_step(cli.lib.path)
        assert (read_library(cli.lib.path)["files"], [{**c} for c in cli.lib.chats], [{**t, "ts_id": 0} for t in cli.lib.tags]) == expected, (name, points)
        points += 1
    assert points >= 6, points


def test_the_printed_commands_really_keep_tagstudios_side(cli: Cli) -> None:
    """W1, choice A: run what the ASK lines say, exactly as printed; then sync has nothing to ask."""
    lib = cli.lib
    with lib.window() as window:
        window.remove_tags_from_entries(lib.entry_id(0), lib.tag(CODE)["ts_id"])
        window.add_tags_to_entries(lib.entry_id(2), lib.tag("Mods")["ts_id"])
        window.update_text_field(lib.entry_id(0), field_of(window, lib.entry_id(0), "Language"), "Language", "it's \"C++\" $x", False)
        window.remove_entry_field(field_of(window, lib.entry_id(0), "Date"), [lib.entry_id(0)])
        entry = lib.entry_id(1)
        window.remove_entries([entry])
    lib.file(1).unlink()
    there = read_library(lib.path)
    assert cli("sync") == chatlib.EXIT_CONFLICT
    printed = re.findall(r"to keep the first: (py -3\.14 .*)", cli.out)
    assert len(printed) == 5, cli.out
    for line in printed:
        words = shlex.split(line.replace('\\"', '"\\""') if '"C++' not in line else line.replace("''", "'\"'\"'").replace('\\"', '"'))
        assert words[:2] == ["py", "-3.14"] and words[-2] == "--library"
        cli.ok(*words[3:-2])
    assert "ASK" not in cli.ok("sync")
    now = assert_in_step(lib.path)
    assert now["entries"] == there["entries"] and now["files"] == there["files"]


# --------------------------------------------------------------------------- restore


def backups(out: str) -> list[str]:
    return re.findall(r"(?m)^  -     (\S+)  \(\d+ KB\)$", out)


def test_restore(cli: Cli) -> None:
    lib = cli.lib
    before = read_library(lib.path)
    files = {name: (lib.path / name).read_bytes() for name in ("chat.json", "tags.json", ".chatlib/last-sync.json")}
    cli.ok("tag", "24444444", "Code", "rift")
    cli.ok("newtag", "Later")
    names = backups(cli.ok("restore"))
    assert [n.rsplit("_", 1)[1] for n in names] == ["newtag", "tag", "sync"]
    out = cli.ok("restore", names[1])  # as it was before `tag`
    assert "sync --dry-run" in out and "a backup of how it was until now" in out
    assert "What you did in TagStudio since then" in out and f"restore {backups(cli.ok('restore'))[0]} --library" in out
    assert read_library(lib.path) == before
    assert {name: (lib.path / name).read_bytes() for name in files} == files
    assert "nothing to do" in cli.ok("sync")
    undo = backups(cli.ok("restore"))[0]
    assert undo.endswith("_restore")
    cli.ok("restore", undo)  # and a restore can be undone
    assert lib.tag("Later") and assert_in_step(lib.path)


def test_restore_after_files_changed_since(cli: Cli) -> None:
    lib = cli.lib
    cli.ok("rename", "04444444", "[VS] renamed since")
    name = backups(cli.ok("restore"))[0]
    cli.ok("add", NEW, "[New] added since")
    cli.ok("remove", "24444444")
    cli.ok("restore", name)
    assert cli("sync") == chatlib.EXIT_CONFLICT  # the file has its newer name: chatlib asks
    assert "file name" in cli.out and "[New] added since__54444444.url" in cli.out  # and mentions the newer chat's file
    cli.ok("sync", "--overwrite", re.search(r"--overwrite ([0-9a-f]{4})", cli.out)[1])
    actual = read_library(lib.path)
    assert sorted(actual["files"]) == [
        "[New] added since__54444444.url",
        "[RiftLauncher] installation backup__14444444.url",
        "[Translation] Caffè 🎮 notes__24444444.url",
        "[Vintage Story] KeyLock fork cleanup__04444444.url",
    ]


def test_restore_a_damaged_library(cli: Cli) -> None:
    lib = cli.lib
    cli.ok("tag", "24444444", "Code")
    before = read_library(lib.path)
    cli.ok("untag", "24444444", "Code")
    name = backups(cli.ok("restore"))[0]
    db = chatlib.library_db_path(lib.path)
    db.write_bytes(db.read_bytes()[:40_000] + b"\x07" * 200_000)
    assert "damaged" in (cli("tag", "24444444", "Code") and cli.err + cli.out)
    there = sorted(p.read_bytes() for p in (db, lib.path / "chat.json", lib.path / "tags.json", lib.path / ".chatlib" / "last-sync.json"))
    cli.ok("restore", name)
    assert read_library(lib.path) == before
    damaged = backups(cli.ok("restore"))[0]
    assert damaged.endswith("_damaged")
    with zipfile.ZipFile(lib.path / ".chatlib" / "backups" / f"{damaged}.zip") as kept:  # everything just as it was
        assert sorted(map(kept.read, kept.namelist())) == there


def test_restore_refuses(cli: Cli) -> None:
    lib = cli.lib
    cli.ok("tag", "24444444", "Code")
    names = backups(cli.ok("restore"))
    assert "There is no backup 'x'" in cli.refused("restore", "x")
    assert "There is no backup" in cli.refused("restore", f"../backups/{names[0]}")
    folder = lib.path / ".chatlib" / "backups"
    (folder / "2026-01-01_000000Z_x.zip").write_bytes(b"no zip")
    assert "can't be restored, so nothing was changed" in cli.refused("restore", "2026-01-01_000000Z_x", code=chatlib.EXIT_CHECK)
    with lib.window():
        assert cli("restore", names[0]) == chatlib.EXIT_LOCKED
        assert "TagStudio has this library open: close TagStudio" in cli.err
    cli.ok("restore", names[0])
    assert_in_step(lib.path)


def test_restore_without_the_edits_that_led_to_a_sync(cli: Cli) -> None:
    """The backup made just before a `sync` has chat.json and tags.json with the edits by hand already."""
    lib = cli.lib
    before = {name: (lib.path / name).read_bytes() for name in ("chat.json", "tags.json")}
    lib.put(chats=lib.chats[:2])  # one deleted by mistake
    lib.edit_chat(0, title="[VS] a mistake", tags=[])
    lib.edit_tag(RIFT, aliases=["another"])
    cli("sync")
    cli.ok("sync", "--overwrite", re.search(r"--overwrite ([0-9a-f]{4})", cli.out)[1])
    name = backups(cli.ok("restore"))[0]
    out = cli.ok("restore", name)
    assert "have edits by hand that weren't in TagStudio yet (2 chats and 1 tag)" in out
    assert f'restore {name} --without-edits --library' in out
    assert len(lib.chats) == 2  # as the backup says
    out = cli.ok("restore", name, "--without-edits")
    assert "without the edits by hand that this backup had already (2 chats and 1 tag)" in out
    assert {name: (lib.path / name).read_bytes() for name in before} == before
    cli("sync")  # the files aren't in the backup: one has its new name, one is gone
    cli.ok("sync", *(["--overwrite", re.search(r"--overwrite ([0-9a-f]{4})", cli.out)[1]] if "--overwrite" in cli.out else []))
    assert_in_step(lib.path)
    assert {name: (lib.path / name).read_bytes() for name in before} == before
    assert "needs the name of a backup" in cli.refused("restore", "--without-edits")


def test_undoing_a_restore_that_replaced_a_broken_file(cli: Cli) -> None:
    lib = cli.lib
    cli.ok("tag", "24444444", "Code")
    after = [(c["id"], c["tags"]) for c in lib.chats]
    path = lib.path / "chat.json"
    path.write_text(path.read_text("utf-8").replace('"platform": "Claude",', '"platform": "Claude"', 1), encoding="utf-8")
    text = cli.refused("sync", code=chatlib.EXIT_CHECK)
    assert "a comma" in text and "rename the file, then run `init`" in text and "Earlier copies" not in text
    cli.ok("restore", backups(cli.ok("restore"))[0])
    undo = backups(cli.ok("restore"))[0]
    text = cli.refused("restore", undo, code=chatlib.EXIT_CHECK)
    assert "had a mistake when this backup was made" in text and f"restore {undo} --without-edits" in text and "Earlier copies" not in text
    cli.ok("restore", undo, "--without-edits")
    assert [(c["id"], c["tags"]) for c in lib.chats] == after and "nothing to do" in cli.ok("sync")


def test_restore_without_edits_when_there_were_none(cli: Cli) -> None:
    cli.ok("tag", "24444444", "Code")
    name = backups(cli.ok("restore"))[0]
    assert "edits" not in cli.ok("restore", name)
    assert "edits" not in cli.ok("restore", name, "--without-edits")
    assert_in_step(cli.lib.path)


def test_a_backup_without_a_record_of_the_last_write(cli: Cli) -> None:
    before = read_library(cli.lib.path)
    record = cli.lib.path / ".chatlib" / "last-sync.json"
    record.unlink()
    cli.ok("tag", "24444444", "Code")
    name = backups(cli.ok("restore"))[0]
    text = cli.refused("restore", name, "--without-edits", code=chatlib.EXIT_CHECK)
    assert "it has no record of the write before it, so --without-edits isn't possible" in text
    cli.ok("restore", name)
    assert read_library(cli.lib.path) == before and not record.exists()
    cli.ok("sync")
    assert_in_step(cli.lib.path)


def test_a_backup_from_another_tagstudio_version(cli: Cli, scratch: Path) -> None:
    lib = cli.lib
    cli.ok("tag", "24444444", "Code")
    path = chatlib.list_backups(lib.path)[0]
    with zipfile.ZipFile(path) as z:
        z.extractall(scratch / "old")
    con = sqlite3.connect(scratch / "old" / "ts_library.sqlite")
    con.execute("UPDATE versions SET value = 501 WHERE key = 'CURRENT'")
    con.commit()
    con.close()
    chatlib.zip_files(path, sorted((scratch / "old").iterdir()))
    text = cli.refused("restore", path.stem, code=chatlib.EXIT_CHECK)
    assert "made with another version of TagStudio (its database has version 501, the release chatlib uses now has 502)" in text
    assert "No release in compat.json uses that version" in text
    compat = json.loads((lib.real.base / "compat.json").read_text("utf-8"))
    compat["tested"].append(compat_entry("v9.6.0", "9.6.0", 501))
    chatlib.write_json(lib.real.base / "compat.json", compat)
    text = cli.refused("restore", path.stem, code=chatlib.EXIT_CHECK)
    assert "install TagStudio v9.6.0 again" in text and "check --set-active v9.6.0 --library" in text


def test_restore_when_the_database_is_gone(cli: Cli) -> None:
    lib = cli.lib
    cli.ok("tag", "24444444", "Code")
    before = read_library(lib.path)
    cli.ok("tag", "24444444", VS)
    chatlib.library_db_path(lib.path).unlink()
    assert "`restore` goes back to one of chatlib's backups" in cli.refused("sync", code=chatlib.EXIT_CHECK)
    name = backups(cli.ok("restore"))[0]
    assert f"restore {name} --library" in cli.refused("init", code=chatlib.EXIT_CHECK)
    shutil.rmtree(lib.path / ".TagStudio")  # the whole folder
    cli.ok("restore", name)
    assert read_library(lib.path) == before


@pytest.mark.parametrize("tries", [2, 10_000])
def test_a_database_that_cant_be_replaced_for_a_moment_or_at_all(cli: Cli, monkeypatch: pytest.MonkeyPatch, tries: int) -> None:
    """E.g. a virus scanner that looks at the unpacked file. The library must never be left without a database."""
    lib = cli.lib
    before = read_library(lib.path)
    cli.ok("tag", "24444444", "Code")
    after, name, db = read_library(lib.path), backups(cli.ok("restore"))[0], chatlib.library_db_path(lib.path)
    real_replace, held = os.replace, []

    def replace(source, target) -> None:
        if Path(target) == db and "old" not in Path(source).name and len(held) < tries:
            held.append(1)
            raise PermissionError(13, "held by another program", str(source))
        real_replace(source, target)

    monkeypatch.setattr(chatlib, "WAIT_SECONDS", 1.0)
    with monkeypatch.context() as patch:
        patch.setattr(chatlib.os, "replace", replace)
        code = cli("restore", name)
    if tries == 2:
        assert code == chatlib.EXIT_OK and read_library(lib.path) == before
    else:
        assert code == chatlib.EXIT_ERROR and "The database can't be replaced" in cli.err and "Nothing was changed" in cli.err
        assert read_library(lib.path) == after and "nothing to do" in cli.ok("sync")


def test_a_restore_that_cant_finish_says_so(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    lib = cli.lib
    before = read_library(lib.path)
    cli.ok("tag", "24444444", "Code")
    name = backups(cli.ok("restore"))[0]
    monkeypatch.setattr(chatlib, "WAIT_SECONDS", 0.3)
    (lib.path / "chat.json").chmod(stat.S_IREAD)
    try:
        assert cli("restore", name) == chatlib.EXIT_ERROR
        until_now = backups(cli.ok("restore"))[0]
        assert cli("restore", name) == chatlib.EXIT_ERROR
        assert "The restore isn't finished" in cli.err and "run the same command again" in cli.err and "is in the backup 2" in cli.err
        assert until_now.endswith("_restore")
    finally:
        (lib.path / "chat.json").chmod(stat.S_IREAD | stat.S_IWRITE)
    cli.ok("restore", name)
    assert read_library(lib.path) == before and "nothing to do" in cli.ok("sync")


@pytest.mark.parametrize("lost", ["chat.json", ".TagStudio/ts_library.sqlite"])
def test_the_advice_never_names_a_backup_that_cant_be_restored(cli: Cli, lost: str) -> None:
    """A backup made by `restore` when a file was missing is kept, but it's no way back."""
    lib = cli.lib
    cli.ok("tag", "24444444", "Code")
    good = backups(cli.ok("restore"))[0]
    (lib.path / lost).unlink()
    (lib.path / ".chatlib" / "last-sync.json").unlink()
    cli.ok("restore", good)
    incomplete = backups(cli.ok("restore"))[0]
    assert incomplete.endswith("_incomplete") and f"has no {Path(lost).name}" in cli.refused("restore", incomplete, code=chatlib.EXIT_CHECK)
    (lib.path / lost).unlink()
    (lib.path / ".chatlib" / "last-sync.json").unlink()
    assert f"restore {good} --library" in cli.refused("init", code=chatlib.EXIT_CHECK)
    if lost == "chat.json":
        assert f"The newest backup that has both files is {good}" in cli.refused("sync", code=chatlib.EXIT_CHECK)


def test_restore_ends_a_cut_off_write(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    def crash(step: str) -> None:
        if step == "tag chats":
            raise Crash

    before = read_library(cli.lib.path)
    with monkeypatch.context() as patch, pytest.raises(Crash):
        patch.setattr(chatlib, "checkpoint", crash)
        cli("tag", "24444444", "Code")
    cli.ok("restore", backups(cli.ok("restore"))[0])
    assert read_library(cli.lib.path) == before
    assert "nothing to do" in cli.ok("sync")


def test_a_restore_can_be_cut_off_anywhere_and_repeated(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    lib = cli.lib
    before = read_library(lib.path)
    cli.ok("tag", "24444444", "Code")
    name = backups(cli.ok("restore"))[0]
    start = lib.real.root / "start"
    shutil.copytree(lib.path, start)
    points = 0
    while True:
        shutil.rmtree(lib.path)
        shutil.copytree(start, lib.path)
        passed = 0

        def checkpoint(_step: str) -> None:
            nonlocal passed
            if passed == points:
                raise Crash
            passed += 1

        with monkeypatch.context() as patch:
            patch.setattr(chatlib, "checkpoint", checkpoint)
            try:
                assert cli("restore", name) == chatlib.EXIT_OK
                break
            except Crash:
                pass
        cli.ok("restore", name)
        assert read_library(lib.path) == before and "nothing to do" in cli.ok("sync"), points
        points += 1
    assert points >= 8


def test_a_mistake_in_chatlib_is_shown_as_a_message(cli: Cli, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*_args: object) -> None:
        return {}["what"]

    monkeypatch.setattr(chatlib.Planner, "run", broken)
    assert cli("sync") == chatlib.EXIT_ERROR
    assert "chatlib.py sync: an error chatlib didn't expect: KeyError: 'what' (test_commands.py, line" in cli.err
    assert "Traceback" not in cli.err and "`restore` goes back to a backup" in cli.err


# Windows: uses the "py" launcher
@pytest.mark.skipif(shutil.which("py") is None, reason="needs the py launcher")
def test_from_a_real_command_line_with_readable_output(real: Real) -> None:
    shutil.copy(REPO / "chatlib.py", real.base)
    command = ["py", "-3.14", str(real.base / "chatlib.py")]

    def run(*words: str) -> subprocess.CompletedProcess:
        return subprocess.run([*command, *words, "--library", str(real.library)], capture_output=True, timeout=120)

    assert run("newtag", "Caffè 🎮").returncode == 0
    result = run("add", NEW, "[日本語] Caffè 🎮", "--tag", "caffè 🎮")
    assert result.returncode == 0, result.stderr
    assert "chat added: [日本語] Caffè 🎮  [Caffè 🎮]" in result.stdout.decode("utf-8")
    assert run("tag", "nothing", "x").returncode == chatlib.EXIT_USAGE
    assert_in_step(real.library)
