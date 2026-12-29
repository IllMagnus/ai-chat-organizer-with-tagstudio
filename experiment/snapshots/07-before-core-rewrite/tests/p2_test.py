"""P2 test 1: exercise TagStudio's own core functions (decision A3) on a scratch library.

Chat ID 2026-12-12 16:46. Written for TagStudio v9.7.0-pr1 (app 9.7.0rc1, DB_VERSION 502).
This is a throwaway test, not chatlib.py. It never touches a real library: it builds
its own folder scratch\\p2\\p2-scratch-library next to this script and deletes only that folder,
and only if the folder carries the marker file this script creates.

How to run (Python 3.14, matching the installed TagStudio), from the project root
(the folder that holds tests\\ and tagstudio-src\\; full steps in README.md). Windows: these
commands use the py launcher and \\ paths; on Linux use python3.14 and / paths:
    py -3.14 -m venv .venvs\\v9.7.0-pr1
    .venvs\\v9.7.0-pr1\\Scripts\\activate    (Windows)   /   source .venvs/v9.7.0-pr1/bin/activate
    pip install -r requirements.txt
    pip install --no-deps -e tagstudio-src\\v9.7.0-pr1
    python tests\\p2_test.py
PySide6 is optional (decision D1 "both"): without it the script uses a stand-in helper.
To test the stand-in while PySide6 is installed, set P2_FORCE_STANDIN=1 first.

Then run tests\\p2_test2.py (it copies this script's scratch library) and tests\\p2_test3.py.
"""

import os
import shutil
import sqlite3
import sys
import types
from datetime import datetime as dt
from pathlib import Path


# --- D1 "both": use real Qt if installed, else a stand-in for the one Qt helper -------------
# The core imports Qt only through: library -> migrations -> i18n/translations
# -> qt/helpers/mnemonics (PySide6), for a helper that strips '&' from menu labels.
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
from tagstudio.core.library.alchemy.enums import BrowsingState  # noqa: E402
from tagstudio.core.library.alchemy.fields import TextField  # noqa: E402
from tagstudio.core.library.alchemy.models import Entry, Tag, TagAlias  # noqa: E402
from tagstudio.core.utils.stat import get_date_created, get_date_modified, get_file_size  # noqa: E402

LIB = Path(__file__).resolve().parent / "scratch" / "p2" / "p2-scratch-library"
MARKER = "P2_SCRATCH_LIBRARY.txt"
results: list[tuple[str, bool, str]] = []


def record(name: str, ok: bool, detail: str = "") -> None:
    results.append((name, ok, detail))
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{' - ' + detail if detail else ''}")


def write_url(path: Path, url: str) -> None:
    # Standard Windows Internet Shortcut, CRLF line endings
    path.write_bytes(f"[InternetShortcut]\r\nURL={url}\r\n".encode("utf-8"))


def new_entry(rel: Path) -> Entry:
    st = (LIB / rel).stat()
    return Entry(
        path=rel,
        fields=[],
        date_created=get_date_created(st),
        date_modified=get_date_modified(st),
        file_size=get_file_size(st),
        date_added=dt.now(),
    )


def search(lib: Library, q: str) -> set[int]:
    return set(lib.search_library(BrowsingState.from_search_query(q), page_size=None).ids)


# ---------------------------------------------------------------- setup (scratch only)
if LIB.exists():
    if not (LIB / MARKER).exists():
        sys.exit(f"Refusing to delete {LIB}: it has no {MARKER} marker, so it isn't this test's folder.")
    shutil.rmtree(LIB)
(LIB / "chats").mkdir(parents=True)
(LIB / MARKER).write_text("Scratch library made by p2_test.py. Safe to delete.\n")
print(f"Qt mode: {QT_MODE}")

chats = [
    ("04444444-4444-4444-4444-444444444444", "[Vintage Story] KeyLock fork cleanup"),
    ("14444444-4444-4444-4444-444444444444", "[RiftLauncher] installation backup restore"),
    ("24444444-4444-4444-4444-444444444444", "[Ashen Rot] Outbreak worldbuilding sheet review"),
    ("34444444-4444-4444-4444-444444444444", "[Translation] Italian transcription and English translation"),
    ("44444444-4444-4444-4444-444444444444", "[Chat organization] Organizing and labeling chats"),
]
rel_paths = {}
for cid, title in chats:
    rel = Path("chats") / f"{title}__{cid[:8]}.url"
    write_url(LIB / rel, f"https://claude.ai/chat/{cid}")
    rel_paths[cid] = rel

# ---------------------------------------------------------------- 1. create + open
lib = Library()
res = lib.open_library(LIB)
record("1 open_library (new library)", res.success, str(res.error_description or ""))
record("1b DB version in new library", lib.get_version("CURRENT") == DB_VERSION,
       f"CURRENT={lib.get_version('CURRENT')} code DB_VERSION={DB_VERSION}")

# ---------------------------------------------------------------- 2. add entries
ids = lib.add_entries([new_entry(rel_paths[cid]) for cid, _ in chats])
entry_id = dict(zip([cid for cid, _ in chats], ids, strict=True))
record("2 add_entries (.url files with brackets in names)", len(ids) == 5, f"ids={ids}")
again = lib.add_entries([new_entry(rel_paths[chats[0][0]])])
record("2b adding the same file twice is refused", again == [], f"returned {again}")
sizes = {(LIB / p).stat().st_size for p in rel_paths.values()}
record("2c all .url files have the same size (matters for auto-relink)", len(sizes) == 1, f"sizes={sizes}")

# ---------------------------------------------------------------- 3. tags
vs = lib.add_tag(Tag(name="Vintage Story", shorthand="VS"))
mc = lib.add_tag(Tag(name="Minecraft"))
code = lib.add_tag(Tag(name="Code"))
rift = lib.add_tag(Tag(name="RiftLauncher"), parent_ids={vs.id}, aliases=[TagAlias("Rift")])
mods_vs = lib.add_tag(Tag(name="Mods", disambiguation_id=vs.id), parent_ids={vs.id})
mods_mc = lib.add_tag(Tag(name="Mods", disambiguation_id=mc.id), parent_ids={mc.id})
roleplay = lib.add_tag(Tag(name="Roleplay"))
cai = lib.add_tag(Tag(name="Character.AI", shorthand="CAI"), parent_ids={roleplay.id})
record("3 add_tag with shorthand / parents / alias / disambiguation",
       all(t is not None for t in [vs, mc, code, rift, mods_vs, mods_mc, roleplay, cai]))

names = {t.id: lib.tag_display_name(lib.get_tag(t.id)) for t in [mods_vs, mods_mc, rift]}
record("3b disambiguated display names",
       names[mods_vs.id] == "Mods (VS)" and names[mods_mc.id] == "Mods (Minecraft)", f"{names}")
dup = lib.add_tag(Tag(name="Vintage Story"))
record("3c duplicate tag name is allowed (names not unique)", dup is not None,
       "a second 'Vintage Story' tag was created -> chatlib must look up before creating")
if dup is not None:
    lib.remove_tag(dup.id)

found = lib.get_tag_by_name("Rift")
record("3d get_tag_by_name finds by alias", found is not None and found.id == rift.id)
by_short = lib.get_tag_ids_by_name("vs")
record("3e get_tag_ids_by_name matches shorthand, case-insensitive", vs.id in by_short, f"{by_short}")
by_mods = lib.get_tag_ids_by_name("Mods")
record("3f a name shared by 2 tags returns both", by_mods == {mods_vs.id, mods_mc.id}, f"{by_mods}")

# ---------------------------------------------------------------- 4. tag entries
k, r, o, t, c = (entry_id[cid] for cid, _ in chats)
n = 0
n += lib.add_tags_to_entries(k, [vs.id, code.id, mods_vs.id])
n += lib.add_tags_to_entries(r, [rift.id, code.id])
n += lib.add_tags_to_entries(o, [cai.id])
record("4 add_tags_to_entries", n == 6, f"added {n}")
record("4b re-adding the same tags is a no-op", lib.add_tags_to_entries(k, [vs.id, code.id]) == 0)

# ---------------------------------------------------------------- 5. fields
ok = lib.add_field_to_entries(k, TextField(name="Language", value="C#"))
ok &= lib.add_field_to_entries(k, TextField(name="Platform", value="Claude"))
ok &= lib.add_field_to_entries(o, TextField(name="Platform", value="Claude"))
record("5 add_field_to_entries (custom field names)", bool(ok))

# ---------------------------------------------------------------- 6. search
checks = {
    '"Vintage Story"': {k, r},              # parent finds child (RiftLauncher)
    "VS": {k, r},                           # shortened name
    "Rift": {r},                            # alias
    "Mods": {k},                            # both Mods tags, only the VS one is used
    '"Vintage Story" Mods': {k},
    "Minecraft": set(),
    "Roleplay": {o},                        # CAI is a child of Roleplay
    "Code NOT RiftLauncher": {k},
    "field: c#[name=language]": {k},
    "field: claude[name=platform]": {k, o},
    "special: untagged": {t, c},
    'path: "[Vintage Story]"': {k},         # brackets in path search
    "path: KeyLock": {k},
    "filetype: url": {k, r, o, t, c},
}
for q, want in checks.items():
    try:
        got = search(lib, q)
        record(f"6 search {q}", got == want, f"got {sorted(got)} want {sorted(want)}")
    except Exception as e:  # noqa: BLE001
        record(f"6 search {q}", False, f"{type(e).__name__}: {e}")

# ---------------------------------------------------------------- 7. rename (chatlib rename)
old_rel = rel_paths[chats[0][0]]
new_rel = Path("chats") / "[Vintage Story] KeyLock fork cleanup and perf__04444444.url"
(LIB / old_rel).rename(LIB / new_rel)
moved = lib.update_entry_path(k, new_rel)
e = lib.get_entry_full(k)
record("7 update_entry_path after renaming the file", moved and e is not None and e.path == new_rel,
       f"path now {e.path if e else None}")
record("7b tags and fields kept after rename",
       e is not None and {tg.id for tg in e.tags} == {vs.id, code.id, mods_vs.id} and len(e.fields) == 2)
record("7c lookup by new path", lib.get_entry_full_by_path(new_rel) is not None)

# ---------------------------------------------------------------- 8. untag
lib.remove_tags_from_entries(k, mods_vs.id)
e = lib.get_entry_full(k)
record("8 remove_tags_from_entries", e is not None and mods_vs.id not in {tg.id for tg in e.tags})

# ---------------------------------------------------------------- 9. backup
bpath = Library.save_library_backup_to_disk(LIB)
record("9 save_library_backup_to_disk", bpath.exists(), str(bpath.relative_to(LIB)))

lib.close()

# ---------------------------------------------------------------- 10. read-only version check (no TagStudio code)
db = LIB / ".TagStudio" / "ts_library.sqlite"
con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
rows = dict(con.execute("SELECT key, value FROM versions").fetchall())
con.close()
record("10 read DB version read-only with plain sqlite3", rows.get("CURRENT") == DB_VERSION, f"{rows}")

# ---------------------------------------------------------------- 11. reopen: data persisted, no migration
lib2 = Library()
res2 = lib2.open_library(LIB)
record("11 reopen existing library", res2.success and not Library.needs_migration(LIB))
record("11b tags persisted", len(lib2.get_tag_ids_by_name("Mods")) == 2)
lib2.close()

print()
print(f"{sum(ok for _, ok, _ in results)}/{len(results)} passed")
print("Library files:", sorted(p.name for p in (LIB / ".TagStudio").iterdir()))
