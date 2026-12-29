"""P2 test 4: chatlib.py itself, through a chat's whole life, on the TagStudio release in this Python (2026-12-23).

`chatlib.py test` runs it in a release's own environment, with the other P2 scripts: they show that
TagStudio's functions still work, this one that chatlib as a whole does. No pytest needed. It builds
its own folder scratch\\p2\\p2-scratch-chatlib next to this script and deletes only that folder, and
only if it carries the marker file.
"""

import os
import shutil
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
if os.environ.get("P2_FORCE_STANDIN") == "1":
    sys.modules["PySide6"] = None  # act as if PySide6 were missing, to test the stand-in path (D1)

import chatlib  # noqa: E402

ROOT = HERE / "scratch" / "p2" / "p2-scratch-chatlib"
MARKER = "P2_SCRATCH_LIBRARY.txt"
LIB = ROOT / "library"
LINK = "https://claude.ai/chat/04444444-4444-4444-4444-444444444444"
results: list[tuple[str, bool, str]] = []


def record(name: str, ok: object, detail: str = "") -> None:
    results.append((name, bool(ok), detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{' - ' + detail if detail and not ok else ''}")


# ---------------------------------------------------------------- setup (scratch only)
if ROOT.exists():
    if not (ROOT / MARKER).exists():
        sys.exit(f"Refusing to delete {ROOT}: it has no {MARKER} marker, so it isn't this test's folder.")
    shutil.rmtree(ROOT)
ROOT.mkdir(parents=True)
(ROOT / MARKER).write_text("Scratch folder made by p2_test4.py. Safe to delete.\n")

# which TagStudio is in this Python: its source copy, version and database version
import importlib.metadata  # noqa: E402

distribution = importlib.metadata.distribution("tagstudio")
version = distribution.version
source = Path.from_uri(__import__("json").loads(distribution.read_text("direct_url.json"))["url"])
db_version = chatlib.read_source_versions(source)[1]
tag = source.name
(ROOT / "app" / "_internal" / f"tagstudio-{chatlib.normalize_version(version)}.dist-info").mkdir(parents=True)
chatlib.write_json(ROOT / "settings.json", {
    "format": 1, "library_dir": None, "dev_library_dir": None, "app_install_dir": (ROOT / "app").as_posix(),
    "source_root": source.parent.as_posix(), "venv_root": Path(sys.prefix).parent.as_posix(), "active": tag,
})  # fmt: skip
run = {"os": "test", "date": "2026-01-01", "qt": "real", "p2": "1/1"}
chatlib.write_json(ROOT / "compat.json", {"format": 1, "tested": [{
    "release_tag": tag, "app_version": chatlib.normalize_version(version), "db_version": db_version, "source_dir": tag,
    "result": "ok", "runs": [run],
}]})  # fmt: skip


def do(command: str, edit: object = None, **options: object) -> chatlib.Report:
    if command == "sync":
        return chatlib.run_sync(ROOT, library=LIB, **options)
    return chatlib.run_write(command, edit, ROOT, library=LIB, **options)


def read(sql: str) -> list:
    con = sqlite3.connect(chatlib.library_db_path(LIB))
    rows = con.execute(sql).fetchall()
    con.close()
    return rows


def ok(report: chatlib.Report) -> bool:
    return report.exit_code == 0


# ---------------------------------------------------------------- a chat's life
report = chatlib.run_init(ROOT, library=LIB)
qt = chatlib.load_tagstudio(source, chatlib.normalize_version(version), db_version).qt
print("Qt mode:", "real Qt (PySide6)" if qt == "real" else "stand-in helper (no PySide6)")
record("1 init makes a library", ok(report) and chatlib.read_library_db_version(LIB) == db_version, report.render())
report = do("newtag", chatlib.edit_newtag("Vintage Story", shorthand="VS", category=True))
record("2 newtag", ok(report), report.render())
report = do("newtag", chatlib.edit_newtag("Mods", parents=["vs"], disambiguation="vs", aliases=["Modding"]))
record("2b newtag with a parent, an alias and a disambiguation",
       ok(report) and read("SELECT COUNT(*) FROM tag_parents p JOIN tags t ON t.id = p.child_id WHERE t.name = 'Mods'") == [(1,)], report.render())
report = do("add", chatlib.edit_add(LINK, "[Vintage Story] Caffè 🎮", tags=["Mods (VS)"], fields=["Language=C#"]))
record("3 add makes the file and the entry", ok(report) and (LIB / "chats" / "[Vintage Story] Caffè 🎮__04444444.url").is_file()
       and read("SELECT COUNT(*) FROM entries") == [(1,)] and read("SELECT name, value FROM text_fields") == [("Language", "C#")], report.render())
report = do("tag", chatlib.edit_tag("04444444", ["Vintage Story"]))
record("4 tag", ok(report) and read("SELECT COUNT(*) FROM tag_entries") == [(2,)], report.render())
report = do("untag", chatlib.edit_untag("04444444", ["Vintage Story"]))
record("4b untag", ok(report) and read("SELECT COUNT(*) FROM tag_entries") == [(1,)], report.render())
report = do("field", chatlib.edit_field("04444444", ["Language=Rust", "Note=a\nb"]))
record("5 field", ok(report) and sorted(read("SELECT name, value FROM text_fields")) == [("Language", "Rust"), ("Note", "a\nb")], report.render())
report = do("rename", chatlib.edit_rename("04444444", "[VS] new"))
record("6 rename keeps the entry with its tags and fields", ok(report) and read("SELECT id, path, filename FROM entries") == [(1, "chats/[VS] new__04444444.url", "[VS] new__04444444.url")]
       and read("SELECT COUNT(*) FROM tag_entries") == [(1,)] and len(read("SELECT id FROM text_fields")) == 2, report.render())
report = do("sync")
record("7 sync finds nothing to do", ok(report) and not report.changed, report.render())
files = [LIB / "tags.json", LIB / "chat.json"]
files[0].write_text(files[0].read_text("utf-8").replace('"Modding"', '"Modding", "Changed by hand"'), "utf-8")
report = do("sync")
record("7b an edit in tags.json goes through", ok(report) and ("Changed by hand",) in read("SELECT name FROM tag_aliases"), report.render())

# ---------------------------------------------------------------- an edit made in TagStudio, and TagStudio's own refresh
from tagstudio.core.library.alchemy.library import Library  # noqa: E402
from tagstudio.core.library.sync import LibrarySyncEngine  # noqa: E402

window = Library()
window.open_library(LIB)
engine = LibrarySyncEngine(window)
for steps in (engine.sync_dir(LIB, force_internal_scanner=True), engine.sync_entry_stats(), engine.save_new_entries()):
    for _ in steps:
        pass
record("8 TagStudio's refresh finds nothing to add or relink", (engine.new_file_count, engine.relinked_entries_count, engine.unlinked_entries_count) == (0, 0, 0))
window.remove_tags_from_entries(1, [t.id for t in window.tags])
window.close()
report = do("sync")
record("9 an edit made in TagStudio is asked about, not overwritten", report.exit_code == chatlib.EXIT_CONFLICT and read("SELECT COUNT(*) FROM tag_entries") == [(0,)], report.render())
report = do("sync", overwrite=report.result.split("--overwrite ")[1][:4])
record("9b with its code it is overwritten", ok(report) and read("SELECT COUNT(*) FROM tag_entries") == [(1,)], report.render())
report = do("remove", chatlib.edit_remove("04444444"))
record("10 remove", ok(report) and read("SELECT COUNT(*) FROM entries") == [(0,)] and not list((LIB / "chats").iterdir()), report.render())
backup = sorted((LIB / ".chatlib" / "backups").iterdir())[-1].stem
report = chatlib.run_restore(ROOT, backup, library=LIB)
record("11 restore brings it back", ok(report) and read("SELECT COUNT(*) FROM entries") == [(1,)] and ok(do("sync")) and len(list((LIB / "chats").iterdir())) == 1, report.render())

print()
print(f"{sum(ok for _, ok, _ in results)}/{len(results)} passed")
sys.exit(0 if all(ok for _, ok, _ in results) else 1)
