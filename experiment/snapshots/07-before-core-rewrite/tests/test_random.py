"""Random edits on both sides, checked against a small model that shares no code with chatlib.

The model knows three flat lists of facts ("this tag is called X", "this chat has that tag"): as they
were after the last sync, as our files want them, and as TagStudio has them. chatlib must ask exactly
when some fact in TagStudio is neither the old one nor the wanted one.
"""

import random

import pytest

import chatlib
from helpers import Library, Real, assert_in_step, code_of, read_library, snapshot, unchanged

WORDS = ["Vintage", "Story", "Caffè", "🎮", "Code", "C++", "(old)", "Rust & Go", "100%", "日本語", "it's", "x_y", "AND"]


def facts_there(library: Library) -> dict:
    """TagStudio's side."""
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
        entry = by_path.get(chat["file"])
        if entry:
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
        for form in chat["tags"]:
            facts["link", chat["id"], number[form]] = True
        for name, value in chat["fields"].items():
            facts["field", chat["id"], name] = value
    return facts


def must_ask(old: dict, here: dict, there: dict, new_chats: set[str]) -> bool:
    for key in old.keys() | here.keys() | there.keys():
        if key[1] in new_chats:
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
    numbers = [t["ts_id"] for t in library.tags if t["ts_id"]]
    paths = {e["path"]: i for i, e in read_library(library.path)["entries"].items()}
    entries = [paths[c["file"]] for c in library.chats if c["file"] in paths]
    with library.window() as window:
        tag = window.get_tag(rng.choice(numbers))
        entry = rng.choice(entries)
        kind = rng.choice(["alias", "short", "parent", "own tag", "link", "link", "unlink", "field", "own field"])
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
        else:
            fields = window.get_entry_full(entry).text_fields
            if fields:
                f = rng.choice(fields)
                window.update_text_field(entry, f, f.name, f"there {n}", False)


def own_things(library: Library) -> tuple:
    """What only exists in TagStudio: tags called "Own ...", who has them, and fields called "Own ..."."""
    actual = read_library(library.path)
    own = {i for i, t in actual["tags"].items() if t["name"].startswith("Own ")}
    return (
        sorted(actual["tags"][i]["name"] for i in own),
        {i: (sorted(e["tags"] & own), sorted(f for f in e["fields"] if f[0].startswith("Own "))) for i, e in actual["entries"].items()},
    )


class Crash(BaseException):
    pass


def play(library: Library, seed: int, rounds: int, monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    rng, serial = random.Random(seed), [100]
    seen = {"asked": 0, "went through": 0, "crashed": 0}
    old = facts_there(library)
    for _ in range(rounds):
        new: set[str] = set()
        for _ in range(rng.randint(0, 4)):
            new |= edit_ours(rng, library, serial)
        for _ in range(rng.choice([0, 0, 1, 1, 2])):
            edit_theirs(rng, library, serial)
        expected = must_ask(old, facts_here(library), facts_there(library), new)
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
                code = None  # what was agreed is saved; cut off before that, chatlib rightly asks again
        report = library.sync(overwrite=code)
        assert report.exit_code == chatlib.EXIT_OK, f"seed {seed}: {report.render()}"
        assert_in_step(library.path, own_tags=tuple(mine[0]))
        now = own_things(library)
        assert now[0] == mine[0] and {i: now[1][i] for i in mine[1]} == mine[1], f"seed {seed}: something of the user's own changed"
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
        return kind, chatlib.edit_rename(chat["id"], f"[{rng.choice(WORDS)}] renamed: {n}?"), set(), None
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
        report = chatlib.run_write(command, edit, lib.real.base, library=lib.path)
        here, now = facts_here(lib), facts_there(lib)
        where = f"seed {seed}, {command}: {report.render()}"
        if report.exit_code == chatlib.EXIT_CONFLICT:  # what it's about was changed in TagStudio
            assert any(there.get(k) not in (old.get(k), None) for k in about) or command == "field", where
            unchanged(before, lib.path)
            continue
        assert report.exit_code == chatlib.EXIT_OK, where
        fresh = {t["ts_id"] for t in lib.tags} - {k[1] for k in there if k[0] == "tag"}  # tags made by this command
        for key in there.keys() | now.keys() | here.keys():
            if key[1] == new_chat or key[1] in fresh or (key[0] == "link" and key[2] in fresh):
                assert now.get(key) == here.get(key), (where, key)
                old[key] = here.get(key)
            elif key in about:
                assert now.get(key) == here.get(key), (where, key)
                old[key] = here.get(key)
            else:
                assert now.get(key) == there.get(key), (where, key)  # untouched, also if it differs from our files
        after = own_things(lib)
        assert after[0] == mine[0] and {i: after[1][i] for i in mine[1]} == mine[1], where
    expected = must_ask(old, facts_here(lib), facts_there(lib), set())
    report = lib.sync()
    assert (report.exit_code == chatlib.EXIT_CONFLICT) == expected, f"seed {seed}: {report.render()}"
    if expected:
        report = lib.sync(overwrite=code_of(report))
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert_in_step(lib.path, own_tags=tuple(own_things(lib)[0]))
