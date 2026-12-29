"""chatlib.py's own tests (C7): `check` on fake setups in tests/scratch/ (R4).

Each test builds its own folders under tests/scratch/<test name>/: chatlib's folder (with
settings.json and compat.json, a fake TagStudio source copy and venv), a fake TagStudio app and
a fake library. Nothing here touches a real library, the installed app or the network: GitHub
is faked. A scratch folder is deleted only if it carries the marker file (the P2 tests' rule).

Run from the project folder, in the release venv (or from VS Code's Testing panel):
    PowerShell:  .venvs\\v9.7.0-pr1\\Scripts\\python -m pytest
    Git Bash:    .venvs/v9.7.0-pr1/Scripts/python -m pytest
    (Windows: Scripts\\ is the Windows venv layout; on Linux/macOS it is .venvs/v9.7.0-pr1/bin/python.)
Tests that need Windows are skipped elsewhere and marked "# Windows:".
Two runs at once are refused (tests/conftest.py locks tests/scratch).
"""

import ast
import base64
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import urllib.error
from dataclasses import dataclass
from pathlib import Path

import pytest

import chatlib

REPO = Path(__file__).resolve().parent.parent
SCRATCH = REPO / "tests" / "scratch"
MARKER = "CHATLIB_TEST_SCRATCH.txt"
TODAY = dt.date(2026, 12, 17)
RELEASE = "v9.7.0-pr1"
DEFAULT_LIBRARY = object()  # Fake.check(): use the fake library unless told otherwise
REAL_FETCH = chatlib.fetch_github_releases  # kept before the autouse fixture below replaces it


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
    """Every file and folder under folder: files with size, modified time and content hash."""
    return {
        p.relative_to(folder).as_posix(): (
            ("folder",)
            if p.is_dir()
            else (p.stat().st_size, p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
        )
        for p in sorted(folder.rglob("*"))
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


@pytest.fixture
def scratch(request: pytest.FixtureRequest) -> Path:
    """tests/scratch/<test name>-<hash>/, emptied first, but only if it carries the marker file."""
    # Windows: paths over 260 characters fail unless long paths are enabled (Windows 10 and 11
    # alike), so the name is capped: the deepest test path is ~216 characters from this project
    # folder (2026-12-21). A much deeper project folder would need long paths turned on.
    readable = re.sub(r"[^A-Za-z0-9_-]+", "-", request.node.name)[:50]
    folder = SCRATCH / f"{readable}-{hashlib.sha1(request.node.name.encode()).hexdigest()[:6]}"
    if folder.exists():
        if not (folder / MARKER).exists():
            pytest.fail(f"Refusing to delete {folder}: it has no {MARKER} marker")
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    (folder / MARKER).write_text("Scratch folder made by tests/test_chatlib.py. Safe to delete.\n", encoding="utf-8")
    return folder


@pytest.fixture
def fake(scratch: Path) -> Fake:
    base = scratch / "base"
    base.mkdir()
    app = make_app(scratch / "app")
    source = make_source(base / "tagstudio-src" / RELEASE)
    make_venv(base / ".venvs" / RELEASE, source)
    library = make_library(scratch / "library")
    settings = {
        "format": 1,
        "library_dir": None,
        "dev_library_dir": "dev-libraries/dev-1",
        "app_install_dir": app.as_posix(),
        "source_root": "tagstudio-src",
        "venv_root": ".venvs",
        "active": RELEASE,
    }
    chatlib.write_json(base / "settings.json", settings)
    chatlib.write_json(base / "compat.json", {"format": 1, "tested": [compat_entry()]})
    return Fake(scratch, base, app, library)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests never reach GitHub: the real lookup fails the test if anything calls it."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(chatlib, "fetch_github_releases", refuse)
    monkeypatch.setattr(chatlib.urllib.request, "urlopen", refuse)


# --------------------------------------------------------------------------- the normal case


def test_all_match(fake: Fake) -> None:
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert any("versions match" in t for t in lines(report, "OK"))
    assert not lines(report, "WARN") and not lines(report, "STOP")
    assert report.render().endswith("Result: OK")


def test_no_library_skips_only_the_library_part(fake: Fake) -> None:
    report = fake.check(library=None)
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert any(t.startswith("library: none chosen") for t in lines(report, "SKIP"))
    assert any("venv" in t for t in lines(report, "OK"))  # everything else still checked


def test_library_dir_from_settings(fake: Fake) -> None:
    fake.update_settings(library_dir="../library")  # relative: from chatlib.py's folder (R2)
    report = fake.check(library=None)
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert any("versions match" in t for t in lines(report, "OK"))


def test_dev_uses_dev_library_dir(fake: Fake) -> None:
    fake.update_settings(dev_library_dir="../library")
    report = fake.check(dev=True)
    assert report.exit_code == chatlib.EXIT_OK, report.render()


def test_dev_library_not_made_yet(fake: Fake) -> None:
    report = fake.check(dev=True)  # dev-libraries/dev-1 doesn't exist
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "made by `init`" in lines(report, "STOP")[0]


def test_write_commands_need_a_library(fake: Fake) -> None:
    files = chatlib.load_files(fake.base)
    with pytest.raises(chatlib.UsageError) as caught:
        chatlib.resolve_library(files, for_write=True)
    assert caught.value.exit_code == chatlib.EXIT_USAGE
    assert "--dev or --library" in str(caught.value)
    assert chatlib.resolve_library(files, dev=True, for_write=True) == fake.base / "dev-libraries" / "dev-1"
    assert chatlib.resolve_library(files, library=fake.library, for_write=True) == fake.library


def test_dev_and_library_exclude_each_other(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    files = chatlib.load_files(fake.base)
    with pytest.raises(chatlib.UsageError):
        chatlib.resolve_library(files, dev=True, library=fake.library)
    with pytest.raises(SystemExit) as caught:
        chatlib.main(["check", "--offline", "--dev", "--library", "x"])
    assert caught.value.code == chatlib.EXIT_USAGE


def test_state_written_only_when_something_changed(fake: Fake) -> None:
    fake.check()  # offline, nothing to remember
    assert fake.state() is None


# --------------------------------------------------------------------------- chatlib's own files


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda s: "{ not json", "not valid JSON (line 1"),
        (lambda s: {**s, "libary_dir": None}, "unknown key 'libary_dir'"),
        (lambda s: {k: v for k, v in s.items() if k != "venv_root"}, "key 'venv_root' is missing"),
        (lambda s: {**s, "format": 2}, "newer than this chatlib.py reads"),
        (lambda s: {**s, "active": ""}, "'active' must be a non-empty text"),
        (lambda s: {**s, "library_dir": 5}, "'library_dir' must be null or a non-empty text"),
    ],
)
def test_bad_settings_stop(fake: Fake, change, expected: str) -> None:
    new = change(fake.settings())
    if isinstance(new, str):
        (fake.base / "settings.json").write_text(new, encoding="utf-8")
    else:
        fake.write("settings.json", new)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert expected in lines(report, "STOP")[0]


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (lambda c: c["tested"].append(compat_entry()), "listed twice"),
        (lambda c: c["tested"][0].update(result="failed"), "'result' must be \"ok\""),
        (lambda c: c["tested"][0].update(runs=[]), "'runs' is empty"),
        (lambda c: c["tested"][0]["runs"][0].update(qt="maybe"), "'qt' must be \"real\" or \"stand-in\""),
        (lambda c: c["tested"][0].update(db_version="502"), "'db_version' must be a whole number"),
    ],
)
def test_bad_compat_stops(fake: Fake, change, expected: str) -> None:
    compat = fake.read("compat.json")
    change(compat)
    fake.write("compat.json", compat)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert expected in lines(report, "STOP")[0]


def test_active_release_must_be_tested(fake: Fake) -> None:
    fake.update_settings(active="v9.9.9")
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert any("(K1)" in t for t in lines(report, "STOP"))


def test_bad_state_stops_and_says_it_may_be_deleted(fake: Fake) -> None:
    fake.write("state.json", {"format": 1, "last_check": {"date": "yesterday"}, "fallback": None})
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "or delete it" in lines(report, "STOP")[0]


def test_utf8_bom_is_accepted(fake: Fake) -> None:
    path = fake.base / "settings.json"
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())  # as Notepad may save it
    assert fake.check().exit_code == chatlib.EXIT_OK


def test_write_json_layout(scratch: Path) -> None:
    path = scratch / "x.json"
    chatlib.write_json(path, {"format": 1, "name": "Café", "list": [1]})
    assert path.read_bytes() == b'{\n  "format": 1,\n  "name": "Caf\xc3\xa9",\n  "list": [\n    1\n  ]\n}\n'
    assert [p.name for p in scratch.iterdir() if p.suffix == ".tmp"] == []


def test_repo_files_are_valid() -> None:
    for name in ("settings.json", "settings.example.json"):
        assert chatlib.validate_settings(chatlib.read_json(REPO / name)) == [], name  # a BOM is allowed (N5)
    compat = chatlib.read_json(REPO / "compat.json")
    assert chatlib.validate_compat(compat) == []
    settings = chatlib.read_json(REPO / "settings.json")
    # A tripwire until go-live: change this at step G, when library_dir gets the real library.
    assert settings["library_dir"] is None, "library_dir stays empty until go-live (R3)"
    assert chatlib.find_release(compat, settings["active"]) is not None


# --------------------------------------------------------------------------- app, source copy, venv


def test_app_not_found(fake: Fake) -> None:
    shutil.rmtree(fake.app)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert lines(report, "STOP")[0].startswith("TagStudio app not found")


def test_app_with_two_versions(fake: Fake) -> None:
    (fake.app / "_internal" / "tagstudio-9.6.5.dist-info").mkdir()
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "Several TagStudio versions" in lines(report, "STOP")[0]


def test_source_copy_missing(fake: Fake) -> None:
    shutil.rmtree(fake.base / "tagstudio-src" / RELEASE)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert any(t.startswith("TagStudio source copy not found") for t in lines(report, "STOP"))


def test_source_copy_of_another_version(fake: Fake) -> None:
    make_source(fake.root / "other", version="9.6.5")
    shutil.rmtree(fake.base / "tagstudio-src" / RELEASE)
    shutil.copytree(fake.root / "other", fake.base / "tagstudio-src" / RELEASE)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "is TagStudio 9.6.5" in lines(report, "STOP")[0]


def test_source_copy_with_another_db_version(fake: Fake) -> None:
    (fake.base / "tagstudio-src" / RELEASE / chatlib.SOURCE_CONSTANTS).write_text("DB_VERSION: int = 503\n")
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "has DB_VERSION 503" in lines(report, "STOP")[0]


def test_venv_missing(fake: Fake) -> None:
    shutil.rmtree(fake.base / ".venvs" / RELEASE)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert lines(report, "STOP")[0].startswith("venv not found")


def test_venv_with_tagstudio_from_another_folder(fake: Fake) -> None:
    other = make_source(fake.root / "elsewhere")
    shutil.rmtree(fake.base / ".venvs" / RELEASE)
    make_venv(fake.base / ".venvs" / RELEASE, other)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "not from" in lines(report, "STOP")[0] and "Reinstall it" in lines(report, "STOP")[0]


def test_venv_without_editable_install_warns(fake: Fake) -> None:
    shutil.rmtree(fake.base / ".venvs" / RELEASE)
    make_venv(fake.base / ".venvs" / RELEASE, fake.base / "tagstudio-src" / RELEASE, editable=False)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_OK
    assert "not editable" in lines(report, "WARN")[0]


# --------------------------------------------------------------------------- the library


def test_library_folder_missing(fake: Fake) -> None:
    report = fake.check(library=fake.root / "nowhere")
    assert report.exit_code == chatlib.EXIT_CHECK
    assert lines(report, "STOP")[0].startswith("Library folder not found")


def test_folder_without_tagstudio_library(fake: Fake) -> None:
    (fake.root / "plain").mkdir()
    report = fake.check(library=fake.root / "plain")
    assert report.exit_code == chatlib.EXIT_CHECK
    assert lines(report, "STOP")[0].startswith("No TagStudio library")


def test_library_database_newer_stops(fake: Fake) -> None:
    fake.set_library_db(503)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "newer than 502" in lines(report, "STOP")[0] and "never does this itself" in lines(report, "STOP")[0]


def test_library_database_older_stops(fake: Fake) -> None:
    fake.set_library_db(501)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "Open the library once in TagStudio 9.7.0rc1" in lines(report, "STOP")[0]


def test_ts_ignore_without_chatlib_line_warns(fake: Fake) -> None:
    (fake.library / ".TagStudio" / ".ts_ignore").write_text("*.json\n", encoding="utf-8")
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_OK
    assert ".ts_ignore has no .chatlib line" in lines(report, "WARN")[0]


def test_missing_ts_ignore_warns(fake: Fake) -> None:
    (fake.library / ".TagStudio" / ".ts_ignore").unlink()
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_OK
    assert "no readable .TagStudio/.ts_ignore" in lines(report, "WARN")[0]


@pytest.mark.parametrize("line", [".chatlib", "/.chatlib/", "  .chatlib/  "])
def test_ts_ignore_spellings(fake: Fake, line: str) -> None:
    (fake.library / ".TagStudio" / ".ts_ignore").write_text(f"# chatlib\n{line}\n", encoding="utf-8")
    assert chatlib.ts_ignore_has_chatlib(fake.library) is True


def test_reading_a_closed_library_changes_nothing(fake: Fake) -> None:
    before = snapshot(fake.library)
    assert chatlib.read_library_db_version(fake.library) == 502
    assert snapshot(fake.library) == before  # no -wal / -shm left behind (M1.5)


def test_reading_while_tagstudio_is_open_sees_the_wal(fake: Fake) -> None:
    """With TagStudio open, a fresh change sits in the WAL: check must see it, and add no files."""
    db = chatlib.library_db_path(fake.library)
    tagstudio = sqlite3.connect(db)
    try:
        tagstudio.execute("PRAGMA wal_autocheckpoint=0")
        tagstudio.execute("UPDATE versions SET value = 503 WHERE key = 'CURRENT'")
        tagstudio.commit()
        before = snapshot(fake.library)
        assert chatlib.read_library_db_version(fake.library) == 503
        after = snapshot(fake.library)
        assert after.keys() == before.keys()
        assert {k: v for k, v in after.items() if not k.endswith("-shm")} == {
            k: v for k, v in before.items() if not k.endswith("-shm")
        }  # only the shared-memory index may change
    finally:
        tagstudio.close()


def test_hash_and_space_in_the_library_path(fake: Fake) -> None:
    odd = fake.root / "AI Chats #2 [old]"
    shutil.copytree(fake.library, odd)
    assert chatlib.read_library_db_version(odd) == 502


def test_library_older_than_tagstudio_9_5_4(fake: Fake) -> None:
    con = sqlite3.connect(chatlib.library_db_path(fake.library))
    con.execute("DROP TABLE versions")
    con.commit()
    con.close()
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "9.5.4" in lines(report, "STOP")[0]


# --------------------------------------------------------------------------- after a TagStudio update (K2a, Q2)


def test_update_to_a_tested_release_offers_the_switch(fake: Fake) -> None:
    fake.add_release("v9.7.0", app="9.7.0")
    fake.install_app("9.7.0")
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "check --set-active v9.7.0" in lines(report, "STOP")[0]
    assert fake.settings()["active"] == RELEASE


def test_set_active_switches_then_checks(fake: Fake) -> None:
    fake.add_release("v9.7.0", app="9.7.0")
    fake.install_app("9.7.0")
    report = fake.check(set_active="v9.7.0")
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert fake.settings()["active"] == "v9.7.0"
    assert any("switched: v9.7.0-pr1 -> v9.7.0" in t for t in lines(report, "OK"))
    assert any("versions match: app 9.7.0 = release v9.7.0" in t for t in lines(report, "OK"))


def test_set_active_never_picks_an_untested_release(fake: Fake) -> None:
    fake.install_app("9.7.0")
    report = fake.check(set_active="v9.7.0")
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "never switches to an untested release" in lines(report, "STOP")[0]
    assert fake.settings()["active"] == RELEASE


def test_set_active_needs_the_matching_app(fake: Fake) -> None:
    fake.add_release("v9.7.0", app="9.7.0")  # tested, but the installed app is still 9.7.0rc1
    report = fake.check(set_active="v9.7.0")
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "the installed app is 9.7.0rc1" in lines(report, "STOP")[0]
    assert fake.settings()["active"] == RELEASE


@pytest.mark.parametrize("missing", ["tagstudio-src", ".venvs", "both"])
def test_set_active_needs_source_and_venv(fake: Fake, missing: str) -> None:
    fake.add_release("v9.7.0", app="9.7.0")
    for folder in ("tagstudio-src", ".venvs") if missing == "both" else (missing,):
        shutil.rmtree(fake.base / folder / "v9.7.0")
    fake.install_app("9.7.0")
    report = fake.check(set_active="v9.7.0")
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "not ready on this computer" in lines(report, "STOP")[0]
    assert fake.settings()["active"] == RELEASE


def test_untested_app_with_same_database_offers_the_fallback(fake: Fake) -> None:
    fake.install_app("9.7.1")
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "not tested with chatlib yet" in lines(report, "NOTE")[0]
    assert f'check --accept-fallback 9.7.1 --library "{fake.library.as_posix()}"' in lines(report, "STOP")[0]
    assert fake.state() is None


def test_accepted_fallback_is_remembered_and_warns_every_run(fake: Fake) -> None:
    fake.install_app("9.7.1")
    report = fake.check(accept_fallback="9.7.1")
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert "Fallback confirmed" in lines(report, "WARN")[0]
    expected = {"app_version": "9.7.1", "db_version": 502, "release": RELEASE, "date": "2026-12-17"}
    assert fake.state()["fallback"] == expected
    again = fake.check(today=TODAY + dt.timedelta(days=3))
    assert again.exit_code == chatlib.EXIT_OK
    assert "Fallback in use (confirmed on 2026-12-17)" in lines(again, "WARN")[0]


def test_fallback_ends_when_the_database_changes(fake: Fake) -> None:
    fake.install_app("9.7.1")
    fake.check(accept_fallback="9.7.1")
    fake.set_library_db(503)  # e.g. the user opened the library in the new TagStudio
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    stop = lines(report, "STOP")[0]
    assert stop.startswith("Writes blocked") and "pre-upgrade backup" in stop and "never does this itself" in stop


def test_new_database_blocks_writes_even_with_accept(fake: Fake) -> None:
    fake.install_app("9.8.0")
    fake.set_library_db(503)
    report = fake.check(accept_fallback="9.8.0")
    assert report.exit_code == chatlib.EXIT_CHECK
    assert lines(report, "STOP")[0].startswith("Writes blocked")
    assert fake.state() is None


def test_fallback_is_removed_when_the_app_matches_again(fake: Fake) -> None:
    fake.update_state(fallback={"app_version": "9.7.1", "db_version": 502, "release": RELEASE, "date": "2026-12-01"})
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_OK
    assert any("fallback confirmation removed" in t for t in lines(report, "NOTE"))
    assert fake.state()["fallback"] is None


def test_app_mismatch_without_a_library_stops(fake: Fake) -> None:
    fake.install_app("9.7.1")
    report = fake.check(library=None)
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "Choose a library" in lines(report, "STOP")[0]


# --------------------------------------------------------------------------- GitHub release lookup


def test_newer_release_is_noted(fake: Fake) -> None:
    report = fake.check(offline=False, fetch=releases("v9.6.5", "v9.7.0", RELEASE))
    assert report.exit_code == chatlib.EXIT_OK
    note = lines(report, "NOTE")[0]
    assert note.startswith("A newer TagStudio release exists: v9.7.0") and "--set-active v9.7.0" in note
    assert fake.state()["last_check"] == {"date": "2026-12-17", "online": True, "latest_release_seen": "v9.7.0"}


def test_up_to_date(fake: Fake) -> None:
    report = fake.check(offline=False, fetch=releases(RELEASE, "v9.6.5"))
    assert any(t.startswith("GitHub: newest release v9.7.0-pr1") for t in lines(report, "OK"))
    assert not lines(report, "NOTE")


def test_lookup_at_most_once_a_day(fake: Fake) -> None:
    fake.check(offline=False, fetch=releases(RELEASE))
    report = fake.check(offline=False, fetch=must_not_fetch)  # same day: skipped
    assert any("done today already" in t for t in lines(report, "SKIP"))
    fake.check(offline=False, online=True, fetch=releases(RELEASE))  # --online: looks again
    later = fake.check(offline=False, today=TODAY + dt.timedelta(days=1), fetch=releases("v9.7.0", RELEASE))
    assert fake.state()["last_check"]["date"] == "2026-12-18"
    assert lines(later, "NOTE")[0].startswith("A newer TagStudio release exists: v9.7.0")


def test_offline_never_looks(fake: Fake) -> None:
    report = fake.check(offline=True, fetch=must_not_fetch)
    assert any("--offline" in t for t in lines(report, "SKIP"))


def test_github_unreachable_is_only_a_note(fake: Fake) -> None:
    fake.update_state(last_check={"date": "2026-12-10", "online": True, "latest_release_seen": RELEASE})
    report = fake.check(offline=False, fetch=unreachable)
    assert report.exit_code == chatlib.EXIT_OK
    assert lines(report, "NOTE")[0].startswith("GitHub wasn't reached")
    assert fake.state()["last_check"] == {"date": "2026-12-17", "online": False, "latest_release_seen": RELEASE}
    again = fake.check(offline=False, fetch=must_not_fetch)
    assert any("GitHub wasn't reached" in t for t in lines(again, "SKIP"))


def test_newer_release_seen_earlier_is_still_noted(fake: Fake) -> None:
    fake.update_state(last_check={"date": "2026-12-17", "online": True, "latest_release_seen": "v9.8.0"})
    report = fake.check(offline=True)
    assert lines(report, "NOTE")[0].startswith("A newer TagStudio release exists: v9.8.0")


def test_newest_release_skips_drafts_and_odd_tags() -> None:
    answer = [
        {"tag_name": "v9.9.0", "draft": True},
        {"tag_name": "nightly", "draft": False},
        {"tag_name": "v9.7.0-pr2", "draft": False, "published_at": "2026-12-20T08:00:00Z"},
        {"tag_name": "v9.6.5", "draft": False, "published_at": "2026-12-21T08:00:00Z"},
    ]
    assert chatlib.newest_release(answer) == ("v9.7.0-pr2", "2026-12-20")
    assert chatlib.newest_release([]) is None


def test_fetch_github_releases_request(monkeypatch: pytest.MonkeyPatch) -> None:
    seen = {}

    def fake_urlopen(request, timeout):
        seen.update(url=request.full_url, agent=request.get_header("User-agent"), timeout=timeout)
        return io.BytesIO(json.dumps([{"tag_name": RELEASE}]).encode())

    monkeypatch.setattr(chatlib.urllib.request, "urlopen", fake_urlopen)
    assert REAL_FETCH() == [{"tag_name": RELEASE}]
    assert seen == {"url": chatlib.RELEASES_API, "agent": "chatlib.py", "timeout": 5.0}


# --------------------------------------------------------------------------- versions


@pytest.mark.parametrize(
    ("a", "b"),
    [("9.7.0-rc1", "9.7.0rc1"), ("v9.7.0-pr1", "9.7.0rc1"), ("9.7", "9.7.0"), ("9.7.0-RC.1", "9.7.0rc1")],
)
def test_same_version(a: str, b: str) -> None:
    assert chatlib.same_version(a, b)


@pytest.mark.parametrize(
    ("text", "normal"),
    [
        ("9.7.0-rc1", "9.7.0rc1"),
        ("v9.7.0-pr1", "9.7.0rc1"),
        ("9.7.0-RC.1", "9.7.0rc1"),
        ("9.7.0", "9.7.0"),
        ("9.6.0b2", "9.6.0b2"),
    ],
)
def test_normalize_version(text: str, normal: str) -> None:
    assert chatlib.normalize_version(text) == normal


@pytest.mark.parametrize(
    ("newer", "older"),
    [("9.7.0", "9.7.0rc1"), ("v9.7.0-pr2", "9.7.0rc1"), ("9.7.0rc1", "9.7.0b3"), ("9.10.0", "9.9.9"), ("10.0", "9.99")],
)
def test_version_order(newer: str, older: str) -> None:
    assert chatlib.is_newer(newer, older)
    assert not chatlib.is_newer(older, newer)


def test_unreadable_versions_are_never_newer() -> None:
    assert not chatlib.is_newer("nightly", "9.7.0")
    assert chatlib.version_key("nightly") is None


# --------------------------------------------------------------------------- command line


def test_main_runs_check(fake: Fake, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    assert chatlib.main(["check", "--offline", "--library", str(fake.library)]) == chatlib.EXIT_OK
    out = capsys.readouterr().out
    assert out.startswith("chatlib.py check, ") and out.rstrip().endswith("Result: OK")


def test_main_returns_the_check_exit_code(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    fake.set_library_db(503)
    assert chatlib.main(["check", "--offline", "--library", str(fake.library)]) == chatlib.EXIT_CHECK


def test_main_usage_error(fake: Fake, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    fake.update_settings(dev_library_dir=None)
    assert chatlib.main(["check", "--offline", "--dev"]) == chatlib.EXIT_USAGE
    assert "dev_library_dir is empty" in capsys.readouterr().err


def test_main_unknown_command(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    with pytest.raises(SystemExit) as caught:
        chatlib.main(["no-such-command"])
    assert caught.value.code == chatlib.EXIT_USAGE


def test_main_needs_python_3_14(fake: Fake, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)  # if the guard broke, check runs only here
    monkeypatch.setattr(chatlib, "REQUIRED_PYTHON", (3, 13))  # as if this Python were the wrong one
    assert chatlib.main(["check", "--offline"]) == chatlib.EXIT_ERROR
    assert "needs Python 3.14" in capsys.readouterr().err


def test_exit_codes_s5() -> None:
    codes = (
        chatlib.EXIT_OK,
        chatlib.EXIT_ERROR,
        chatlib.EXIT_USAGE,
        chatlib.EXIT_CHECK,
        chatlib.EXIT_CONFLICT,
        chatlib.EXIT_LOCKED,
    )
    assert codes == (0, 1, 2, 3, 4, 5)


# --------------------------------------------------------------------------- M1 review: the library is never changed (X10)


@pytest.mark.parametrize("ts_ignore", [".chatlib\n", "*.json\n", None])
def test_whole_check_leaves_the_library_as_it_was(fake: Fake, ts_ignore: str | None) -> None:
    target = fake.library / ".TagStudio" / ".ts_ignore"
    if ts_ignore is None:
        target.unlink()
    else:
        target.write_text(ts_ignore, encoding="utf-8")
    before = snapshot(fake.library)
    fake.check()
    fake.add_release("v9.7.0", app="9.7.0")
    fake.install_app("9.7.0")
    fake.check()  # offers the switch
    fake.check(set_active="v9.7.0")
    fake.update_settings(active=RELEASE)
    fake.install_app("9.7.1")
    fake.check(accept_fallback="9.7.1")
    assert snapshot(fake.library) == before


def test_reading_after_a_crash_keeps_the_wal(fake: Fake) -> None:
    db = chatlib.library_db_path(fake.library)
    tagstudio = sqlite3.connect(db)
    try:
        tagstudio.execute("PRAGMA wal_autocheckpoint=0")
        tagstudio.execute("UPDATE versions SET value = 503 WHERE key = 'CURRENT'")
        tagstudio.commit()
        crashed = fake.root / "crashed"
        shutil.copytree(fake.library, crashed)  # as a crash leaves it: -wal with data, nobody connected
    finally:
        tagstudio.close()
    before = {k: v for k, v in snapshot(crashed).items() if not k.endswith("-shm")}
    assert chatlib.read_library_db_version(crashed) == 503
    assert {k: v for k, v in snapshot(crashed).items() if not k.endswith("-shm")} == before


def capture_uris(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    uris: list[str] = []
    real = sqlite3.connect

    def spy(database, **kwargs):
        uris.append(database)
        return real(database, **kwargs)

    monkeypatch.setattr(chatlib.sqlite3, "connect", spy)
    return uris


def test_closed_wal_library_is_opened_immutable(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    uris = capture_uris(monkeypatch)
    chatlib.read_library_db_version(fake.library)
    assert uris and uris[0].endswith("?mode=ro&immutable=1")


# --------------------------------------------------------------------------- X1: rollback-journal libraries, odd paths


def to_rollback_mode(library: Path, value: int) -> Path:
    """As TagStudio leaves a library when WAL fails (e.g. on a network share)."""
    db = chatlib.library_db_path(library)
    con = sqlite3.connect(db)
    assert con.execute("PRAGMA journal_mode=DELETE").fetchone()[0] == "delete"
    con.execute("UPDATE versions SET value = ? WHERE key = 'CURRENT'", (value,))
    con.commit()
    con.close()
    return db


CRASHING_WRITER = """\
import os, sqlite3, sys
con = sqlite3.connect(sys.argv[1], isolation_level=None)
con.execute("PRAGMA cache_size=10")  # small cache: uncommitted pages spill into the main file
con.execute("BEGIN")
con.execute("UPDATE versions SET value = 503 WHERE key = 'CURRENT'")
con.execute("CREATE TABLE spill (x BLOB)")
for _ in range(200):
    con.execute("INSERT INTO spill VALUES (randomblob(30000))")
os._exit(0)  # a crash mid-write: the hot journal stays
"""


def test_rollback_mode_library_is_read_with_mode_ro_and_changes_nothing(
    fake: Fake, monkeypatch: pytest.MonkeyPatch
) -> None:
    to_rollback_mode(fake.library, 502)
    before = snapshot(fake.library)
    uris = capture_uris(monkeypatch)
    assert chatlib.read_library_db_version(fake.library) == 502
    assert uris[0].endswith("?mode=ro")
    assert snapshot(fake.library) == before


def test_rollback_mode_crash_mid_write_stops(fake: Fake) -> None:
    db = to_rollback_mode(fake.library, 502)
    writer = fake.root / "crashing_writer.py"
    writer.write_text(CRASHING_WRITER, encoding="utf-8")
    subprocess.run([sys.executable, "-I", str(writer), str(db)], check=True)
    assert db.with_name(db.name + "-journal").exists()
    before = snapshot(fake.library)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK, report.render()
    assert "Can't read the database version" in lines(report, "STOP")[0]
    assert "a hot journal is waiting to be rolled back" in lines(report, "STOP")[0]
    assert snapshot(fake.library) == before  # the hot journal is left for TagStudio to roll back


def test_wal_library_with_a_leftover_journal_is_not_read_immutable(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    db = chatlib.library_db_path(fake.library)
    db.with_name(db.name + "-journal").write_bytes(b"")
    uris = capture_uris(monkeypatch)
    chatlib.read_library_db_version(fake.library)
    assert uris[0].endswith("?mode=ro")


def test_not_a_sqlite_file_stops(fake: Fake) -> None:
    chatlib.library_db_path(fake.library).write_bytes(b"not a database" * 10)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "is not a SQLite database" in lines(report, "STOP")[0]


def test_unc_paths_get_an_empty_uri_authority() -> None:
    db = Path("//server/share/AI Chats/.TagStudio/ts_library.sqlite")
    assert chatlib.sqlite_uri(db, "mode=ro") == "file:////server/share/AI%20Chats/.TagStudio/ts_library.sqlite?mode=ro"
    assert chatlib.sqlite_uri(Path("C:/x #1/a.sqlite"), "mode=ro") == "file:C:/x%20%231/a.sqlite?mode=ro"


# Windows: network (UNC) path through the administrative share C$
@pytest.mark.skipif(os.name != "nt", reason="Windows network path")
def test_library_on_a_network_path(fake: Fake) -> None:
    drive, rest = os.path.splitdrive(str(fake.library))
    unc = Path(f"\\\\127.0.0.1\\{drive[0]}${rest}")
    try:
        reachable = (unc / ".TagStudio").is_dir()
    except OSError:
        reachable = False
    if not reachable:
        pytest.skip("the administrative share \\\\127.0.0.1\\<drive>$ isn't reachable here")
    assert chatlib.read_library_db_version(unc) == 502


# Windows: \\?\ and \\.\ device paths
@pytest.mark.parametrize("prefix", ["\\\\?\\", "\\\\.\\"])
@pytest.mark.skipif(os.name != "nt", reason="Windows device paths")
def test_device_paths_stop(fake: Fake, prefix: str) -> None:
    report = fake.check(library=prefix + str(fake.library))
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "Use a normal path" in lines(report, "STOP")[0]


def test_ok_line_says_what_may_change(fake: Fake) -> None:
    db = chatlib.library_db_path(fake.library)
    tagstudio = sqlite3.connect(db)  # TagStudio is open: a -wal file exists
    try:
        tagstudio.execute("PRAGMA wal_autocheckpoint=0")
        tagstudio.execute("UPDATE versions SET value = 502 WHERE key = 'CURRENT'")
        tagstudio.commit()
        report = fake.check()
    finally:
        tagstudio.close()
    assert any("-shm index" in t for t in lines(report, "OK")), report.render()


# --------------------------------------------------------------------------- X2: --accept-fallback names the version


def test_accept_fallback_for_another_version_is_refused(fake: Fake) -> None:
    fake.install_app("9.7.1")
    offer = fake.check()
    assert "--accept-fallback 9.7.1" in lines(offer, "STOP")[0]
    fake.install_app("9.8.0")  # TagStudio changed between the offer and the re-run
    report = fake.check(accept_fallback="9.7.1")
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "--accept-fallback 9.7.1: the installed app is TagStudio 9.8.0" in lines(report, "STOP")[0]
    assert fake.state() is None


def test_repeated_accept_fallback_gets_a_note(fake: Fake) -> None:
    fake.install_app("9.7.1")
    fake.check(accept_fallback="9.7.1")
    report = fake.check(accept_fallback="9.7.1")
    assert report.exit_code == chatlib.EXIT_OK
    assert any("not needed: confirmed already on 2026-12-17" in t for t in lines(report, "NOTE"))


def test_accept_fallback_needs_a_version_on_the_command_line(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    with pytest.raises(SystemExit) as caught:
        chatlib.main(["check", "--offline", "--accept-fallback"])
    assert caught.value.code == chatlib.EXIT_USAGE


# --------------------------------------------------------------------------- Q2 fallback conditions (X10)


def test_fallback_is_per_app_version(fake: Fake) -> None:
    fake.install_app("9.7.1")
    fake.check(accept_fallback="9.7.1")
    fake.install_app("9.7.2")
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK, report.render()


def test_fallback_is_per_active_release(fake: Fake) -> None:
    fake.install_app("9.7.1")
    fake.check(accept_fallback="9.7.1")
    fake.add_release("v9.6.9", app="9.6.9")  # same DB 502
    fake.update_settings(active="v9.6.9")  # edited by hand
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK, report.render()


def test_untested_app_with_an_older_library_db_stops_even_with_accept(fake: Fake) -> None:
    fake.install_app("9.7.1")
    fake.set_library_db(501)
    report = fake.check(accept_fallback="9.7.1")
    assert report.exit_code == chatlib.EXIT_CHECK, report.render()
    assert fake.state() is None


def test_recorded_fallback_without_a_library_still_stops(fake: Fake) -> None:
    fake.install_app("9.7.1")
    fake.check(accept_fallback="9.7.1")
    report = fake.check(library=None)
    assert report.exit_code == chatlib.EXIT_CHECK, report.render()
    assert "A fallback is recorded" in lines(report, "STOP")[0]


def test_tested_release_not_ready_is_not_offered_and_q2_applies(fake: Fake) -> None:
    fake.add_release("v9.7.0", app="9.7.0", ready=False)
    fake.install_app("9.7.0")
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    note = next(t for t in lines(report, "NOTE") if "not ready on this computer" in t)
    assert "To get it ready (N2)" in note and "--set-active v9.7.0" in note
    stop = lines(report, "STOP")[0]
    assert "until release v9.7.0 is ready on this computer" in stop and "--accept-fallback 9.7.0" in stop
    assert not any("--set-active v9.7.0" in t for t in lines(report, "STOP"))


def test_switch_offer_records_no_fallback(fake: Fake) -> None:
    fake.add_release("v9.7.0", app="9.7.0")
    fake.install_app("9.7.0")
    fake.check(accept_fallback="9.7.0")
    assert fake.state() is None


# --------------------------------------------------------------------------- --set-active and library choice (X10)


def test_set_active_needs_a_readable_app(fake: Fake) -> None:
    fake.add_release("v9.7.0", app="9.7.0")
    shutil.rmtree(fake.app)
    report = fake.check(set_active="v9.7.0")
    assert report.exit_code == chatlib.EXIT_CHECK
    assert fake.settings()["active"] == RELEASE


def test_dev_and_library_win_over_library_dir(fake: Fake) -> None:
    real = make_library(fake.root / "real", db=503)  # stands for the real library after go-live
    dev = make_library(fake.base / "dev-libraries" / "dev-1")
    fake.update_settings(library_dir=real.as_posix())
    files = chatlib.load_files(fake.base)
    assert chatlib.resolve_library(files, dev=True, for_write=True) == dev
    assert chatlib.resolve_library(files, library=fake.library, for_write=True) == fake.library
    assert fake.check(dev=True).exit_code == chatlib.EXIT_OK


def test_relative_library_counts_from_the_current_folder(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(fake.root)
    assert fake.check(library="library").exit_code == chatlib.EXIT_OK


@pytest.mark.parametrize("value", ["", "  "])
def test_empty_library_flag_is_refused(fake: Fake, value: str) -> None:
    with pytest.raises(chatlib.UsageError):
        chatlib.resolve_library(chatlib.load_files(fake.base), library=value)


# --------------------------------------------------------------------------- exact versions, source and venv (X10)


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("9.7.0rc2", "9.7.0rc1"),
        ("v9.7.0-pr2", "9.7.0rc1"),
        ("9.7.1", "9.7.0"),
        ("9.7.0", "9.7.0rc1"),
        ("9.7.0.dev1", "9.7.0"),
        ("nightly", "9.7.0"),
    ],
)
def test_different_versions_are_not_the_same(a: str, b: str) -> None:
    assert not chatlib.same_version(a, b)


def test_app_one_pre_release_later_is_not_the_active_one(fake: Fake) -> None:
    fake.install_app("9.7.0rc2")  # the likely next update: v9.7.0-pr2
    assert fake.check().exit_code == chatlib.EXIT_CHECK


def test_source_with_an_older_db_version_stops(fake: Fake) -> None:
    (fake.base / "tagstudio-src" / RELEASE / chatlib.SOURCE_CONSTANTS).write_text("DB_VERSION: int = 501\n")
    assert fake.check().exit_code == chatlib.EXIT_CHECK


def test_venv_with_another_tagstudio_version_stops(fake: Fake) -> None:
    shutil.rmtree(fake.base / ".venvs" / RELEASE)
    make_venv(fake.base / ".venvs" / RELEASE, fake.base / "tagstudio-src" / RELEASE, version="9.6.5")
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "has TagStudio 9.6.5" in lines(report, "STOP")[0]


def test_venv_with_two_tagstudio_installs_stops(fake: Fake) -> None:
    site = chatlib.venv_site_packages(fake.base / ".venvs" / RELEASE)
    shutil.copytree(site / "tagstudio-9.7.0rc1.dist-info", site / "tagstudio-9.8.0.dist-info")  # sorts after
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "installed more than once" in lines(report, "STOP")[0]


# --------------------------------------------------------------------------- X3, X8: stricter input


def test_two_releases_with_one_app_version_stop(fake: Fake) -> None:
    fake.add_release("v9.7.0-pr1b", app="9.7.0-rc1")  # same app as v9.7.0-pr1, other spelling
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "can't share one app version" in lines(report, "STOP")[0]


@pytest.mark.parametrize("name", ["settings.json", "compat.json", "state.json"])
def test_repeated_json_keys_stop(fake: Fake, name: str) -> None:
    if name == "state.json":
        fake.update_state()
    path = fake.base / name
    text = path.read_text(encoding="utf-8")
    path.write_text(text.replace('"format": 1,', '"format": 1,\n  "format": 1,', 1), encoding="utf-8")
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert f"{name}: key 'format' appears twice" in lines(report, "STOP")[0]


@pytest.mark.parametrize("p2", ["43/44", "0/0", "44"])
def test_test_runs_must_have_passed(fake: Fake, p2: str) -> None:
    compat = fake.read("compat.json")
    compat["tested"][0]["runs"][0]["p2"] = p2
    fake.write("compat.json", compat)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "every test passed" in lines(report, "STOP")[0]


@pytest.mark.parametrize("where", ["app", "venv"])
def test_folders_that_cant_be_listed_stop(fake: Fake, monkeypatch: pytest.MonkeyPatch, where: str) -> None:
    blocked = fake.app / "_internal" if where == "app" else chatlib.venv_site_packages(fake.base / ".venvs" / RELEASE)
    real = Path.iterdir

    def iterdir(self: Path):
        if self == blocked:
            raise PermissionError(13, "Access is denied", str(self))
        return real(self)

    monkeypatch.setattr(Path, "iterdir", iterdir)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert any(t.startswith("Can't list") for t in lines(report, "STOP"))


def test_python_check_comes_first_and_the_file_parses_on_old_pythons() -> None:
    """X8: the Python 3.14 message must show on any Python that can read the file."""
    source = (REPO / "chatlib.py").read_text(encoding="utf-8")
    tree = ast.parse(source, feature_version=(3, 8))
    body = tree.body[1:]  # after the docstring
    assert isinstance(body[0], ast.Import) and [a.name for a in body[0].names] == ["sys"]
    assert isinstance(body[1], ast.Assign) and body[1].targets[0].id == "REQUIRED_PYTHON"
    assert isinstance(body[2], ast.If) and "version_info" in ast.unparse(body[2].test)
    # no f-string reuses its own quotes inside (needs Python 3.12): old Pythons couldn't read the file
    assert not re.search(r"""f"[^"\n]*\{[^}"\n]*"[^"\n]*"[^}\n]*\}""", source)
    assert not re.search(r"""f'[^'\n]*\{[^}'\n]*'[^'\n]*'[^}\n]*\}""", source)


# --------------------------------------------------------------------------- X4, X5: printed commands and advice


def test_printed_commands_use_full_paths_and_safe_quotes(fake: Fake) -> None:
    fake.add_release("v9.7.0", app="9.7.0")
    fake.install_app("9.7.0")
    report = fake.check(library=str(fake.library) + os.sep)  # a trailing backslash, as Tab completion leaves it
    stop = lines(report, "STOP")[0]
    script = (fake.base / "chatlib.py").as_posix()
    assert f'py -3.14 "{script}" check --set-active v9.7.0 --library "{fake.library.as_posix()}"' in stop
    assert '\\"' not in stop


ODD_FOLDERS = ["AI $Chats", "price `n tag", "it's $HOME", "plain folder"]


def test_paths_with_dollar_or_backtick_get_single_quotes() -> None:
    assert chatlib.quote_path(Path("C:/AI Chats")) == '"C:/AI Chats"'
    assert chatlib.quote_path(Path("C:/AI $Chats")) == "'C:/AI $Chats'"
    assert chatlib.quote_path(Path("C:/a `n b")) == "'C:/a `n b'"
    assert chatlib.quote_path(Path("C:/it's $HOME")) == "'C:/it''s $HOME'"


# Windows: runs the real Windows PowerShell 5.1 (powershell.exe)
@pytest.mark.skipif(shutil.which("powershell") is None, reason="needs Windows PowerShell")
def test_powershell_reads_printed_paths_literally(fake: Fake) -> None:
    """Every quoted path, typed into PowerShell, gives back exactly the path (no $ or ` expansion)."""
    paths = [fake.root / name for name in ODD_FOLDERS]
    script = "\n".join(f"[Console]::Out.WriteLine({chatlib.quote_path(p)})" for p in paths)
    encoded = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [p.as_posix() for p in paths]


def test_odd_library_folder_in_the_printed_command(fake: Fake) -> None:
    odd = fake.root / "AI $Chats"
    shutil.copytree(fake.library, odd)
    fake.install_app("9.7.1")
    stop = lines(fake.check(library=odd), "STOP")[0]
    assert f"--accept-fallback 9.7.1 --library '{odd.as_posix()}'" in stop


def test_reinstall_line_works_in_powershell(fake: Fake) -> None:
    other = make_source(fake.root / "elsewhere")
    shutil.rmtree(fake.base / ".venvs" / RELEASE)
    make_venv(fake.base / ".venvs" / RELEASE, other)
    stop = lines(fake.check(), "STOP")[0]
    python = chatlib.venv_python(fake.base / ".venvs" / RELEASE).as_posix()
    source = (fake.base / "tagstudio-src" / RELEASE).as_posix()
    assert f'Reinstall it: py -3.14 -m pip --python "{python}" install --no-deps -e "{source}"' in stop


def test_newer_database_names_the_tested_release_for_it(fake: Fake) -> None:
    fake.add_release("v9.8.0", app="9.8.0", db=503)
    fake.set_library_db(503)
    stop = lines(fake.check(), "STOP")[0]
    assert "release v9.8.0 is tested with database 503: install TagStudio 9.8.0" in stop
    assert "--set-active v9.8.0" in stop
    assert "reinstall TagStudio" not in stop  # the active app is installed already


def test_newer_database_without_a_tested_release(fake: Fake) -> None:
    fake.set_library_db(503)
    stop = lines(fake.check(), "STOP")[0]
    assert "no tested release uses database 503 yet" in stop


def test_way_back_closes_tagstudio_and_moves_the_wal_away(fake: Fake) -> None:
    fake.install_app("9.8.0")
    fake.set_library_db(503)
    stop = lines(fake.check(), "STOP")[0]
    assert "reinstall TagStudio 9.7.0rc1" in stop
    assert "close TagStudio; move ts_library.sqlite and its -wal and -shm files" in stop


# --------------------------------------------------------------------------- X6: release lookup


def test_newer_release_seen_earlier_is_noted_when_github_is_unreachable(fake: Fake) -> None:
    fake.update_state(last_check={"date": "2026-12-10", "online": True, "latest_release_seen": "v9.8.0"})
    report = fake.check(offline=False, fetch=unreachable)
    notes = lines(report, "NOTE")
    assert notes[0].startswith("GitHub wasn't reached")
    assert any(t.startswith("A newer TagStudio release exists: v9.8.0") for t in notes)
    assert fake.state()["last_check"]["latest_release_seen"] == "v9.8.0"


def test_unreadable_answer_keeps_the_release_seen_earlier(fake: Fake) -> None:
    fake.update_state(last_check={"date": "2026-12-10", "online": True, "latest_release_seen": "v9.8.0"})
    report = fake.check(offline=False, fetch=releases("nightly"))
    assert any("no release tag chatlib can read" in t for t in lines(report, "NOTE"))
    assert fake.state()["last_check"]["latest_release_seen"] == "v9.8.0"
    assert any(t.startswith("A newer TagStudio release exists: v9.8.0") for t in lines(report, "NOTE"))


def test_http_errors_are_worded_as_answers(fake: Fake) -> None:
    def rate_limited():
        raise urllib.error.HTTPError(chatlib.RELEASES_API, 403, "rate limit exceeded", None, None)

    report = fake.check(offline=False, fetch=rate_limited)
    assert lines(report, "NOTE")[0].startswith("GitHub answered with an error (HTTP 403 rate limit exceeded)")


def test_bad_json_from_github_is_only_a_note(fake: Fake) -> None:
    def bad_json():
        raise json.JSONDecodeError("Expecting value", "<html>", 0)

    report = fake.check(offline=False, fetch=bad_json)
    assert lines(report, "NOTE")[0].startswith("GitHub's answer couldn't be read")


def test_not_older_only_when_both_versions_were_compared(fake: Fake) -> None:
    shutil.rmtree(fake.app)
    report = fake.check(offline=False, fetch=releases(RELEASE))
    assert not any("not older" in t for t in lines(report, "OK"))
    assert any("couldn't be compared" in t for t in lines(report, "NOTE"))


def test_online_looks_again_the_same_day(fake: Fake) -> None:
    fake.check(offline=False, fetch=releases(RELEASE))
    report = fake.check(offline=False, online=True, fetch=releases("v9.7.0", RELEASE))
    assert lines(report, "NOTE")[0].startswith("A newer TagStudio release exists: v9.7.0")


# --------------------------------------------------------------------------- X7: failed writes


@pytest.fixture
def no_wait(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib.time, "sleep", lambda seconds: None)


# Windows: the three test_unwritable_* tests rely on a read-only file blocking os.replace
def read_only(path: Path):
    """Make a file read-only for one test; undone afterwards so the scratch folder can be deleted."""
    path.chmod(stat.S_IREAD)
    return path


@pytest.mark.skipif(os.name != "nt", reason="read-only files block os.replace only on Windows")
def test_unwritable_settings_stop_set_active(fake: Fake, no_wait: None) -> None:
    fake.add_release("v9.7.0", app="9.7.0")
    fake.install_app("9.7.0")
    settings = read_only(fake.base / "settings.json")
    try:
        report = fake.check(set_active="v9.7.0")
    finally:
        settings.chmod(stat.S_IREAD | stat.S_IWRITE)
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "can't save settings.json" in lines(report, "STOP")[-1]
    assert fake.settings()["active"] == RELEASE
    assert not list(fake.base.glob("*.tmp"))


@pytest.mark.skipif(os.name != "nt", reason="read-only files block os.replace only on Windows")
def test_unwritable_state_warns_and_the_report_still_prints(fake: Fake, no_wait: None) -> None:
    fake.update_state()
    state = read_only(fake.base / "state.json")
    try:
        report = fake.check(offline=False, fetch=releases(RELEASE))
    finally:
        state.chmod(stat.S_IREAD | stat.S_IWRITE)
    assert report.exit_code == chatlib.EXIT_OK
    assert any(t.startswith("Can't save state.json") for t in lines(report, "WARN"))
    assert report.render().endswith("Result: OK, with warnings")
    assert not list(fake.base.glob("*.tmp"))


@pytest.mark.skipif(os.name != "nt", reason="read-only files block os.replace only on Windows")
def test_unwritable_state_stops_a_fallback_confirmation(fake: Fake, no_wait: None) -> None:
    fake.update_state()
    fake.install_app("9.7.1")
    state = read_only(fake.base / "state.json")
    try:
        report = fake.check(accept_fallback="9.7.1")
    finally:
        state.chmod(stat.S_IREAD | stat.S_IWRITE)
    assert report.exit_code == chatlib.EXIT_CHECK
    assert "the fallback confirmation is not saved" in lines(report, "STOP")[-1]


def test_write_json_retries_a_busy_file(scratch: Path, monkeypatch: pytest.MonkeyPatch, no_wait: None) -> None:
    real = os.replace
    calls = []

    def busy_twice(src, dst):
        calls.append(dst)
        if len(calls) <= 2:
            raise PermissionError(13, "The process cannot access the file", str(dst))
        return real(src, dst)

    monkeypatch.setattr(chatlib.os, "replace", busy_twice)
    chatlib.write_json(scratch / "x.json", {"format": 1})
    assert len(calls) == 3 and chatlib.read_json(scratch / "x.json") == {"format": 1}


# --------------------------------------------------------------------------- fail-safe branches (X10)


def _no_settings(f: Fake) -> None:
    (f.base / "settings.json").unlink()


def _empty_internal(f: Fake) -> None:
    for p in (f.app / "_internal").iterdir():
        p.rmdir()


def _pyproject_without_version(f: Fake) -> None:
    (f.base / "tagstudio-src" / RELEASE / "pyproject.toml").write_text('[project]\nname = "x"\n', encoding="utf-8")


def _constants_without_db_version(f: Fake) -> None:
    (f.base / "tagstudio-src" / RELEASE / chatlib.SOURCE_CONSTANTS).write_text("X = 1\n", encoding="utf-8")


def _venv_without_direct_url(f: Fake) -> None:
    site = chatlib.venv_site_packages(f.base / ".venvs" / RELEASE)
    (site / "tagstudio-9.7.0rc1.dist-info" / "direct_url.json").unlink()


def _current_not_a_number(f: Fake) -> None:
    con = sqlite3.connect(chatlib.library_db_path(f.library))
    con.execute("UPDATE versions SET value = 'x' WHERE key = 'CURRENT'")
    con.commit()
    con.close()


def _bad_fallback(f: Fake) -> None:
    f.update_state(fallback={"app_version": "9.7.1"})


def _format_0(f: Fake) -> None:
    f.update_settings(format=0)


def _db_version_0(f: Fake) -> None:
    compat = f.read("compat.json")
    compat["tested"][0]["db_version"] = 0
    f.write("compat.json", compat)


@pytest.mark.parametrize(
    ("breaks", "expected"),
    [
        (_no_settings, "settings.json not found"),
        (_empty_internal, "No tagstudio-<version>.dist-info folder"),
        (_pyproject_without_version, "has no [project] version"),
        (_constants_without_db_version, "No DB_VERSION in"),
        (_venv_without_direct_url, "Can't tell where the venv's TagStudio came from"),
        (_current_not_a_number, "no usable versions.CURRENT value"),
        (_bad_fallback, "state.json: fallback: key 'db_version' is missing"),
        (_format_0, "settings.json has format 0"),
        (_db_version_0, "'db_version' must be a whole number above 0"),
    ],
)
def test_broken_input_stops(fake: Fake, breaks, expected: str) -> None:
    breaks(fake)
    report = fake.check()
    assert report.exit_code == chatlib.EXIT_CHECK
    assert any(expected in t for t in lines(report, "STOP")), report.render()


# --------------------------------------------------------------------------- command line flags (X10)


def test_main_set_active(fake: Fake, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    fake.add_release("v9.7.0", app="9.7.0")
    fake.install_app("9.7.0")
    args = ["check", "--offline", "--library", str(fake.library), "--set-active", "v9.7.0"]
    assert chatlib.main(args) == chatlib.EXIT_OK
    assert fake.settings()["active"] == "v9.7.0"


def test_main_accept_fallback(fake: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    fake.install_app("9.7.1")
    args = ["check", "--offline", "--library", str(fake.library), "--accept-fallback", "9.7.1"]
    assert chatlib.main(args) == chatlib.EXIT_OK
    assert fake.state()["fallback"]["app_version"] == "9.7.1"


def test_main_online(fake: Fake, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", fake.base)
    monkeypatch.setattr(chatlib, "fetch_github_releases", releases("v9.7.0", RELEASE))
    fake.update_state(last_check={"date": dt.date.today().isoformat(), "online": True, "latest_release_seen": RELEASE})
    assert chatlib.main(["check", "--online", "--library", str(fake.library)]) == chatlib.EXIT_OK
    assert "A newer TagStudio release exists: v9.7.0" in capsys.readouterr().out
