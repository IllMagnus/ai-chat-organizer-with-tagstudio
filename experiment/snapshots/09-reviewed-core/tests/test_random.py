"""Random edits on both sides, checked against a small model that shares no code with chatlib.

The model knows three flat lists of facts ("this tag is called X", "this chat has that tag", "this
chat's file is there"): as they were after the last sync, as our files want them, and as TagStudio and
the disk have them. chatlib must ask exactly when some fact there is neither the old one nor the wanted one.
"""

import os
import random
import shutil
from pathlib import Path

import pytest

import chatlib
from helpers import Library, Real, assert_in_step, code_of, read_library, snapshot, tagstudio_refresh, unchanged

WORDS = ["Vintage", "Story", "Caffè", "🎮", "Code", "C++", "(old)", "Rust & Go", "100%", "日本語", "it's", "x_y", "AND"]


GONE = "neither a file nor an entry"
ANOTHER_FILE = "an entry, but no file"


def link_in(path: Path) -> str:
    return path.read_bytes().decode().partition("URL=")[2].strip()


def place_of(library: Library, chat: dict, links: set[str], entries: set[str]) -> str:
    """Where a chat's file is now: where chatlib put it, or another file with its link (never a copy: the
    random edits make those only while the original stays)."""
    if (library.path / chat["file"]).exists():
        return chat["file"]
    found = [p.relative_to(library.path).as_posix() for p in library.path.rglob("*.url") if link_in(p) in links]
    if found:
        return found[0]
    return ANOTHER_FILE if chat["file"] in entries else GONE


def facts_there(library: Library, links: dict[str, set[str]] | None = None) -> dict:
    """TagStudio's side, and the disk. links: the links each chat's file may hold (now, and at the last sync)."""
    actual = read_library(library.path)
    numbers = {t["ts_id"] for t in library.tags if t["ts_id"]}
    facts: dict = {}
    for number, tag in actual["tags"].items():
        if number in numbers:
            for key in ("name", "shorthand", "category", "disambiguation"):
                facts["tag", number, key] = tag[key]
            facts["tag", number, "aliases"] = frozenset(tag["aliases"])
            facts["tag", number, "parents"] = frozenset(tag["parents"])
    by_path = {e["path"]: e for e in actual["entries"].values()}
    for chat in library.chats:
        if not chat["file"]:
            continue  # new, not synced yet
        place = place_of(library, chat, {chat["url"], *(links or {}).get(chat["id"], ())}, set(by_path))
        facts["file", chat["id"]] = place
        entry = by_path.get(place) or by_path.get(chat["file"])  # TagStudio may not know yet that it was renamed
        if entry is None:
            facts["no entry", chat["id"]] = True
        else:
            for number in entry["tags"] & numbers:
                facts["link", chat["id"], number] = True
            for name, value in entry["fields"]:
                if not name.startswith("Own "):  # the user's own fields are none of chatlib's business
                    facts["field", chat["id"], name] = value
    return facts


def facts_here(library: Library) -> dict:
    """What tags.json and chat.json want, with TagStudio's numbers."""
    catalog = chatlib.Catalog(library.chats, library.tags)
    number = {form: tag["ts_id"] or form for form, tag in catalog.tag_by_form.items()}
    facts: dict = {}
    for tag in catalog.tags:
        if tag["ts_id"]:
            for key in ("name", "shorthand", "category"):
                facts["tag", tag["ts_id"], key] = tag[key]
            facts["tag", tag["ts_id"], "disambiguation"] = number[tag["disambiguation"]] if tag["disambiguation"] else None
            facts["tag", tag["ts_id"], "aliases"] = frozenset(tag["aliases"])
            facts["tag", tag["ts_id"], "parents"] = frozenset(number[p] for p in tag["parents"])
    for chat in catalog.chats:
        facts["file", chat["id"]] = f"chats/{chatlib.chat_file_name(chat['title'], chat['id'])}"
        for form in chat["tags"]:
            facts["link", chat["id"], number[form]] = True
        for name, value in chat["fields"].items():
            facts["field", chat["id"], name] = value
    return facts


def must_ask(old: dict, here: dict, there: dict, new_chats: set[str]) -> bool:
    # one of the two missing is no edit: it's simply made again, and nothing of the user's gets lost
    alone = {key[1] for key, value in there.items() if key[0] == "file" and value == ANOTHER_FILE}
    no_entry = {key[1] for key in there if key[0] == "no entry"}
    for key in old.keys() | here.keys() | there.keys():
        if key[1] in new_chats or key[0] == "no entry":
            continue
        if key[0] == "file" and key[1] in alone or key[0] in ("link", "field") and key[1] in no_entry:
            continue
        if there.get(key) not in (here.get(key), old.get(key)):
            return True
    return False


def edit_ours(rng: random.Random, library: Library, serial: list[int]) -> set[str]:
    """One random edit in our files that keeps them valid; returns new chats' ids."""
    catalog = chatlib.Catalog(library.chats, library.tags)
    forms = [f for f in catalog.forms if f]
    kind = rng.choice(["alias", "short", "category", "parents", "new tag", "link", "link", "field", "title", "new chat", "url"])
    serial[0] += 1
    n = serial[0]
    tag, chat = rng.choice(catalog.tags), rng.choice(catalog.chats)
    new: set[str] = set()
    if kind == "alias":
        tag["aliases"] = rng.sample([*tag["aliases"], f"alias {n}"], rng.randint(0, len(tag["aliases"]) + 1))
    elif kind == "short":
        tag["shorthand"] = rng.choice([None, f"S{n}"])
    elif kind == "category":
        tag["category"] = not tag["category"]
    elif kind == "parents":
        tag["parents"] = rng.sample(forms, rng.randint(0, min(3, len(forms))))
        tag["disambiguation"] = None
    elif kind == "new tag":
        parents = rng.sample(forms, rng.randint(0, 2))
        catalog.tags.append({**chatlib.TAG_DEFAULTS, "name": f"{rng.choice(WORDS)} {n}", "aliases": [f"a{n}"], "parents": parents,
                             "disambiguation": rng.choice([None, *parents])})  # fmt: skip
    elif kind == "link":
        chat["tags"] = rng.sample(forms, rng.randint(0, min(5, len(forms))))
    elif kind == "field":
        name = rng.choice(["Language", "Date", "Note"])
        if name in chat["fields"] and rng.random() < 0.3:
            del chat["fields"][name]
        else:
            chat["fields"][name] = f"{rng.choice(WORDS)} {n}" + rng.choice(["", "\nmore"])
    elif kind == "title":
        chat["title"] = f"[{rng.choice(WORDS)}] {rng.choice(WORDS)}: {n}?"
    elif kind == "url":
        chat["url"] = f"https://claude.ai/chat/{n}"
    else:
        chat_id = f"{n:08}-4444-4444-4444-444444444444"
        catalog.chats.append({"id": chat_id, "platform": "Claude", "title": f"[{rng.choice(WORDS)}] {n}", "url": f"https://claude.ai/chat/{chat_id}",
                              "file": None, "tags": rng.sample(forms, 2), "fields": {"Language": "C#"}})  # fmt: skip
        new.add(chat_id)
    before = library.tags, library.chats
    # a change of name or shorthand also changes how tags are written elsewhere: do as a careful user would
    after = chatlib.Catalog([], catalog.tags)
    if None in after.forms:
        return set()
    shown = dict(zip(catalog.forms, after.forms))
    for t in catalog.tags:
        t["parents"] = [shown.get(p, p) for p in t["parents"]]
        t["disambiguation"] = shown.get(t["disambiguation"], t["disambiguation"])
    for c in catalog.chats:
        c["tags"] = [shown.get(f, f) for f in c["tags"]]
    if chatlib.Catalog(catalog.chats, catalog.tags).problems():
        library.put(*before)  # e.g. a parent loop: not a valid edit, skip it
        return set()
    library.put(catalog.tags, catalog.chats)
    return new


def edit_theirs(rng: random.Random, library: Library, serial: list[int]) -> None:
    """One random edit as TagStudio's window makes it."""
    from tagstudio.core.library.alchemy.fields import TextField
    from tagstudio.core.library.alchemy.models import Tag, TagAlias

    serial[0] += 1
    n = serial[0]
    actual = read_library(library.path)
    numbers = [t["ts_id"] for t in library.tags if t["ts_id"] in actual["tags"]]  # some may be deleted there
    paths = {e["path"]: i for i, e in actual["entries"].items()}
    entries = [paths[c["file"]] for c in library.chats if c["file"] in paths]
    if not numbers or not entries:
        return
    with library.window() as window:
        tag = window.get_tag(rng.choice(numbers))
        entry = rng.choice(entries)
        kind = rng.choice(["alias", "short", "parent", "own tag", "link", "link", "unlink", "field", "own field", "name", "delete tag", "delete field"])
        if kind == "alias":
            window.update_tag(tag, aliases=[*rng.sample(sorted(tag.aliases, key=lambda a: a.name), len(tag.aliases) // 2), TagAlias(f"there {n}")])
        elif kind == "short":
            tag.shorthand = f"T{n}"
            window.update_tag(tag)
        elif kind == "parent":
            other = rng.choice(numbers)
            if tag.id not in window.get_tag_ids_with_ancestors([other]):
                window.update_tag(tag, parent_ids={*tag.parent_ids, other})
        elif kind == "own tag":
            window.add_tags_to_entries(entry, window.add_tag(Tag(f"Own {n}")).id)
        elif kind == "link":
            window.add_tags_to_entries(entry, rng.choice(numbers))
        elif kind == "unlink":
            window.remove_tags_from_entries(entry, rng.choice(numbers))
        elif kind == "own field":
            window.add_field_to_entries(entry, TextField(name=f"Own {n}", value="x"))
        elif kind == "name":
            tag.name = f"Renamed {n}"
            window.update_tag(tag)
        elif kind == "delete tag":
            if rng.random() < 0.5:  # rarer: every chat with it changes
                window.remove_tag(tag.id)
        elif kind == "delete field":
            fields = [f for f in window.get_entry_full(entry).text_fields if not f.name.startswith("Own ")]
            if fields:
                window.remove_entry_field(rng.choice(fields), [entry])
        else:
            fields = window.get_entry_full(entry).text_fields
            if fields:
                f = rng.choice(fields)
                window.update_text_field(entry, f, f.name, f"there {n}", False)


def edit_files(rng: random.Random, library: Library, serial: list[int]) -> None:
    """One random edit in Explorer, and maybe a look with TagStudio, which follows it (or tries to)."""
    serial[0] += 1
    n = serial[0]
    chat = rng.choice([c for c in library.chats if c["file"]])
    path = library.path / chat["file"]
    if not path.exists():
        return  # it was renamed already
    short = path.stem.rsplit("__", 1)[1]
    copies = [p for p in library.path.rglob("*.url") if p != path and link_in(p) == link_in(path)]
    # with a copy around and the file gone from its place, only the user can say which one is meant
    kind = "copy" if copies else rng.choice(["title", "no id", "move", "move and rename", "copy", "copy", "delete", "delete both"])
    below = library.path / "chats" / rng.choice(["games", "Old stuff"])
    if kind == "title":
        os.rename(path, path.with_name(f"mine {n}__{short}.url"))
    elif kind == "no id":
        os.rename(path, path.with_name(f"mine {n}.url"))
    elif kind in ("move", "move and rename", "copy"):
        below.mkdir(exist_ok=True)
        target = below / (path.name if kind != "move and rename" else f"mine {n}.url")
        if not target.exists():
            (shutil.copy if kind == "copy" else os.rename)(path, target)
    else:
        path.unlink()
        if kind == "delete both":
            entries = [i for i, e in read_library(library.path)["entries"].items() if e["path"] == chat["file"]]
            with library.window() as window:
                window.remove_entries(entries)
    if rng.random() < 0.5:
        tagstudio_refresh(library.path)


def own_things(library: Library) -> tuple:
    """What only exists in TagStudio: tags called "Own ...", and each entry's own tags and fields."""
    actual = read_library(library.path)
    own = {i for i, t in actual["tags"].items() if t["name"].startswith("Own ")}
    return (
        sorted(actual["tags"][i]["name"] for i in own),
        {i: (sorted(e["tags"] & own), sorted(f for f in e["fields"] if f[0].startswith("Own "))) for i, e in actual["entries"].items()},
    )


def assert_own_things_stayed(before: tuple, now: tuple, where: object) -> None:
    """Nothing of the user's own is gone, doubled or on another chat. Only when TagStudio had made a second
    entry for a renamed file may an entry be gone: then its things moved into the chat's other entry."""
    assert now[0] == before[0], where
    if before[1].keys() <= now[1].keys():
        assert {i: now[1][i] for i in before[1]} == before[1], where
        return
    for i, (tags, fields) in before[1].items():
        homes = [now[1][i]] if i in now[1] else list(now[1].values())
        assert any(set(tags) <= set(t) and all(f in fs for f in fields) for t, fs in homes), (where, i)
    assert sorted(f for _t, fs in before[1].values() for f in fs) == sorted(f for _t, fs in now[1].values() for f in fs), where


def left_over(library: Library) -> tuple[str, ...]:
    """Tags the user renamed there, when chatlib made them again under their old name: his own now."""
    managed = {t["ts_id"] for t in library.tags}
    return tuple(t["name"] for i, t in read_library(library.path)["tags"].items() if i not in managed and t["name"].startswith("Renamed "))


class Crash(BaseException):
    pass


def play(library: Library, seed: int, rounds: int, monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    rng, serial = random.Random(seed), [100]
    seen = {"asked": 0, "went through": 0, "crashed": 0}
    old = facts_there(library)
    for _ in range(rounds):
        new: set[str] = set()
        links = {c["id"]: {c["url"]} for c in library.chats}
        for _ in range(rng.randint(0, 4)):
            new |= edit_ours(rng, library, serial)
        for _ in range(rng.choice([0, 0, 1, 1, 2])):
            edit_theirs(rng, library, serial)
        for _ in range(rng.choice([0, 0, 0, 1, 2])):
            edit_files(rng, library, serial)
        expected = must_ask(old, facts_here(library), facts_there(library, links), new)
        mine = own_things(library)
        before = snapshot(library.path)
        dry = library.sync(dry_run=True)
        unchanged(before, library.path)
        assert (dry.exit_code == chatlib.EXIT_CONFLICT) == expected, f"seed {seed}: {dry.render()}"
        code = None
        if expected:
            seen["asked"] += 1
            report = library.sync()
            unchanged(before, library.path)
            code = code_of(report)
        else:
            seen["went through"] += 1
        if rng.random() < 0.4:  # cut off somewhere in the middle
            stop_at, points = rng.randint(2, 12), 0

            def checkpoint(_step: str) -> None:
                nonlocal points
                points += 1
                if points == stop_at:
                    raise Crash

            with monkeypatch.context() as patch:
                patch.setattr(chatlib, "checkpoint", checkpoint)
                try:
                    library.sync(overwrite=code)
                except Crash:
                    seen["crashed"] += 1
            if (library.path / ".chatlib" / "unfinished.json").exists() or library.sync(dry_run=True).exit_code == chatlib.EXIT_OK:
                code = None  # what was agreed is saved
            elif code:
                code = code_of(library.sync())  # cut off before that, but after the backup: chatlib rightly asks again
        report = library.sync(overwrite=code)
        assert report.exit_code == chatlib.EXIT_OK, f"seed {seed}: {report.render()}"
        assert_in_step(library.path, own_tags=(*mine[0], *left_over(library)))
        assert_own_things_stayed(mine, own_things(library), f"seed {seed}")
        assert library.sync().result.startswith("nothing to do")
        old = facts_there(library)
    return seen


@pytest.mark.parametrize("seed", range(12))
def test_random_edits_on_both_sides(real: Real, lib: Library, seed: int, monkeypatch: pytest.MonkeyPatch) -> None:
    play(lib, seed, 5, monkeypatch)


# --------------------------------------------------------------------------- random commands in between


def random_command(rng: random.Random, library: Library, serial: list[int]) -> tuple[str, object, set, str | None]:
    """(command, its edit, the keys of the facts it's about, the new chat's id)."""
    catalog = chatlib.Catalog(library.chats, library.tags)
    forms = [f for f in catalog.forms if f]
    serial[0] += 1
    n = serial[0]
    chat = rng.choice(catalog.chats)
    known = {("link", chat["id"], catalog.tag_by_form[f]["ts_id"]) for f in forms}
    kind = rng.choice(["tag", "tag", "untag", "rename", "field", "field", "newtag", "add"])
    if kind == "tag":
        names = rng.sample(forms, 2)
        return kind, chatlib.edit_tag(chat["id"], names), {("link", chat["id"], catalog.tag_by_form[f]["ts_id"]) for f in names}, None
    if kind == "untag":
        names = rng.sample(chat["tags"] or forms, 1)
        return kind, chatlib.edit_untag(chat["id"], names), {("link", chat["id"], catalog.tag_by_form[f]["ts_id"]) for f in names}, None
    if kind == "rename":
        return kind, chatlib.edit_rename(chat["id"], f"[{rng.choice(WORDS)}] renamed: {n}?"), {("file", chat["id"])}, None
    if kind == "field":
        name = rng.choice(["Language", "Date", "Note"])
        return kind, chatlib.edit_field(chat["id"], [f"{name}=by command {n}"]), {("field", chat["id"], name)}, None
    if kind == "newtag":
        return kind, chatlib.edit_newtag(f"Command {n}", parents=rng.sample(forms, 1), aliases=[f"c{n}"]), set(), None
    chat_id = f"{n:08}-4444-4444-4444-444444444444"
    edit = chatlib.edit_add(f"https://claude.ai/chat/{chat_id}", f"[Added] {n}", tags=rng.sample(forms, 2), fields=["Language=C#"])
    assert known is not None
    return kind, edit, set(), chat_id


@pytest.mark.parametrize("seed", range(100, 112))
def test_random_commands_between_edits_on_both_sides(real: Real, lib: Library, seed: int) -> None:
    """A command changes only what it's about; edits made in TagStudio elsewhere survive it, and the
    next sync still asks about exactly those."""
    rng, serial = random.Random(seed), [500]
    old = facts_there(lib)
    for _ in range(9):
        if rng.random() < 0.5:
            edit_theirs(rng, lib, serial)
        command, edit, about, new_chat = random_command(rng, lib, serial)
        there, mine, before = facts_there(lib), own_things(lib), snapshot(lib.path)
        numbers = {t["ts_id"] for t in lib.tags}
        report = chatlib.run_write(command, edit, lib.real.base, library=lib.path)
        here, now = facts_here(lib), facts_there(lib)
        where = f"seed {seed}, {command}: {report.render()}"
        if report.exit_code == chatlib.EXIT_CONFLICT:  # what it's about was changed in TagStudio, or a tag it needs is gone
            gone = any(k[0] == "tag" and k[2] == "name" and there.get(k) != old[k] for k in old)
            assert any(there.get(k) not in (old.get(k), None) for k in about) or command == "field" or gone, where
            unchanged(before, lib.path)
            continue
        assert report.exit_code == chatlib.EXIT_OK, where
        fresh = {t["ts_id"] for t in lib.tags} - numbers  # tags made by this command
        for key in there.keys() | now.keys() | here.keys():
            if key[1] == new_chat or key[1] in fresh or (key[0] == "link" and key[2] in fresh):
                assert now.get(key) == here.get(key), (where, key)
                old[key] = here.get(key)
            elif key in about:
                assert now.get(key) == here.get(key), (where, key)
                old[key] = here.get(key)
            else:
                assert now.get(key) == there.get(key), (where, key)  # untouched, also if it differs from our files
        assert_own_things_stayed(mine, own_things(lib), where)
    expected = must_ask(old, facts_here(lib), facts_there(lib), set())
    report = lib.sync()
    assert (report.exit_code == chatlib.EXIT_CONFLICT) == expected, f"seed {seed}: {report.render()}"
    if expected:
        report = lib.sync(overwrite=code_of(report))
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert_in_step(lib.path, own_tags=(*own_things(lib)[0], *left_over(lib)))
