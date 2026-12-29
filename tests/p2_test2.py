"""P2 test 2: TagStudio refresh (sync), auto-relink, and DB version behaviour on open.

Chat ID 2026-12-12 16:46. Written for TagStudio v9.7.0-pr1 (app 9.7.0rc1, DB_VERSION 502).
Run p2_test.py first: this script copies its "p2-scratch-library" into new scratch folders
("p2-scratch-T1", ...) next to it, in scratch\\p2\\, and only ever deletes folders that carry the
scratch marker file. Same setup and Python 3.14 environment as p2_test.py.
"""

import os
import shutil
import sqlite3
import sys
import types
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
from tagstudio.core.library.alchemy.constants import DB_VERSION  # noqa: E402
from tagstudio.core.library.sync import LibrarySyncEngine  # noqa: E402

BASE = Path(__file__).resolve().parent / "scratch" / "p2"
SRC = BASE / "p2-scratch-library"
MARKER = "P2_SCRATCH_LIBRARY.txt"
results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{' - ' + detail if detail else ''}")


def fresh_copy(name: str) -> Path:
    dst = BASE / f"p2-scratch-{name}"
    if dst.exists():
        if not (dst / MARKER).exists():
            sys.exit(f"Refusing to delete {dst}: no {MARKER} marker.")
        shutil.rmtree(dst)
    shutil.copytree(SRC, dst)
    return dst


def refresh(lib: Library, lib_dir: Path) -> LibrarySyncEngine:
    """What TagStudio's 'Refresh' does: scan, re-stat known files, relink, add new files."""
    eng = LibrarySyncEngine(lib)
    for _ in eng.sync_dir(lib_dir, force_internal_scanner=True):
        pass
    for _ in eng.sync_entry_stats():
        pass
    for _ in eng.save_new_entries():
        pass
    return eng


def set_db_version(lib_dir: Path, value: int) -> None:
    con = sqlite3.connect(lib_dir / ".TagStudio" / "ts_library.sqlite")
    con.execute("UPDATE versions SET value=? WHERE key='CURRENT'", (value,))
    con.commit()
    con.close()


if not (SRC / MARKER).exists():
    sys.exit("Run p2_test.py first (no scratch library found).")
print(f"Qt mode: {QT_MODE}")

# ---------------------------------------------------------------- T1: refresh after chatlib writes
d = fresh_copy("T1")
(d / "chat.json").write_text("[]")
(d / "chatlib.py").write_text("# script\n")
(d / "tag-conventions.md").write_text("# rules\n")
(d / ".TagStudio" / ".ts_ignore").write_text("")  # user's libraries have an empty ignore list
lib = Library()
lib.open_library(d)
before = lib.entries_count
eng = refresh(lib, d)
paths = [str(e.path) for e in lib.all_entries()]
dupes = {p for p in paths if paths.count(p) > 1}
record("T1 refresh keeps chatlib's entries: no duplicates, nothing unlinked",
       not dupes and eng.unlinked_entries_count == 0,
       f"entries {before} -> {lib.entries_count}; unlinked={eng.unlinked_entries_count}; dupes={dupes or 'none'}")
record("T1b with an empty .ts_ignore, which non-.url files got indexed", True,
       ", ".join(sorted(p for p in paths if not p.endswith(".url"))) or "none")
lib.close()

# ---------------------------------------------------------------- T2: rename without chatlib, then refresh
d = fresh_copy("T2")
chats = d / "chats"
old = next(p for p in chats.iterdir() if "Outbreak" in p.name)
new = chats / old.name.replace("Outbreak worldbuilding", "Outbreak worldbuilding v2")
old.rename(new)
lib = Library()
lib.open_library(d)
eid = lib.get_entry_id_from_path(Path("chats") / old.name)
eng = refresh(lib, d)
e = lib.get_entry_full(eid)
record("T2 one plain rename is auto-relinked on refresh, tags kept",
       e is not None and e.path.name == new.name and len(e.tags) == 1,
       f"relinked={eng.relinked_entries_count} unlinked={eng.unlinked_entries_count}")
lib.close()

# T2b: two .url files with the same size AND the same modified time, both renamed -> ambiguous.
# All claude.ai .url files are the same size, so only the modified time tells them apart.
d = fresh_copy("T2b")
chats = d / "chats"
a = next(p for p in chats.iterdir() if "Italian" in p.name)
b = next(p for p in chats.iterdir() if "Organizing" in p.name)
same_time = a.stat().st_mtime
os.utime(b, (same_time, same_time))
lib = Library()
lib.open_library(d)
ida = lib.get_entry_id_from_path(Path("chats") / a.name)
idb = lib.get_entry_id_from_path(Path("chats") / b.name)
refresh(lib, d)  # stores the now-equal stats
a.rename(chats / a.name.replace("Italian", "IT"))
b.rename(chats / b.name.replace("Organizing", "Sorting"))
eng = refresh(lib, d)
ea, eb = lib.get_entry_full(ida), lib.get_entry_full(idb)
relinked = sum(1 for x in (ea, eb) if x is not None and (d / x.path).exists())
record("T2b two renames with identical size + time are NOT auto-relinked (ambiguous)", relinked == 0,
       f"relinked={eng.relinked_entries_count} unlinked={eng.unlinked_entries_count} "
       "-> chatlib.py rename is the reliable route (decision II1)")
lib.close()

# ---------------------------------------------------------------- T3: DB version scenarios on open
for label, value, expect in [
    ("older (501): migrates up + backup", DB_VERSION - 1, "migrate"),
    ("same (502): opens", DB_VERSION, "open"),
    ("newer minor (503): opens anyway, no warning", DB_VERSION + 1, "open"),
    ("newer major (602): refused", DB_VERSION + 100, "refuse"),
]:
    d = fresh_copy(f"T3-{value}")
    shutil.rmtree(d / ".TagStudio" / "backups", ignore_errors=True)
    set_db_version(d, value)
    needs = Library.needs_migration(d)
    lib = Library()
    try:
        res = lib.open_library(d)
        ok_open, err = res.success, res.error_description or ""
    except Exception as ex:  # noqa: BLE001
        ok_open, err = False, f"{type(ex).__name__}: {ex}"
    bdir = d / ".TagStudio" / "backups"
    backups = list(bdir.glob("*.sqlite")) if bdir.exists() else []
    con = sqlite3.connect(d / ".TagStudio" / "ts_library.sqlite")
    now = dict(con.execute("SELECT key, value FROM versions").fetchall())["CURRENT"]
    con.close()
    got = "refuse" if not ok_open else ("migrate" if now != value else "open")
    record(f"T3 DB {label}", got == expect,
           f"needs_migration={needs} opened={ok_open} version {value}->{now} backups={len(backups)} {err[:70]}")
    try:
        lib.close()
    except Exception:  # noqa: BLE001
        pass

print()
print(f"{sum(ok for _, ok, _ in results)}/{len(results)} passed")
