"""Setups shared by chatlib's tests, all built under tests/scratch/ (see conftest.py). Nothing here
touches a real library, the installed app or the network.

- Fake: chatlib's folder with a fake TagStudio app, source copy, venv and library, for `check`.
- Real: chatlib's folder with the real TagStudio source copy and venv of this repo and a real
  (scratch) library, for everything that writes. Only the installed app is still fake.
"""

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import unicodedata
import urllib.error
from dataclasses import dataclass
from pathlib import Path

import chatlib

REPO = Path(__file__).resolve().parent.parent
SCRATCH = REPO / "tests" / "scratch"
SOURCE_ROOT = REPO / "tagstudio-src"  # TagStudio's source copies
VENV_ROOT = REPO / ".venvs"
MARKER = "CHATLIB_TEST_SCRATCH.txt"
TODAY = dt.date(2026, 12, 17)
RELEASE = "v9.7.0-pr1"
DEFAULT_LIBRARY = object()  # Fake.check(): use the fake library unless told otherwise
REAL_FETCH = chatlib.fetch_github_releases  # kept before conftest's autouse fixture replaces it


# --------------------------------------------------------------------------- fake setups


def make_app(folder: Path, version: str = "9.7.0rc1") -> Path:
    (folder / "_internal" / f"tagstudio-{version}.dist-info").mkdir(parents=True)
    return folder


def make_source(folder: Path, version: str = "9.7.0-rc1", db: int = 502) -> Path:
    (folder / chatlib.SOURCE_CONSTANTS).parent.mkdir(parents=True)
    (folder / "pyproject.toml").write_text(f'[project]\nname = "TagStudio"\nversion = "{version}"\n', encoding="utf-8")
    (folder / chatlib.SOURCE_CONSTANTS).write_text(
        f'DB_VERSION_CURRENT_KEY: str = "CURRENT"\nDB_VERSION: int = {db}\n', encoding="utf-8"
    )
    return folder


def make_venv(folder: Path, source: Path, version: str = "9.7.0rc1", editable: bool = True) -> Path:
    python = chatlib.venv_python(folder)
    python.parent.mkdir(parents=True)
    python.write_bytes(b"")
    site = folder / "Lib" / "site-packages" if os.name == "nt" else folder / "lib" / "python3.14" / "site-packages"
    info = site / f"tagstudio-{version}.dist-info"
    info.mkdir(parents=True)
    record = {"dir_info": {"editable": editable}, "url": source.resolve().as_uri()}
    (info / "direct_url.json").write_text(json.dumps(record), encoding="utf-8")
    return folder


def make_library(folder: Path, db: int = 502, ts_ignore: str | None = ".chatlib\n") -> Path:
    """A library database like TagStudio 9.7's: WAL mode, a versions table."""
    tagstudio = folder / ".TagStudio"
    tagstudio.mkdir(parents=True)
    con = sqlite3.connect(tagstudio / "ts_library.sqlite")
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("CREATE TABLE versions (key TEXT PRIMARY KEY, value INTEGER)")
    con.executemany("INSERT INTO versions VALUES (?, ?)", [("INITIAL", db), ("CURRENT", db)])
    con.commit()
    con.close()
    if ts_ignore is not None:
        (tagstudio / ".ts_ignore").write_text(ts_ignore, encoding="utf-8")
    return folder


def compat_entry(release: str = RELEASE, app: str = "9.7.0rc1", db: int = 502) -> dict:
    """One compat.json -> tested entry."""
    return {
        "release_tag": release,
        "app_version": app,
        "db_version": db,
        "source_dir": release,
        "result": "ok",
        "runs": [{"os": "Windows 11", "date": "2026-12-15", "qt": "real", "p2": "44/44"}],
    }


def snapshot(folder: Path) -> dict[str, tuple]:
    """Every file and folder under folder: files with size, modified time and content hash. The
    lock file is left out: every command that takes the lock writes its name into it."""
    return {
        p.relative_to(folder).as_posix(): (
            ("folder",)
            if p.is_dir()
            else (p.stat().st_size, p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
        )
        for p in sorted(folder.rglob("*"))
        if p.parts[-2:] != (chatlib.CHATLIB_DIR, chatlib.LOCK_FILE)
    }


def releases(*tags: str):
    """A fake GitHub answer."""
    return lambda: [{"tag_name": t, "draft": False, "published_at": "2026-12-10T12:00:00Z"} for t in tags]


def unreachable():
    raise urllib.error.URLError("no network in tests")


def must_not_fetch():
    raise AssertionError("the release lookup ran, but shouldn't have")


@dataclass
class Fake:
    """One fake setup: chatlib's folder (base), a TagStudio app and a library."""

    root: Path
    base: Path
    app: Path
    library: Path

    def read(self, name: str) -> dict:
        return json.loads((self.base / name).read_text(encoding="utf-8"))

    def write(self, name: str, data: object) -> None:
        chatlib.write_json(self.base / name, data)

    def settings(self) -> dict:
        return self.read("settings.json")

    def update_settings(self, **changes: object) -> None:
        self.write("settings.json", {**self.settings(), **changes})

    def state(self) -> dict | None:
        return self.read("state.json") if (self.base / "state.json").exists() else None

    def update_state(self, **changes: object) -> None:
        self.write("state.json", {**(self.state() or chatlib.new_state()), **changes})

    def install_app(self, version: str) -> None:
        for old in (self.app / "_internal").glob("tagstudio-*.dist-info"):
            old.rmdir()
        (self.app / "_internal" / f"tagstudio-{version}.dist-info").mkdir()

    def set_library_db(self, version: int) -> None:
        con = sqlite3.connect(chatlib.library_db_path(self.library))
        con.execute("UPDATE versions SET value = ? WHERE key = 'CURRENT'", (version,))
        con.commit()
        con.close()

    def add_release(self, release: str, app: str, db: int = 502, *, ready: bool = True) -> None:
        """A second tested release in compat.json, with its source copy and venv if ready."""
        compat = self.read("compat.json")
        compat["tested"].insert(0, compat_entry(release, app, db))
        self.write("compat.json", compat)
        if ready:
            source = make_source(self.base / "tagstudio-src" / release, version=app, db=db)
            make_venv(self.base / ".venvs" / release, source, version=app)

    def check(self, library: object = DEFAULT_LIBRARY, **kwargs: object) -> chatlib.CheckReport:
        if library is DEFAULT_LIBRARY:
            library = None if kwargs.get("dev") else self.library
        kwargs.setdefault("offline", True)
        kwargs.setdefault("today", TODAY)
        return chatlib.run_check(self.base, library=library, **kwargs)


def lines(report: chatlib.CheckReport, status: str) -> list[str]:
    return [text for s, text in report.lines if s == status]


@dataclass
class Real:
    """chatlib's folder (base) set up with this repo's TagStudio source copy and venv, and a library."""

    root: Path
    base: Path
    library: Path

    @property
    def code(self) -> chatlib.TagStudioCode:
        return chatlib.load_tagstudio(SOURCE_ROOT / RELEASE, "9.7.0rc1", 502)

    def open(self) -> chatlib.OpenLibrary:
        return chatlib.OpenLibrary(self.code, self.library)

    def write_chat_file(self, name: str, url: str = "https://claude.ai/chat/x") -> str:
        chatlib.write_url_file(self.library, name, url, chatlib.FileTimes(()))
        return f"chats/{name}"


def make_real(root: Path) -> Real:
    """The folders for a Real setup; the library itself isn't made yet."""
    base = root / "base"
    base.mkdir()
    settings = {
        "format": 1,
        "library_dir": None,
        "dev_library_dir": "../lib",
        "app_install_dir": make_app(root / "app").as_posix(),
        "source_root": SOURCE_ROOT.as_posix(),
        "venv_root": VENV_ROOT.as_posix(),
        "active": RELEASE,
    }
    chatlib.write_json(base / "settings.json", settings)
    chatlib.write_json(base / "compat.json", {"format": 1, "tested": [compat_entry()]})
    return Real(root, base, root / "lib")


def tagstudio_refresh(library_dir: Path, lib: object | None = None) -> object:
    """What TagStudio's window does when it opens or syncs a library: scan, relink, add new files.
    `lib`: a Library that is open already, as in a window that was opened earlier."""
    from tagstudio.core.library.alchemy.library import Library
    from tagstudio.core.library.sync import LibrarySyncEngine

    own = lib is None
    if own:
        lib = Library()
        assert lib.open_library(library_dir).success
    engine = LibrarySyncEngine(lib)
    for steps in (engine.sync_dir(library_dir, force_internal_scanner=True), engine.sync_entry_stats(), engine.save_new_entries()):
        for _ in steps:
            pass
    if own:
        lib.close()
    return engine


# --------------------------------------------------------------------------- checking a library without chatlib's code


def read_library(library: Path) -> dict:
    """What TagStudio's database and the chats/ folder hold, read with plain SQL, so a mistake in
    chatlib's own reading can't hide itself."""
    db = library / ".TagStudio" / "ts_library.sqlite"
    # "immutable" leaves no -wal and -shm files behind, but is right only while no program has the library open
    mode = "mode=ro" if db.with_name(db.name + "-wal").exists() else "mode=ro&immutable=1"
    con = sqlite3.connect(f"file:{db.as_posix()}?{mode}", uri=True)
    try:
        tags = {
            row[0]: {
                "name": row[1], "shorthand": row[2] or None, "category": bool(row[3]), "disambiguation": row[4],
                "color": row[5], "hidden": bool(row[6]), "aliases": set(), "parents": set(),
            }
            for row in con.execute("SELECT id, name, shorthand, is_category, disambiguation_id, color_slug, is_hidden FROM tags")
        }  # fmt: skip
        for tag_id, name in con.execute("SELECT tag_id, name FROM tag_aliases"):
            assert name not in tags[tag_id]["aliases"], f"alias {name!r} is stored twice"
            tags[tag_id]["aliases"].add(name)
        for parent, child in con.execute("SELECT parent_id, child_id FROM tag_parents"):
            tags[child]["parents"].add(parent)
        entries = {
            row[0]: {"path": unicodedata.normalize("NFC", row[1]), "filename": unicodedata.normalize("NFC", row[2]),
                     "size": row[3], "modified": row[4], "tags": set(), "fields": []}
            for row in con.execute("SELECT id, path, filename, file_size, date_modified FROM entries")
        }  # fmt: skip
        for tag_id, entry_id in con.execute("SELECT tag_id, entry_id FROM tag_entries"):
            entries[entry_id]["tags"].add(tag_id)
        for entry_id, name, value in con.execute("SELECT entry_id, name, value FROM text_fields ORDER BY id"):
            entries[entry_id]["fields"].append((name, value))
        assert con.execute("PRAGMA foreign_key_check").fetchall() == []
        assert con.execute("PRAGMA integrity_check").fetchone() == ("ok",)
    finally:
        con.close()
    files = {}
    for path in (library / "chats").iterdir():
        if path.is_file() and path.suffix.lower() == ".url":
            content = path.read_bytes()
            files[path.name] = content.decode().removeprefix("[InternetShortcut]\r\nURL=").removesuffix("\r\n")
    return {"tags": tags, "entries": entries, "files": files}


def assert_in_step(library: Path, *, own_tags: tuple[str, ...] = (), strays: int = 0) -> dict:
    """TagStudio and chats/ hold exactly what chat.json and tags.json say (finish line A2).

    own_tags: names of tags that only exist in TagStudio and may be on chats. Returns read_library().
    """
    actual = read_library(library)
    catalog = chatlib.load_catalog(library)
    number = {form: tag["ts_id"] for form, tag in catalog.tag_by_form.items()}
    assert None not in number.values(), f"tags without a number: {[f for f, n in number.items() if n is None]}"
    for tag in catalog.tags:
        there = actual["tags"][tag["ts_id"]]
        got = {k: there[k] for k in ("name", "shorthand", "category", "disambiguation", "aliases", "parents")}
        assert got == {
            "name": tag["name"], "shorthand": tag["shorthand"], "category": tag["category"],
            "disambiguation": number[tag["disambiguation"]] if tag["disambiguation"] else None,
            "aliases": set(tag["aliases"]), "parents": {number[p] for p in tag["parents"]},
        }, tag["name"]  # fmt: skip
    own = {i for i, t in actual["tags"].items() if t["name"] in own_tags}
    by_path: dict[str, list[dict]] = {}
    for entry in actual["entries"].values():
        by_path.setdefault(entry["path"], []).append(entry)
    files = {chatlib.nfc(name): link for name, link in actual["files"].items()}
    for chat in catalog.chats:
        name = chat["file"].removeprefix("chats/")
        assert files[name] == chat["url"], chat["title"]
        assert chatlib.name_fits(name, chat["title"], chat["id"]), name
        assert len(by_path.get(chat["file"], [])) == 1, f"{len(by_path.get(chat['file'], []))} entries for {name}"
        entry = by_path[chat["file"]][0]
        assert entry["filename"] == name
        assert entry["tags"] - own == {number[form] for form in chat["tags"]}, chat["title"]
        for field_name, value in chat["fields"].items():
            assert [v for n, v in entry["fields"] if n == field_name] == [value], (chat["title"], field_name)
    chat_entries = [e["path"] for e in actual["entries"].values() if e["path"].startswith("chats/")]
    below = [path for path in chat_entries if path.count("/") > 1]  # copies the user put into folders below chats/
    assert all((library / path).is_file() for path in below), below
    assert len(chat_entries) - len(below) == len(catalog.chats) + strays and len(files) == len(catalog.chats) + strays
    assert not (library / ".chatlib" / "unfinished.json").exists()
    leftovers = {p.name for p in (library / ".chatlib").iterdir()} - {"lock", "backups", "last-sync.json"}
    assert not leftovers, leftovers
    return actual


# --------------------------------------------------------------------------- a small synced library, edited from both sides

VS, RIFT, MODS, CODE = "Vintage Story", "RiftLauncher", "Mods (VS)", "Code"


def chat_id(n: int) -> str:
    return f"{n}4444444-4444-4444-4444-444444444444"


def a_tag(name: str, **rest: object) -> dict:
    return {"name": name, **rest}


def a_chat(n: int, title: str, tags: list[str], **fields: str) -> dict:
    return {
        "id": chat_id(n),
        "platform": "Claude",
        "title": title,
        "url": f"https://claude.ai/chat/{chat_id(n)}",
        "tags": tags,
        "fields": fields,
    }


TAGS = [
    a_tag(VS, shorthand="VS", category=True),
    a_tag("Mods", parents=[VS], disambiguation=VS, aliases=["Mods (VS)", "Modding"]),
    a_tag(RIFT, parents=[VS], aliases=["Rift"]),
    a_tag(CODE),
]
CHATS = [
    a_chat(0, "[Vintage Story] KeyLock fork cleanup", [VS, CODE, MODS], Language="C#", Date="2026-12-08"),
    a_chat(1, "[RiftLauncher] installation backup", [RIFT, CODE]),
    a_chat(2, "[Translation] Caffè 🎮 notes", [], Note="two\nlines"),
]


class Library:
    """A scratch library with shortcuts for both sides: chatlib's files, and edits as TagStudio's window makes them."""

    def __init__(self, real: Real) -> None:
        self.real, self.path = real, real.library

    def put(self, tags: list[dict] | None = None, chats: list[dict] | None = None) -> None:
        """Edit the files by hand."""
        if tags is not None:
            (self.path / "tags.json").write_text(json.dumps({"format": 1, "tags": tags}, ensure_ascii=False), encoding="utf-8")
        if chats is not None:
            (self.path / "chat.json").write_text(json.dumps({"format": 1, "chats": chats}, ensure_ascii=False), encoding="utf-8")

    @property
    def tags(self) -> list[dict]:
        return json.loads((self.path / "tags.json").read_text("utf-8"))["tags"]

    @property
    def chats(self) -> list[dict]:
        return json.loads((self.path / "chat.json").read_text("utf-8"))["chats"]

    def tag(self, name: str) -> dict:
        return next(t for t in self.tags if t["name"] == name)

    def edit_tag(self, name: str, /, **changes: object) -> None:
        self.put(tags=[{**t, **changes} if t["name"] == name else t for t in self.tags])

    def edit_chat(self, n: int, /, **changes: object) -> None:
        self.put(chats=[{**c, **changes} if c["id"] == chat_id(n) else c for c in self.chats])

    def sync(self, **options: object) -> chatlib.Report:
        return chatlib.run_sync(self.real.base, library=self.path, **options)

    def sync_ok(self, **options: object) -> chatlib.Report:
        report = self.sync(**options)
        assert report.exit_code == chatlib.EXIT_OK, report.render()
        return report

    def file(self, n: int) -> Path:
        return self.path / next(c["file"] for c in self.chats if c["id"] == chat_id(n))

    @contextlib.contextmanager
    def window(self):
        """TagStudio's own Library object, as its window uses it."""
        self.real.code  # noqa: B018  (loads TagStudio)
        from tagstudio.core.library.alchemy.library import Library as TagStudioLibrary

        lib = TagStudioLibrary()
        assert lib.open_library(self.path).success
        try:
            yield lib
        finally:
            lib.close()

    def save_tag(self, name: str, /, *, add_parents: tuple[int, ...] = (), drop_parents: tuple[int, ...] = (), aliases=None, **columns: object) -> None:
        """Save a tag as TagStudio's Edit Tag window does: all aliases and parents, and the changed columns."""
        with self.window() as lib:
            tag = lib.get_tag(self.tag(name)["ts_id"])
            for column, value in columns.items():
                setattr(tag, column, value)
            tag.shorthand = tag.shorthand or ""
            keep = [a for a in tag.aliases if aliases is None or a.name in aliases]
            from tagstudio.core.library.alchemy.models import TagAlias

            new = [TagAlias(a) for a in (aliases or ()) if a not in {k.name for k in keep}]
            parents = (set(tag.parent_ids) | set(add_parents)) - set(drop_parents)
            lib.update_tag(tag, parent_ids=parents, aliases=[*keep, *new], exclusion_ids=set(tag.exclusion_ids))

    def entry_id(self, n: int) -> int:
        path = next(c["file"] for c in self.chats if c["id"] == chat_id(n))
        return next(i for i, e in read_library(self.path)["entries"].items() if e["path"] == path)


def code_of(report: chatlib.Report) -> str:
    return re.search(r"--overwrite ([0-9a-f]{4})", report.result)[1]


def unchanged(before: dict, library: Path) -> None:
    """Nothing changed on the disk (reading a library may leave SQLite's helper files behind for a moment)."""
    after = snapshot(library)
    assert after == before, {k for k in before.keys() | after.keys() if before.get(k) != after.get(k)}


def field_of(window, entry_id: int, name: str):
    return next(f for f in window.get_entry_full(entry_id).text_fields if f.name == name)


def there_untagged(lib: Library) -> None:
    with lib.window() as window:
        window.remove_tags_from_entries(lib.entry_id(0), lib.tag(CODE)["ts_id"])


def there_file_renamed(lib: Library) -> None:
    os.rename(lib.file(1), lib.path / "chats" / "my own name__14444444.url")
