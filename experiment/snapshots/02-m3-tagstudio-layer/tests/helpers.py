"""Setups shared by chatlib's tests, all built under tests/scratch/ (see conftest.py). Nothing here
touches a real library, the installed app or the network.

- Fake: chatlib's folder with a fake TagStudio app, source copy, venv and library, for `check`.
- Real: chatlib's folder with the real TagStudio source copy and venv of this repo and a real
  (scratch) library, for everything that writes. Only the installed app is still fake.
"""

import datetime as dt
import hashlib
import json
import os
import sqlite3
import urllib.error
from dataclasses import dataclass
from pathlib import Path

import chatlib

REPO = Path(__file__).resolve().parent.parent
SCRATCH = REPO / "tests" / "scratch"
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
        return chatlib.load_tagstudio(REPO / "tagstudio-src" / RELEASE, "9.7.0rc1", 502)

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
        "source_root": (REPO / "tagstudio-src").as_posix(),
        "venv_root": (REPO / ".venvs").as_posix(),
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
