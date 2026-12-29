"""P2 test 3: the TagStudio calls chatlib.py adds to the ones in p2_test.py (2026-12-23).

Written for TagStudio v9.7.0-pr1 (app 9.7.0rc1, DB_VERSION 502). Standalone like p2_test.py and p2_test2.py:
no chatlib, no pytest; it builds its own folder scratch\\p2\\p2-scratch-calls next to this script and
deletes only that folder, and only if it carries the marker file. Setup and how to run: p2_test.py.

chatlib.py depends on every behaviour checked here, so a new TagStudio release counts as tested
only when all four scripts pass (`chatlib.py test`).
"""

import os
import shutil
import sqlite3
import sys
import types
from datetime import datetime as dt
from pathlib import Path


# --- D1 "both": use real Qt if installed, else a stand-in for the one Qt helper -------------
def _remove_mnemonic_marker(label: str) -> str:
    """Copy of tagstudio.qt.helpers.mnemonics.remove_mnemonic_marker (v9.7.0-pr1)."""
    result, skip = "", False
    for i, ch in enumerate(label):
        if skip:
            skip = False
            continue
        if ch == "&":
            if i + 1 < len(label) and label[i + 1] == "&":
                result += "&&"
                skip = True
            continue
        result += ch
    return result


try:
    # P2_FORCE_STANDIN=1: act as if PySide6 were missing, to test the stand-in path.
    if os.environ.get("P2_FORCE_STANDIN") == "1":
        raise ImportError("P2_FORCE_STANDIN=1")
    import PySide6.QtGui  # noqa: F401
    import PySide6.QtWidgets  # noqa: F401

    QT_MODE = "real Qt (PySide6)"
except Exception:  # noqa: BLE001 - missing or broken Qt
    _stub = types.ModuleType("tagstudio.qt.helpers.mnemonics")
    _stub.remove_mnemonic_marker = _remove_mnemonic_marker
    sys.modules["tagstudio.qt.helpers.mnemonics"] = _stub
    QT_MODE = "stand-in helper (no PySide6)"

# NOTE: library must be imported first (it loads the models before constants builds templates)
from tagstudio.core.library.alchemy.library import Library  # noqa: E402, I001
from sqlalchemy import event, update  # noqa: E402
from sqlalchemy.exc import OperationalError  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402
from tagstudio.core.library.alchemy.enums import BrowsingState, SortingModeEnum  # noqa: E402
from tagstudio.core.library.alchemy.fields import TextField  # noqa: E402
from tagstudio.core.library.alchemy.models import Entry, Tag, TagAlias  # noqa: E402
from tagstudio.core.library.sync import LibrarySyncEngine  # noqa: E402
from tagstudio.core.utils.stat import get_date_created, get_date_modified, get_file_size  # noqa: E402

LIB = Path(__file__).resolve().parent / "scratch" / "p2" / "p2-scratch-calls"
MARKER = "P2_SCRATCH_LIBRARY.txt"
results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{' - ' + detail if detail else ''}")


def new_file(name: str) -> Path:
    rel = Path("chats") / name
    (LIB / rel).write_bytes(f"[InternetShortcut]\r\nURL=https://claude.ai/chat/{name}\r\n".encode())
    return rel


def new_entry(rel: Path, fields: list = (), tags: set = frozenset()) -> Entry:
    st = (LIB / rel).stat()
    entry = Entry(
        path=rel,
        fields=list(fields),
        date_created=get_date_created(st),
        date_modified=get_date_modified(st),
        file_size=get_file_size(st),
        date_added=dt.now(),
    )
    entry.tags = set(tags)
    return entry


def refresh(library: Library) -> LibrarySyncEngine:
    engine = LibrarySyncEngine(library)
    for steps in (engine.sync_dir(LIB, force_internal_scanner=True), engine.sync_entry_stats(), engine.save_new_entries()):
        for _ in steps:
            pass
    return engine


# ---------------------------------------------------------------- setup (scratch only)
if LIB.exists():
    if not (LIB / MARKER).exists():
        sys.exit(f"Refusing to delete {LIB}: it has no {MARKER} marker, so it isn't this test's folder.")
    shutil.rmtree(LIB)
(LIB / "chats").mkdir(parents=True)
(LIB / MARKER).write_text("Scratch library made by p2_test3.py. Safe to delete.\n")
print(f"Qt mode: {QT_MODE}")
lib = Library()
lib.open_library(LIB)

# ---------------------------------------------------------------- 1. reading every tag
top = lib.add_tag(Tag(name="Top", shorthand="T", is_category=True)).id
a = lib.add_tag(Tag(name="A", disambiguation_id=top), parent_ids={top}, aliases=[TagAlias("a1"), TagAlias("a2")]).id
b = lib.add_tag(Tag(name="B"), parent_ids={top}).id
every = lib.search_tags("")
cached = lib.get_cached_tag(a)
record("1 search_tags('') lists every tag", {top, a, b} <= set(every) and len(every) == 6, f"{sorted(every)}")
record("1b get_cached_tag has everything chatlib compares",
       (cached.name, cached.shorthand, set(cached.aliases), cached.parent_ids, cached.disambiguation_id, cached.is_category)
       == ("A", None, {"a1", "a2"}, (top,), top, False), f"{cached}")

# ---------------------------------------------------------------- 2. entries complete in one call
tags = {t.id: t for t in lib.tags}  # all from one read
ids = lib.add_entries([
    new_entry(new_file(f"c{n}.url"), [TextField(name="F", value=f"v{n}"), TextField(name="N", value="x\ny", is_multiline=True)],
              {tags[a], tags[b]} if n % 2 else {tags[top]})
    for n in range(4)
])  # fmt: skip
full = {e.id: e for e in lib.get_entries_full(ids)}
record("2 add_entries stores tags and fields with the entry", len(ids) == 4 and all(
    {t.id for t in full[i].tags} == ({a, b} if n % 2 else {top}) and {f.name: f.value for f in full[i].text_fields} == {"F": f"v{n}", "N": "x\ny"}
    for n, i in enumerate(ids)))
record("2b the tags themselves weren't changed", set(lib.get_cached_tag(a).aliases) == {"a1", "a2"} and lib.get_cached_tag(b).parent_ids == (top,))
count = lib.entries_count
refused = lib.add_entries([new_entry(Path("chats/c0.url")), new_entry(new_file("c9.url"))])
record("2c one known path refuses the whole call", refused == [] and lib.entries_count == count, f"returned {refused}")
(LIB / "chats/c9.url").unlink()

# ---------------------------------------------------------------- 3. changing a tag
tag = lib.get_tag(a)
tag.color_namespace, tag.color_slug, tag.is_hidden = "tagstudio-standard", "red", True
lib.update_tag(tag, exclusion_ids={top})
tag = lib.get_tag(a)
old = {x.name: x for x in tag.aliases}
tag.name, tag.shorthand, tag.is_category = "A2", "AA", True
lib.update_tag(tag, parent_ids={top, b}, aliases=[old["a1"], TagAlias("a3", tag_id=a)])
now = lib.get_tag(a)
record("3 update_tag changes name, shorthand, category, parents",
       (now.name, now.shorthand, now.is_category, set(now.parent_ids), now.disambiguation_id) == ("A2", "AA", True, {top, b}, top))
record("3b aliases: kept with their old object, dropped, added", set(now.alias_strings) == {"a1", "a3"}, f"{now.alias_strings}")
record("3c colour, hidden flag and category exclusions stay",
       (now.color_slug, now.is_hidden, now.exclusion_ids) == ("red", True, [top]))
tag = lib.get_tag(a)
tag.is_hidden, tag.disambiguation_id = False, b
lib.update_tag(tag)
now = lib.get_tag(a)
record("3d without parents and aliases given, those stay", set(now.parent_ids) == {top, b} and len(now.aliases) == 2
       and now.disambiguation_id == b and lib.tag_display_name(now) == "A2 (B)")

# ---------------------------------------------------------------- 4. fields
entry = next(iter(lib.get_entries_full([ids[0]])))
field = next(f for f in entry.text_fields if f.name == "F")
lib.update_text_field(ids[0], field, "F", "changed\ntext", True)
again = next(iter(lib.get_entries_full([ids[0]])))
record("4 update_text_field changes a field in place",
       [(f.id, f.value, f.is_multiline) for f in again.text_fields if f.name == "F"] == [(field.id, "changed\ntext", True)])
lib.remove_entry_field(next(f for f in again.text_fields if f.name == "N"), [ids[0]])
left = {i: [f.name for f in e.text_fields] for i, e in ((e.id, e) for e in lib.get_entries_full(ids))}
record("4b remove_entry_field removes only that field", left[ids[0]] == ["F"] and all(len(left[i]) == 2 for i in ids[1:]), f"{left}")

# ---------------------------------------------------------------- 5. renaming: path and file name column
os.replace(LIB / "chats/c0.url", LIB / "chats/zz caffè.url")
new_path = Path("chats/zz caffè.url")
moved = lib.update_entry_path(ids[0], new_path)
fresh = Entry(path=new_path, fields=[])
with Session(lib.engine) as session:
    session.execute(update(Entry).where(Entry.id == ids[0]).values(filename=fresh.filename, suffix=fresh.suffix))
    session.commit()
order = lib.search_library(BrowsingState(ascending=True, sorting_mode=SortingModeEnum.FILE_NAME), page_size=None).ids
record("5 after a rename, sorting by file name uses the new name", moved and order[-1] == ids[0], f"{order}")
record("5b update_entry_path refuses a path another entry has", lib.update_entry_path(ids[1], Path("chats/c2.url")) is False
       and lib.get_entry(ids[1]).path == Path("chats/c1.url"))
record("5c paths are found again with accents in either spelling", lib.get_entry_id_from_path(new_path) == ids[0])

# ---------------------------------------------------------------- 6. merging and removing
double = lib.add_entries([new_entry(new_file("double.url"), [TextField(name="X", value="1")], {lib.get_tag(b)})])[0]
merged = lib.merge_entries(lib.get_entry_full(double), lib.get_entry_full(ids[2]))
entry = next(iter(lib.get_entries_full([ids[2]])))
record("6 merge_entries moves tags and fields and removes the first entry", merged and lib.get_entry(double) is None
       and {t.id for t in entry.tags} == {top, b} and {f.name for f in entry.text_fields} == {"F", "N", "X"})
(LIB / "chats/double.url").unlink()
lib.remove_entries([ids[3]])
(LIB / "chats/c3.url").unlink()
record("6b remove_entries removes only those", {e.id for e in lib.all_entries()} == set(ids[:3]))
next_id = lib.add_entries([new_entry(new_file("next.url"))])[0]
lib.remove_tag(b)
next_tag = lib.add_tag(Tag(name="Next")).id
record("6c numbers of removed entries and tags aren't used again", next_id > double and next_tag > b, f"{next_id}, {next_tag}")

# ---------------------------------------------------------------- 7. file dates, refresh, the ignore line
(LIB / "chats/next.url").write_text("longer content than before", encoding="utf-8")
lib.refresh_entries_stats([(next_id, "chats/next.url")])
record("7 refresh_entries_stats stores the new size", lib.get_entry(next_id).file_size == (LIB / "chats/next.url").stat().st_size)
lib.close()
ignore = LIB / ".TagStudio" / ".ts_ignore"
ignore.write_text("# comment\n.chatlib\n" + MARKER + "\n", encoding="utf-8")
(LIB / ".chatlib" / "backups").mkdir(parents=True)
(LIB / ".chatlib" / "backups" / "copy.url").write_text("x")
lib = Library()
lib.open_library(LIB)
engine = refresh(lib)
record("7b a refresh finds nothing to add, relink or miss, and skips .chatlib",
       (engine.new_file_count, engine.relinked_entries_count, engine.unlinked_entries_count) == (0, 0, 0), f"{engine.new_paths}")

# ---------------------------------------------------------------- 8. waiting for another program
event.listen(lib.engine, "connect", lambda con, _record: con.execute("PRAGMA busy_timeout = 200"))
lib.engine.dispose()
other = sqlite3.connect(LIB / ".TagStudio" / "ts_library.sqlite", isolation_level=None)
other.execute("BEGIN IMMEDIATE")
started = dt.now()
try:
    lib.add_tag(Tag(name="Blocked"))
    message = "no error"
except OperationalError as e:
    message = str(e.orig)
waited = (dt.now() - started).total_seconds()
other.close()
record("8 a busy database gives 'database is locked' after our own waiting time", "locked" in message and waited < 5, f"{message}, {waited:.1f} s")
record("8b nothing was half written, and it works afterwards", not lib.get_tag_ids_by_name("Blocked") and lib.add_tag(Tag(name="Blocked")) is not None)
lib.close()

print()
print(f"{sum(ok for _, ok, _ in results)}/{len(results)} passed")
sys.exit(0 if all(ok for _, ok, _ in results) else 1)
