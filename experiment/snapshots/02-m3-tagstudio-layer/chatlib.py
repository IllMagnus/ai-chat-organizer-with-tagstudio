"""chatlib.py: keep AI chats, their .url files and TagStudio's tags in step.

One file (S1): its functions can be imported, so tests call them directly, and the command
line is a thin layer on top. Design: docs/design.md (§4 decisions; §5 files, formats and build
plan). Version safety: docs/tagstudio-research.md §9.

Commands so far: `check` (M1) and `init` (M2, M3). Later milestones add `sync` (M4), `add` /
`import` / `tag` / `untag` / `rename` / `newtag` / `field` / `remove` (M5) and `test` (M6).

`check` uses the standard library only and never imports TagStudio, so it can't migrate or
change a library. It runs under any Python 3.14; every other command runs `check` first and then
starts itself again with the active release's own Python (.venvs/<release>/), to use TagStudio's code:

    py -3.14 chatlib.py check --dev                 the fake library (settings.json -> dev_library_dir)
    py -3.14 chatlib.py check --library <folder>    any library, for this run only
    py -3.14 chatlib.py check                       settings.json -> library_dir (empty until go-live)

Platform notes are marked in the code: "# Windows:" for code that only works, or was only
tested, on Windows (10 and 11 alike: nothing here needs Windows 11), and "# PowerShell:" for
printed commands. `py -3.14` is the Windows Python launcher; elsewhere use `python3.14`.

Exit codes (S5): 0 OK, 1 error, 2 bad command, 3 check stopped, 4 W1 conflict, 5 locked.
"""

import sys

REQUIRED_PYTHON = (3, 14)  # TagStudio's own requirement (>=3.14,<3.15)

# First, before any other import or definition (X8): on another Python the rest of this file
# may crash while loading (no tomllib before 3.11, no `X | None` hints before 3.10), so the
# message would never show. Kept to old syntax on purpose. main() checks again (for tests).
if __name__ == "__main__" and tuple(sys.version_info[:2]) != REQUIRED_PYTHON:
    # Windows: "py -3.14" is the Windows launcher; on Linux/macOS it would be python3.14
    sys.exit(
        "chatlib.py needs Python 3.14, as TagStudio does; this is %s. Run: py -3.14 chatlib.py ..."
        % sys.version.split()[0]
    )

import argparse  # noqa: E402  (after the Python check above, on purpose)
import contextlib  # noqa: E402
import copy  # noqa: E402
import datetime as dt  # noqa: E402
import difflib  # noqa: E402
import http.client  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sqlite3  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import tomllib  # noqa: E402
import types  # noqa: E402
import unicodedata  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402
import zipfile  # noqa: E402
from collections.abc import Callable, Iterable, Iterator  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import IO, Any  # noqa: E402
from urllib.parse import quote, urlsplit  # noqa: E402

SCRIPT_DIR = Path(__file__).resolve().parent
FORMAT = 1  # layout version of chatlib's own JSON files (F4), not TagStudio's DB version

# Exit codes (S5)
EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2  # bad command (argparse uses 2 too)
EXIT_CHECK = 3  # check stopped
EXIT_CONFLICT = 4  # W1 conflict (M4)
EXIT_LOCKED = 5  # another chatlib write holds the lock (M3)

SETTINGS_FILE = "settings.json"
COMPAT_FILE = "compat.json"
STATE_FILE = "state.json"

RELEASES_API = "https://api.github.com/repos/TagStudioDev/TagStudio/releases?per_page=30"
RELEASES_PAGE = "https://github.com/TagStudioDev/TagStudio/releases"
LOOKUP_TIMEOUT = 5.0  # seconds


# --------------------------------------------------------------------------- errors


class ChatlibError(Exception):
    """Ends the command with a readable message and an exit code (S5)."""

    exit_code = EXIT_ERROR


class UsageError(ChatlibError):
    """The command line is wrong or incomplete."""

    exit_code = EXIT_USAGE


class CheckStop(ChatlibError):
    """`check` found something that blocks writes."""

    exit_code = EXIT_CHECK


# --------------------------------------------------------------------------- JSON files


class DuplicateKeyError(ValueError):
    pass


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    """json object_pairs_hook: a repeated key is an error, not "the last one wins" (X8)."""
    out: dict = {}
    for key, value in pairs:
        if key in out:
            raise DuplicateKeyError(key)
        out[key] = value
    return out


def read_json(path: Path) -> object:
    """Read one of chatlib's JSON files. A UTF-8 BOM (as Notepad may add) is accepted."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        raise CheckStop(f"{path.name} not found: {path}") from None
    except (OSError, UnicodeDecodeError) as e:
        raise CheckStop(f"{path.name} can't be read: {e}") from None
    try:
        return json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except DuplicateKeyError as e:
        raise CheckStop(f"{path.name}: key {str(e)!r} appears twice in one object") from None
    except json.JSONDecodeError as e:
        raise CheckStop(f"{path.name} is not valid JSON (line {e.lineno}, column {e.colno}): {e.msg}") from None


# Windows: antivirus or indexers may hold a file a moment, so os.replace is retried (harmless elsewhere)
REPLACE_TRIES = 5


def write_json(path: Path, data: object) -> None:
    """Write UTF-8 JSON with a 2-space indent and LF line ends (design §5 "File formats")."""
    write_file(path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def write_file(path: Path, content: bytes, tmp_dir: Path | None = None, mtime_ns: int | None = None) -> None:
    """Write a file so that a crash can't leave half of it.

    The content goes to a temp file with a unique name first, which then replaces the old file.
    The temp file is in the same folder, or in tmp_dir (on the same drive): inside a library
    that is .chatlib/, so a TagStudio refresh at that moment can't index it. mtime_ns: the modified
    time to give the file (.url files). On failure the temp file is removed and the OSError is
    raised for the caller to report.
    """
    fd, tmp_name = tempfile.mkstemp(dir=tmp_dir or path.parent, prefix=path.name[:20] + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with open(fd, "wb") as f:
            f.write(content)
            f.flush()
            if mtime_ns is None:
                os.fsync(f.fileno())  # on the disk for sure. Not for .url files: slow, and chat.json has their link
        if mtime_ns is not None:
            os.utime(tmp, ns=(mtime_ns, mtime_ns))
        for attempt in range(REPLACE_TRIES):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == REPLACE_TRIES - 1:
                    raise
                time.sleep(0.1 * (attempt + 1))
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


# Validation: every key of format 1 is required (null where allowed), unknown keys are
# errors (most likely typos), and a newer "format" stops with a clear message (F4).
Rule = tuple[Callable[[object], bool], str]  # (test, what the value must be)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_text(value: object) -> bool:
    return isinstance(value, str) and value.strip() != ""


def _is_date(value: object) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


FORMAT_RULE: Rule = (_is_int, f"the whole number {FORMAT}")
TEXT: Rule = (_is_text, "a non-empty text")
TEXT_OR_NULL: Rule = (lambda v: v is None or _is_text(v), "null or a non-empty text")
DATE: Rule = (_is_date, "a date YYYY-MM-DD")
DB_NUMBER: Rule = (lambda v: _is_int(v) and v > 0, "a whole number above 0")
LIST: Rule = (lambda v: isinstance(v, list), "a list")
OBJECT_OR_NULL: Rule = (lambda v: v is None or isinstance(v, dict), "null or an object")

SETTINGS_RULES: dict[str, Rule] = {
    "format": FORMAT_RULE,
    "library_dir": TEXT_OR_NULL,
    "dev_library_dir": TEXT_OR_NULL,
    "app_install_dir": TEXT,
    "source_root": TEXT,
    "venv_root": TEXT,
    "active": TEXT,
}
COMPAT_RULES: dict[str, Rule] = {"format": FORMAT_RULE, "tested": LIST}
TESTED_RULES: dict[str, Rule] = {
    "release_tag": TEXT,
    "app_version": TEXT,
    "db_version": DB_NUMBER,
    "source_dir": TEXT,
    "result": (lambda v: v == "ok", '"ok" (a release is listed only after its tests passed, K3b)'),
    "runs": LIST,
}
RUN_RULES: dict[str, Rule] = {
    "os": TEXT,
    "date": DATE,
    "qt": (lambda v: v in ("real", "stand-in"), '"real" or "stand-in"'),
    "p2": (lambda v: _all_passed(v), 'a result with every test passed, like "44/44"'),
}


def _all_passed(value: object) -> bool:
    """A P2 result "N/N" with N > 0: a release is listed only after all its tests passed (K3b)."""
    m = re.fullmatch(r"(\d+)/(\d+)", value) if isinstance(value, str) else None
    return m is not None and m[1] == m[2] and int(m[2]) > 0
# state.json (M1): this computer's state, git-ignored, written only by `check` (C6-a).
STATE_RULES: dict[str, Rule] = {"format": FORMAT_RULE, "last_check": OBJECT_OR_NULL, "fallback": OBJECT_OR_NULL}
LAST_CHECK_RULES: dict[str, Rule] = {  # the last GitHub release lookup
    "date": DATE,  # local date it was tried: at most one lookup a day
    "online": (lambda v: isinstance(v, bool), "true or false"),  # whether GitHub answered
    "latest_release_seen": TEXT_OR_NULL,  # newest release tag GitHub reported
}
FALLBACK_RULES: dict[str, Rule] = {  # Q2: user's one-time confirmation
    "app_version": TEXT,  # the untested TagStudio app it was confirmed for
    "db_version": DB_NUMBER,  # the library database version it was confirmed for
    "release": TEXT,  # the release chatlib keeps using meanwhile
    "date": DATE,
}


def object_problems(obj: object, where: str, rules: dict[str, Rule], optional: Iterable[str] = ()) -> list[str]:
    """Missing or unknown keys and wrong values in one JSON object. Keys in `optional` may be missing."""
    if not isinstance(obj, dict):
        return [f"{where} must be an object ({{...}})"]
    problems = [f"{where}: unknown key {key!r}" for key in obj if key not in rules]
    for key, (test, what) in rules.items():
        if key not in obj:
            if key not in optional:
                problems.append(f"{where}: key {key!r} is missing ({what})")
        elif not test(obj[key]):
            problems.append(f"{where}: {key!r} must be {what}, not {json.dumps(obj[key], ensure_ascii=False)}")
    return problems


def format_problems(data: object, name: str) -> list[str]:
    """F4: each file starts with "format": 1, the layout version of our own file."""
    if not isinstance(data, dict):
        return [f"{name} must hold an object ({{...}})"]
    fmt = data.get("format")
    if not _is_int(fmt):
        return [f"{name}: 'format' must be the whole number {FORMAT}"]
    if fmt > FORMAT:
        return [f"{name} has format {fmt}, newer than this chatlib.py reads ({FORMAT}): update chatlib.py"]
    if fmt < FORMAT:
        return [f"{name} has format {fmt}; this chatlib.py reads format {FORMAT}"]
    return []


def validate_settings(data: object) -> list[str]:
    return format_problems(data, SETTINGS_FILE) or object_problems(data, SETTINGS_FILE, SETTINGS_RULES)


def validate_compat(data: object) -> list[str]:
    problems = format_problems(data, COMPAT_FILE) or object_problems(data, COMPAT_FILE, COMPAT_RULES)
    if problems:
        return problems
    seen: set[str] = set()
    apps: list[tuple[str, str]] = []  # (app version, release tag) of the entries so far
    for i, entry in enumerate(data["tested"]):
        where = f"{COMPAT_FILE}: tested[{i}]"
        entry_problems = object_problems(entry, where, TESTED_RULES)
        problems += entry_problems
        if entry_problems:
            continue
        if not entry["runs"]:
            problems.append(f"{where}: 'runs' is empty (a release is listed only after its tests passed, K3b)")
        for j, run in enumerate(entry["runs"]):
            problems += object_problems(run, f"{where}.runs[{j}]", RUN_RULES)
        if entry["release_tag"] in seen:
            problems.append(f"{where}: release {entry['release_tag']!r} is listed twice")
        seen.add(entry["release_tag"])
        # X3: check finds the release of the installed app by its version, so it must be unique
        other = next((tag for app, tag in apps if same_version(app, entry["app_version"])), None)
        if other is not None and other != entry["release_tag"]:
            problems.append(
                f"{where}: app version {entry['app_version']!r} is also listed for release {other!r};"
                " two tested releases can't share one app version"
            )
        apps.append((entry["app_version"], entry["release_tag"]))
    return problems


def validate_state(data: object) -> list[str]:
    problems = format_problems(data, STATE_FILE) or object_problems(data, STATE_FILE, STATE_RULES)
    if problems:
        return problems
    if data["last_check"] is not None:
        problems += object_problems(data["last_check"], f"{STATE_FILE}: last_check", LAST_CHECK_RULES)
    if data["fallback"] is not None:
        problems += object_problems(data["fallback"], f"{STATE_FILE}: fallback", FALLBACK_RULES)
    return problems


def new_state() -> dict:
    """state.json as it is before chatlib first writes it."""
    return {"format": FORMAT, "last_check": None, "fallback": None}


@dataclass
class Files:
    """chatlib's own files next to chatlib.py: settings.json, compat.json, state.json (G3, C6-a)."""

    base_dir: Path
    settings: dict
    compat: dict
    state: dict
    state_on_disk: bool

    def path(self, value: str) -> Path:
        """A path from settings.json: '/' separators; a relative one counts from chatlib.py's folder (R2)."""
        p = Path(value)
        return p if p.is_absolute() else self.base_dir / p

    def show(self, path: Path) -> str:
        """A path for messages: relative to chatlib.py's folder when it is inside it."""
        try:
            return path.relative_to(self.base_dir).as_posix()
        except ValueError:
            return str(path)

    def command(self, args: str) -> str:
        """A chatlib command to print, with chatlib.py's full path (X4), so it works from any folder."""
        # Windows: "py -3.14" is the Windows launcher; on Linux/macOS it would be python3.14.
        return f"py -3.14 {quote_path(self.base_dir / 'chatlib.py')} {args}"

    def save_settings(self) -> None:
        write_json(self.base_dir / SETTINGS_FILE, self.settings)

    def save_state(self) -> None:
        write_json(self.base_dir / STATE_FILE, self.state)
        self.state_on_disk = True


def load_files(base_dir: Path) -> Files:
    """Read and check settings.json, compat.json and state.json; one CheckStop lists every problem."""
    problems: list[str] = []
    loaded: dict[str, object] = {}
    for name, validate in (
        (SETTINGS_FILE, validate_settings),
        (COMPAT_FILE, validate_compat),
        (STATE_FILE, validate_state),
    ):
        path = base_dir / name
        if name == STATE_FILE and not path.exists():
            loaded[name] = None  # not written yet
            continue
        try:
            loaded[name] = read_json(path)
        except CheckStop as e:
            problems.append(str(e))
            continue
        problems += validate(loaded[name])
    if problems:
        text = "chatlib's own files have problems:\n" + "\n".join(f"- {p}" for p in problems)
        if any(p.startswith(STATE_FILE) for p in problems):
            text += (
                f"\n{STATE_FILE} only holds this computer's last release lookup and fallback confirmation:"
                " fix it, or delete it (a deleted fallback confirmation is simply asked for again)."
            )
        raise CheckStop(text)
    state = loaded[STATE_FILE]
    return Files(
        base_dir=base_dir,
        settings=loaded[SETTINGS_FILE],
        compat=loaded[COMPAT_FILE],
        state=state if state is not None else new_state(),
        state_on_disk=state is not None,
    )


def find_release(compat: dict, release_tag: str) -> dict | None:
    return next((e for e in compat["tested"] if e["release_tag"] == release_tag), None)


def resolve_library(
    files: Files,
    *,
    dev: bool = False,
    library: str | os.PathLike | None = None,
    for_write: bool = False,
) -> Path | None:
    """The library for this run (R1-R3): --library <folder>, --dev, or settings.json -> library_dir.

    While library_dir is null (until go-live, step G), write commands need --dev or --library,
    so a forgotten flag can't reach the real library; `check` then skips only its library part.
    """
    if dev and library is not None:
        raise UsageError("--dev and --library can't be used together")
    if library is not None:
        if not str(library).strip():
            raise UsageError("--library needs a folder")
        return Path(library).absolute()  # a relative --library counts from the current folder
    if dev:
        value = files.settings["dev_library_dir"]
        if value is None:
            raise UsageError(f"--dev: {SETTINGS_FILE} -> dev_library_dir is empty")
        return files.path(value)
    value = files.settings["library_dir"]
    if value is not None:
        return files.path(value)
    if for_write:
        raise UsageError(
            f"No library chosen: {SETTINGS_FILE} -> library_dir stays empty until go-live (step G)."
            " Use --dev or --library <folder>."
        )
    return None


# --------------------------------------------------------------------------- versions

# One version, three spellings: "9.7.0-rc1" (pyproject.toml), "9.7.0rc1" (dist-info folder
# names, PEP 440) and the GitHub release tag "v9.7.0-pr1" ("Pre-Release 1" = rc1).
_VERSION_RE = re.compile(
    r"v?(?P<release>\d+(?:\.\d+)*)(?:[-_.]?(?P<pre>alpha|beta|preview|pre|pr|rc|a|b|c)[-_.]?(?P<pre_n>\d+)?)?",
    re.IGNORECASE,
)
_PRE_RANK = {"a": 0, "alpha": 0, "b": 1, "beta": 1}  # everything else is a release candidate (2)
_PRE_SPELLING = ("a", "b", "rc")


def version_key(text: str) -> tuple | None:
    """A sortable key for a version or release tag; None if it can't be read.

    '9.7.0-rc1', '9.7.0rc1' and 'v9.7.0-pr1' give the same key; a final release sorts after
    its pre-releases, and '9.7' equals '9.7.0'.
    """
    m = _VERSION_RE.fullmatch(text.strip())
    if m is None:
        return None
    release = [int(x) for x in m["release"].split(".")]
    while len(release) > 1 and release[-1] == 0:
        release.pop()
    pre = (_PRE_RANK.get(m["pre"].lower(), 2), int(m["pre_n"] or 0)) if m["pre"] else (3, 0)
    return (tuple(release), pre)


def normalize_version(text: str) -> str:
    """PEP 440 spelling, as in dist-info names: '9.7.0-rc1' and 'v9.7.0-pr1' -> '9.7.0rc1'."""
    m = _VERSION_RE.fullmatch(text.strip())
    if m is None:
        return text.strip().lower()
    out = ".".join(str(int(x)) for x in m["release"].split("."))
    if m["pre"]:
        out += _PRE_SPELLING[_PRE_RANK.get(m["pre"].lower(), 2)] + str(int(m["pre_n"] or 0))
    return out


def same_version(a: str, b: str) -> bool:
    key_a, key_b = version_key(a), version_key(b)
    if key_a is None or key_b is None:
        return normalize_version(a) == normalize_version(b)
    return key_a == key_b


def is_newer(a: str, b: str) -> bool:
    """True if version or tag `a` is newer than `b` (False when either can't be read)."""
    key_a, key_b = version_key(a), version_key(b)
    return key_a is not None and key_b is not None and key_a > key_b


# --------------------------------------------------------------------------- what check reads

_DIST_INFO_RE = re.compile(r"tagstudio-(?P<version>.+)\.dist-info", re.IGNORECASE)
SOURCE_CONSTANTS = Path("src/tagstudio/core/library/alchemy/constants.py")
_DB_VERSION_RE = re.compile(r"^DB_VERSION\s*(?::\s*int\s*)?=\s*(\d+)\b", re.MULTILINE)


def list_folder(folder: Path) -> list[Path]:
    """A folder's entries; a STOP, not a crash, if it can't be listed (X8)."""
    try:
        return list(folder.iterdir())
    except OSError as e:
        raise CheckStop(f"Can't list {folder}: {e}") from None


def find_app_version(app_install_dir: Path) -> str:
    """The installed TagStudio app's version, from its _internal/tagstudio-<version>.dist-info folder."""
    # Windows: checked only against the Windows installer's folder layout (PyInstaller's
    # _internal); TagStudio's Linux and macOS builds are untested here.
    internal = app_install_dir / "_internal"
    if not internal.is_dir():
        raise CheckStop(f"TagStudio app not found: {internal} doesn't exist ({SETTINGS_FILE} -> app_install_dir)")
    versions = sorted(m["version"] for p in list_folder(internal) if p.is_dir() and (m := _DIST_INFO_RE.fullmatch(p.name)))
    if not versions:
        raise CheckStop(f"No tagstudio-<version>.dist-info folder in {internal}: the app's version is unknown")
    if len(versions) > 1:
        raise CheckStop(f"Several TagStudio versions in {internal} ({', '.join(versions)}): reinstall TagStudio")
    return versions[0]


def read_source_versions(source_dir: Path) -> tuple[str, int]:
    """(version, DB_VERSION) of a TagStudio source copy, read as text: nothing is imported."""
    if not source_dir.is_dir():
        raise CheckStop(f"TagStudio source copy not found: {source_dir}")
    pyproject = source_dir / "pyproject.toml"
    try:
        version = tomllib.loads(pyproject.read_text(encoding="utf-8-sig"))["project"]["version"]
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as e:
        raise CheckStop(f"Can't read {pyproject}: {e}") from None
    except (KeyError, TypeError):
        raise CheckStop(f"{pyproject} has no [project] version") from None
    constants = source_dir / SOURCE_CONSTANTS
    try:
        found = _DB_VERSION_RE.search(constants.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeDecodeError) as e:
        raise CheckStop(f"Can't read {constants}: {e}") from None
    if found is None:
        raise CheckStop(f"No DB_VERSION in {constants}")
    return str(version), int(found[1])


def venv_python(venv_dir: Path) -> Path:
    return venv_dir / "Scripts" / "python.exe" if os.name == "nt" else venv_dir / "bin" / "python"


def venv_site_packages(venv_dir: Path) -> Path | None:
    windows = venv_dir / "Lib" / "site-packages"
    if windows.is_dir():
        return windows
    try:
        others = sorted((venv_dir / "lib").glob("python3*/site-packages"))
    except OSError as e:
        raise CheckStop(f"Can't list {venv_dir / 'lib'}: {e}") from None
    return next((p for p in others if p.is_dir()), None)


def read_venv_tagstudio(venv_dir: Path) -> tuple[str, Path, bool]:
    """(version, source folder, editable) of the TagStudio in a venv, from pip's direct_url.json."""
    if not venv_python(venv_dir).is_file():
        raise CheckStop(f"venv not found: {venv_python(venv_dir)} doesn't exist")
    site = venv_site_packages(venv_dir)
    if site is None:
        raise CheckStop(f"venv {venv_dir} has no site-packages folder")
    infos = [(m["version"], p) for p in list_folder(site) if p.is_dir() and (m := _DIST_INFO_RE.fullmatch(p.name))]
    if len(infos) != 1:
        problem = "is not installed" if not infos else "is installed more than once"
        raise CheckStop(f"TagStudio {problem} in venv {venv_dir}")
    version, info = infos[0]
    record_path = info / "direct_url.json"
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        source = Path.from_uri(record["url"])
        editable = record.get("dir_info", {}).get("editable") is True
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        raise CheckStop(f"Can't tell where the venv's TagStudio came from ({record_path}): {e!r}") from None
    return version, source, editable


def same_path(a: Path, b: Path) -> bool:
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def library_db_path(library_dir: Path) -> Path:
    return library_dir / ".TagStudio" / "ts_library.sqlite"


SQLITE_MAGIC = b"SQLite format 3\x00"


def db_open_params(db: Path) -> str:
    """How to open a library database read-only without changing it (research §9 step 3).

    Proof on copies of a TagStudio-made library (M1, 2026-12-17, SQLite 3.50.4): a plain
    read-only open ("mode=ro") of a closed WAL database makes -wal and -shm files and leaves
    them behind. And TagStudio switches a library to a rollback journal when WAL fails (e.g.
    on a network share), where a crash mid-write leaves uncommitted pages in the main file. So:
    - WAL mode (header bytes 18-19 = 2) and no -wal or -journal file: every committed change is
      in the main file, which is opened "immutable": no new files, no locks;
    - anything else: "mode=ro". With a -wal file (TagStudio is open, or it crashed) it also sees
      committed changes still in the WAL ("immutable" would miss them); SQLite may then create
      or update the -shm index, nothing else. In rollback mode it respects locks and stops on a
      hot journal instead of reading uncommitted data, and creates no files.
    """
    try:
        with db.open("rb") as f:
            header = f.read(100)
    except OSError as e:
        raise CheckStop(f"Can't read {db}: {e}") from None
    if len(header) < 100 or not header.startswith(SQLITE_MAGIC):
        raise CheckStop(f"{db} is not a SQLite database")
    wal_mode = header[18] == 2 and header[19] == 2
    leftovers = any(db.with_name(db.name + suffix).exists() for suffix in ("-wal", "-journal"))
    return "mode=ro&immutable=1" if wal_mode and not leftovers else "mode=ro"


def sqlite_uri(db: Path, params: str) -> str:
    """A file: URI for sqlite3. Quoted: a '#' or '?' in a folder name would otherwise cut the
    path short (tested). A network path \\\\server\\share\\... becomes file:////server/share/...,
    as "file://server/..." would make the server name the URI's authority, which SQLite refuses.
    """
    # Windows: network (UNC) and \\?\ / \\.\ device paths exist only there; on other systems
    # these branches never match and a plain file: URI is built.
    text = str(db)
    if text.startswith(("\\\\?\\", "\\\\.\\", "//?/", "//./")):
        raise CheckStop(f"Use a normal path for the library, not a \\\\?\\ or \\\\.\\ path: {db}")
    posix = db.as_posix()
    try:
        quoted = quote(posix, safe="/:")
    except (UnicodeEncodeError, ValueError) as e:
        raise CheckStop(f"The library's path has characters chatlib can't pass to SQLite: {e}") from None
    return f"file://{quoted}?{params}" if posix.startswith("//") else f"file:{quoted}?{params}"


def read_library_db_version(library_dir: Path) -> int:
    """versions.CURRENT of a library's database, read with plain sqlite3, read-only (db_open_params)."""
    if not library_dir.is_dir():
        raise CheckStop(f"Library folder not found: {library_dir}")
    db = library_db_path(library_dir)
    if not db.is_file():
        raise CheckStop(f"No TagStudio library in {library_dir}: .TagStudio/ts_library.sqlite is missing")
    uri = sqlite_uri(db, db_open_params(db))
    try:
        con = sqlite3.connect(uri, uri=True, timeout=2)
        try:
            row = con.execute("SELECT value FROM versions WHERE key = 'CURRENT'").fetchone()
        finally:
            con.close()
    except sqlite3.Error as e:
        text = str(e)
        if "no such table" in text:
            hint = " (libraries older than TagStudio 9.5.4 keep it elsewhere)"
        elif "locked" in text or "busy" in text:
            hint = ". TagStudio may be writing to it: try again in a moment"
        elif "readonly" in text or "read-only" in text or "read only" in text:
            hint = (
                ". A write was cut off (a hot journal is waiting to be rolled back), which chatlib never does:"
                " open the library once in TagStudio, which rolls it back, close TagStudio, then run check again"
            )
        else:
            hint = ""
        raise CheckStop(f"Can't read the database version of {db}: {e}{hint}") from None
    except ValueError as e:  # e.g. a character sqlite3 can't take in the path
        raise CheckStop(f"Can't open {db}: {e}") from None
    if row is None or not _is_int(row[0]):
        raise CheckStop(f"{db} has no usable versions.CURRENT value ({row!r})")
    return row[0]


_TS_IGNORE_CHATLIB = {".chatlib", ".chatlib/", "/.chatlib", "/.chatlib/", ".chatlib/**", "/.chatlib/**"}


def ts_ignore_has_chatlib(library_dir: Path) -> bool | None:
    """Whether .TagStudio/.ts_ignore lists .chatlib; None if there's no readable .ts_ignore.

    Read as TagStudio reads it (ignore.py, tested): spaces after a pattern don't matter, but spaces
    before it, or a byte order mark at the start of the file, make it a different pattern. A later
    "!" line for the same folder takes it back.
    """
    try:
        text = (library_dir / ".TagStudio" / ".ts_ignore").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    listed = False
    for line in text.split("\n"):
        line = line.rstrip()
        if line.removeprefix("!") in _TS_IGNORE_CHATLIB:
            listed = not line.startswith("!")
    return listed


def fetch_github_releases(timeout: float = LOOKUP_TIMEOUT) -> list:
    """TagStudio's releases from GitHub's API, pre-releases included. Sends no personal data."""
    request = urllib.request.Request(
        RELEASES_API, headers={"Accept": "application/vnd.github+json", "User-Agent": "chatlib.py"}
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        data = json.load(response)
    if not isinstance(data, list):
        raise ValueError("unexpected answer from GitHub")
    return data


def newest_release(releases: list) -> tuple[str, str] | None:
    """(tag, publish date) of the highest version among published releases, pre-releases included."""
    best = None
    for release in releases:
        if not isinstance(release, dict) or release.get("draft"):
            continue
        tag = release.get("tag_name")
        key = version_key(tag) if isinstance(tag, str) else None
        if key is not None and (best is None or key > best[0]):
            best = (key, tag, str(release.get("published_at") or "")[:10])
    return None if best is None else (best[1], best[2])


# --------------------------------------------------------------------------- reports


@dataclass
class Report:
    """What a command found and did, line by line, and its exit code (S5)."""

    lines: list[tuple[str, str]] = field(default_factory=list)  # (OK / WARN / NOTE / SKIP / STOP / ..., text)
    exit_code: int = EXIT_OK
    result: str = ""  # the last line, after "Result: "

    def add(self, status: str, text: str) -> None:
        self.lines.append((status, text))

    def stop(self, text: str, exit_code: int = EXIT_CHECK) -> None:
        self.add("STOP", text)
        self.exit_code = exit_code

    def verdict(self) -> str:
        return self.result

    def render(self) -> str:
        out = []
        for status, text in self.lines:
            first, *rest = text.splitlines() or [""]
            out.append(f"  {status:<5} {first}")
            out.extend(f"        {line}" for line in rest)
        out.append(f"Result: {self.verdict()}")
        return "\n".join(out)


class CheckReport(Report):
    """`check`'s report: any STOP line means nothing may be written."""

    def verdict(self) -> str:
        if self.exit_code != EXIT_OK:
            return f"STOPPED (exit {self.exit_code}): nothing may be written until the STOP lines are solved"
        return "OK, with warnings" if any(s == "WARN" for s, _ in self.lines) else "OK"


# --------------------------------------------------------------------------- names, links, file names (M2)

CHATS_FILE = "chat.json"
TAGS_FILE = "tags.json"
CHATS_DIR = "chats"
CHATLIB_DIR = ".chatlib"  # chatlib's own folder in each library: lock, backups, temp files
BACKUPS_DIR = "backups"
TAGSTUDIO_DIR = ".TagStudio"
TS_IGNORE = ".ts_ignore"


def nfc(text: str) -> str:
    """One spelling for accented letters, which can be stored as one character or as letter + accent."""
    return text if text.isascii() else unicodedata.normalize("NFC", text)


def tag_key(text: str) -> str:
    """A tag name as TagStudio's search compares it (tag_cache.py): upper/lower case doesn't
    matter, and "_" is the same as a space."""
    return nfc(nfc(text).strip().casefold()).replace("_", " ")


def file_key(name: str) -> str:
    """A file name as Windows compares it: upper/lower case doesn't matter."""
    return nfc(nfc(name).casefold())


def _is_line(value: object) -> bool:
    """One visible line of text, with no spaces around it and no control characters."""
    if not isinstance(value, str) or value != value.strip():
        return False
    kinds = {unicodedata.category(c) for c in value}
    return any(k[0] in "LNPS" for k in kinds) and not kinds & {"Cc", "Cs", "Zl", "Zp"}


def _is_field_text(value: object) -> bool:
    """A field's text: like a line, but line breaks and tabs are allowed."""
    if not isinstance(value, str) or not value.strip():
        return False
    return not any(c not in "\n\t" and unicodedata.category(c) in ("Cc", "Cs") for c in value)


_URL_RE = re.compile(r"https?://[\x21-\x7e]+", re.IGNORECASE)


def _is_url(value: object) -> bool:
    """Only web links: double-clicking a .url file opens whatever it holds, so file:// and the like
    are refused, and a line break could smuggle other settings into the file."""
    if not isinstance(value, str) or not _URL_RE.fullmatch(value):
        return False
    try:
        return bool(urlsplit(value).hostname)
    except ValueError:
        return False


def _is_chat_file(value: object) -> bool:
    """chats/<name>.url, directly in chats/: chatlib renames and deletes files by this key, so it
    must never point anywhere else (no folders, no "..", no drive or stream names)."""
    if not isinstance(value, str) or not value.startswith(CHATS_DIR + "/"):
        return False
    name = value[len(CHATS_DIR) + 1 :]
    return _is_line(name) and len(name) > 4 and name.lower().endswith(".url") and not _FORBIDDEN_IN_NAMES.search(name)


# Windows: characters it forbids in file names, and the device names it reserves (S6)
_FORBIDDEN_IN_NAMES = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
_RESERVED_NAMES = {"CON", "PRN", "AUX", "NUL"} | {f"{device}{n}" for device in ("COM", "LPT") for n in "123456789¹²³"}
TITLE_LIMIT = 120  # UTF-16 units, as Windows counts (an emoji is 2): the longest title part of a file name
CUT_MARK = "…"


def file_title(title: str) -> str:
    """The title as it goes into the file name (S6)."""
    text = _FORBIDDEN_IN_NAMES.sub("_", nfc(title)).strip()
    if text.count("%") > 1:
        # Windows: TagStudio opens files through cmd, which would replace %PATH% and the like (tested)
        text = text.replace("%", "_")
    if len(text.encode("utf-16-le")) // 2 > TITLE_LIMIT:
        kept, size = [], 0
        for c in text:
            size += 2 if ord(c) > 0xFFFF else 1
            if size > TITLE_LIMIT - len(CUT_MARK):
                break
            kept.append(c)
        text = "".join(kept).rstrip(" \u200d\ufe0f") + CUT_MARK  # no half emoji before the cut mark
    # Windows: "CON.anything" is a device name too. TagStudio always ignores names starting with "._".
    if text.startswith(".") or text.split(".")[0].rstrip().upper() in _RESERVED_NAMES:
        text = "_" + text
    return text


def id_prefixes(chat_id: str) -> list[str]:
    """The short ids a chat's file name may end with: normally the first 8 characters (B1); longer
    ones (12, 16, ... up to the whole id) only when another chat's file has the same name already."""
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", chat_id)
    return [safe[:n] for n in range(8, len(safe), 4)] + [safe]


def chat_file_name(title: str, chat_id: str, taken: Iterable[str] = ()) -> str:
    """The .url file name for a chat: title__<short id>.url. `taken`: file_key() of the names in use."""
    for short in id_prefixes(chat_id):
        name = f"{file_title(title)}__{short}.url"
        if file_key(name) not in taken:
            return name
    raise ChatlibError(f"No free file name for chat {chat_id} ({title}): another chat has the same title and id")


def name_fits(name: str, title: str, chat_id: str) -> bool:
    """Whether a file name is one chatlib would give this chat (with any of its short ids)."""
    return nfc(name) in {f"{file_title(title)}__{short}.url" for short in id_prefixes(chat_id)}


def name_has_id(name: str, chat_id: str) -> bool:
    """Whether a file name ends with one of this chat's short ids, whatever its title part (G1)."""
    return any(file_key(name).endswith(file_key(f"__{short}.url")) for short in id_prefixes(chat_id))


def url_file_content(url: str) -> bytes:
    """A standard Windows internet shortcut, CRLF line ends."""
    return f"[InternetShortcut]\r\nURL={url}\r\n".encode("ascii")


def read_url_file(path: Path) -> str | None:
    """The link in a .url file; None if it has none. Other lines (Windows may add an icon) don't matter."""
    text = path.read_bytes().decode("utf-8-sig", errors="replace")
    in_section = False
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            in_section = line.lower() == "[internetshortcut]"
        elif in_section and line.lower().startswith("url="):
            return line[4:].strip()
    return None


# --------------------------------------------------------------------------- chat.json and tags.json (M2)

ONE_LINE: Rule = (_is_line, "one line of text, with no spaces around it")
ONE_LINE_OR_NULL: Rule = (lambda v: v is None or _is_line(v), "null or one line of text, with no spaces around it")
CHAT_ID: Rule = (
    lambda v: isinstance(v, str) and re.fullmatch(r"[\x21-\x7e]{1,200}", v) is not None,
    "the platform's chat id: plain characters, no spaces",
)
WEB_LINK: Rule = (_is_url, "a link starting with http:// or https://, with no spaces")
CHAT_FILE: Rule = (lambda v: v is None or _is_chat_file(v), 'null or a file directly in chats/, like "chats/Title__04444444.url"')
OBJECT: Rule = (lambda v: isinstance(v, dict), "an object ({...})")
YES_NO: Rule = (lambda v: isinstance(v, bool), "true or false")
FIRST_FREE_TAG_ID = 1000  # TagStudio keeps 0-999 for its built-in tags
TS_ID: Rule = (
    lambda v: v is None or (_is_int(v) and v >= FIRST_FREE_TAG_ID),
    f"null or TagStudio's tag id ({FIRST_FREE_TAG_ID} or higher)",
)

CATALOG_RULES: dict[str, dict[str, Rule]] = {
    CHATS_FILE: {"format": FORMAT_RULE, "chats": LIST},
    TAGS_FILE: {"format": FORMAT_RULE, "tags": LIST},
}
CHAT_RULES: dict[str, Rule] = {
    "id": CHAT_ID,
    "platform": ONE_LINE,
    "title": ONE_LINE,
    "url": WEB_LINK,
    "file": CHAT_FILE,
    "tags": LIST,
    "fields": OBJECT,
}
TAG_RULES: dict[str, Rule] = {
    "name": ONE_LINE,
    "shorthand": ONE_LINE_OR_NULL,
    "aliases": LIST,
    "parents": LIST,
    "disambiguation": ONE_LINE_OR_NULL,
    "category": YES_NO,
    "ts_id": TS_ID,
}
# Keys that may be missing in the files; chatlib always writes them all.
CHAT_DEFAULTS: dict[str, object] = {"file": None, "fields": {}}
TAG_DEFAULTS: dict[str, object] = {
    "shorthand": None,
    "aliases": [],
    "parents": [],
    "disambiguation": None,
    "category": False,
    "ts_id": None,
}
# TagStudio makes these tags in every library; chatlib never manages them (C4).
BUILT_IN_TAGS = {tag_key(name) for name in ("Favorite", "Archived", "Meta Tags")}


def with_defaults(entry: dict, rules: dict[str, Rule], defaults: dict[str, object]) -> dict:
    """An entry with every key, in the order of the format, and one spelling for accented letters."""

    def clean(value: object) -> object:
        if isinstance(value, str):
            return nfc(value)
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, dict):
            return {nfc(k): clean(v) for k, v in value.items()}
        return value

    return {key: clean(entry[key] if key in entry else copy.copy(defaults[key])) for key in rules}


def list_problems(values: list, where: str, what: str, key: Callable[[str], str] = tag_key) -> list[str]:
    """A list must hold lines of text, each only once (compared by `key`)."""
    problems, seen = [], set()
    for value in values:
        if not _is_line(value):
            problems.append(f"{where}: {what} {json.dumps(value, ensure_ascii=False)} must be {ONE_LINE[1]}")
        elif key(value) in seen:
            problems.append(f"{where}: {what} {value!r} is listed twice")
        else:
            seen.add(key(value))
    return problems


def suggest(name: str, known: Iterable[str]) -> str:
    """' (did you mean ...?)' for a name that isn't known, or ''."""
    known = list(known)
    same = [k for k in known if tag_key(k) == tag_key(name)]
    close = same or [k for k in known if tag_key(k).startswith(tag_key(name) + " (")]
    close = close or difflib.get_close_matches(name, known, n=2, cutoff=0.75)
    return f" (did you mean {' or '.join(repr(c) for c in close[:3])}?)" if close else ""


def display_forms(tags: list[dict]) -> tuple[list[str | None], list[str]]:
    """How TagStudio shows each tag (F3): its name, or "name (X)" when it has a disambiguating
    parent, X being that parent's shorthand, or its name if it has none (tag_cache.py).

    Returns the forms (None where the parent can't be worked out) and the problems. A parent is
    itself named by its display form, so tags are worked out from the top down.
    """
    forms: list[str | None] = [None] * len(tags)
    by_form: dict[str, int] = {}
    problems: list[str] = []
    waiting = list(range(len(tags)))
    while waiting:
        later = []
        for i in waiting:
            tag, parent = tags[i], tags[i]["disambiguation"]
            if parent is None:
                form = tag["name"]
            elif parent in by_form:
                shown = tags[by_form[parent]]
                form = f"{tag['name']} ({shown['shorthand'] or shown['name']})"
            else:
                later.append(i)
                continue
            forms[i] = form
            by_form.setdefault(form, i)
        if len(later) == len(waiting):
            break  # what is left names parents that don't exist (reported by validate_tags) or a loop
        waiting = later
    seen: dict[str, str] = {}
    for form in forms:
        if form is None:
            continue
        other = seen.setdefault(tag_key(form), form)
        if other is form:
            continue
        if other == form:
            problems.append(f"{TAGS_FILE}: two tags are shown as {form!r}: change one's name or disambiguation (F3)")
        else:
            problems.append(f"{TAGS_FILE}: {other!r} and {form!r} are the same for TagStudio's search: change one")
    return forms, problems


def parent_loops(tags: list[dict], forms: list[str | None]) -> list[list[str]]:
    """Loops in the parent tags (A under B, B under A), each once, as the forms along it."""
    parents = {form: tag["parents"] for form, tag in zip(forms, tags) if form is not None}
    done: set[str] = set()
    loops = []
    for start in parents:
        path: list[str] = []
        stack = [(start, iter(parents[start]))] if start not in done else []
        if stack:
            path.append(start)
        while stack:
            form, rest = stack[-1]
            parent = next(rest, None)
            if parent is None:
                done.add(form)
                stack.pop()
                path.pop()
            elif parent in path:
                loops.append(path[path.index(parent) :] + [parent])
            elif parent in parents and parent not in done:
                stack.append((parent, iter(parents[parent])))
                path.append(parent)
    return loops


def validate_tags(data: object) -> list[str]:
    """Problems in tags.json: layout, then names, parents and disambiguation (F3, J1)."""
    problems = format_problems(data, TAGS_FILE) or object_problems(data, TAGS_FILE, CATALOG_RULES[TAGS_FILE])
    if problems:
        return problems
    for i, entry in enumerate(data["tags"]):
        name = entry.get("name") if isinstance(entry, dict) else None
        where = f"{TAGS_FILE}: tag {name!r}" if _is_line(name) else f"{TAGS_FILE}: tags[{i}]"
        entry_problems = object_problems(entry, where, TAG_RULES, TAG_DEFAULTS)
        if not entry_problems:
            entry_problems += list_problems(entry.get("aliases", []), where, "alias")
            entry_problems += list_problems(entry.get("parents", []), where, "parent")
        problems += entry_problems
    if problems:
        return problems

    tags = [with_defaults(entry, TAG_RULES, TAG_DEFAULTS) for entry in data["tags"]]
    forms, problems = display_forms(tags)
    known = {form: None for form in forms if form is not None}  # a dict keeps the file's order for suggest()
    by_name: dict[str, list[dict]] = {}
    ids: dict[int, str] = {}
    for tag, form in zip(tags, forms):
        where = f"{TAGS_FILE}: tag {form or tag['name']!r}"
        by_name.setdefault(tag_key(tag["name"]), []).append(tag)
        if tag_key(tag["name"]) in BUILT_IN_TAGS:
            problems.append(f"{where}: TagStudio has a built-in tag with this name, which chatlib leaves alone (C4)")
        for parent in tag["parents"]:
            if parent not in known:
                problems.append(f"{where}: parent {parent!r} isn't in {TAGS_FILE}{suggest(parent, known)}")
            elif parent == form:
                problems.append(f"{where} is its own parent")
        if tag["disambiguation"] is not None and tag["disambiguation"] not in tag["parents"]:
            problems.append(f"{where}: disambiguation {tag['disambiguation']!r} must be one of its parents")
        if tag["ts_id"] is not None and tag["ts_id"] in ids:
            problems.append(f"{where}: ts_id {tag['ts_id']} is also the id of {ids[tag['ts_id']]!r}")
        elif tag["ts_id"] is not None:
            ids[tag["ts_id"]] = form or tag["name"]
    for same in by_name.values():
        if len(same) > 1 and any(tag["disambiguation"] is None for tag in same):
            problems.append(
                f"{TAGS_FILE}: {len(same)} tags are named {same[0]['name']!r}: each needs a disambiguation (one of"
                " its parents), so they can be told apart (J1)"
            )
    if not problems:
        for loop in parent_loops(tags, forms):
            problems.append(f"{TAGS_FILE}: parent loop: {' -> '.join(loop)} (each tag is under the next one)")
    return problems


def validate_chats(data: object, tag_forms: Iterable[str] | None) -> list[str]:
    """Problems in chat.json. tag_forms: the tags in tags.json; None if that file has problems itself."""
    problems = format_problems(data, CHATS_FILE) or object_problems(data, CHATS_FILE, CATALOG_RULES[CHATS_FILE])
    if problems:
        return problems
    known = None if tag_forms is None else dict.fromkeys(tag_forms)  # keeps the file's order for suggest()
    unknown: dict[str, int] = {}
    seen: dict[str, dict[str, str]] = {"id": {}, "url": {}, "file": {}}
    for i, entry in enumerate(data["chats"]):
        chat_id = entry.get("id") if isinstance(entry, dict) else None
        where = f"{CHATS_FILE}: chat {chat_id}" if CHAT_ID[0](chat_id) else f"{CHATS_FILE}: chats[{i}]"
        entry_problems = object_problems(entry, where, CHAT_RULES, CHAT_DEFAULTS)
        if not entry_problems:
            entry_problems += list_problems(entry["tags"], where, "tag")
            entry_problems += list_problems(list(entry.get("fields", {})), where, "field")
            for name, value in entry.get("fields", {}).items():
                if not _is_field_text(value):
                    problem = f"{where}: field {name!r} must be a text that isn't empty, not"
                    entry_problems.append(f"{problem} {json.dumps(value, ensure_ascii=False)}")
        problems += entry_problems
        if entry_problems:
            continue
        for key in seen:
            value = entry.get(key)
            if value is None:
                continue
            compared = file_key(value) if key == "file" else value
            if compared in seen[key]:
                other = seen[key][compared]
                same = "is listed twice" if key == "id" else f"has the same {key} as chat {other}: {value}"
                problems.append(f"{where} {same}")
            seen[key].setdefault(compared, entry["id"])
        if known is not None:
            for tag in map(nfc, entry["tags"]):
                if tag not in known:
                    unknown[tag] = unknown.get(tag, 0) + 1
    for tag, count in unknown.items():
        chats = "1 chat uses" if count == 1 else f"{count} chats use"
        problems.append(f"{CHATS_FILE}: {chats} the tag {tag!r}, which isn't in {TAGS_FILE}{suggest(tag, known or ())}")
    return problems


PROBLEMS_SHOWN = 20


def problem_list(title: str, problems: list[str]) -> str:
    """'title:' and the problems as a list, cut short when there are very many."""
    shown = [f"- {p}" for p in problems[:PROBLEMS_SHOWN]]
    if len(problems) > PROBLEMS_SHOWN:
        shown.append(f"- ... and {len(problems) - PROBLEMS_SHOWN} more")
    return "\n".join([f"{title}:", *shown])


class Catalog:
    """chat.json and tags.json of one library, in memory. Entries are dicts with every key of the format.

    `forms[i]` is how TagStudio shows `tags[i]` (F3). Commands work on a copy(), check it with
    problems() and only then write anything.
    """

    def __init__(self, chats: list[dict] | None = None, tags: list[dict] | None = None) -> None:
        self.chats = [with_defaults(c, CHAT_RULES, CHAT_DEFAULTS) for c in chats or []]
        self.tags = [with_defaults(t, TAG_RULES, TAG_DEFAULTS) for t in tags or []]
        self.reindex()

    def reindex(self) -> None:
        """Work out the lookups again, after chats or tags were changed."""
        self.forms = display_forms(self.tags)[0]
        self.tag_by_form = {form: tag for form, tag in zip(self.forms, self.tags) if form is not None}
        self.chat_by_id = {chat["id"]: chat for chat in self.chats}

    def copy(self) -> Catalog:
        return Catalog(self.chats, self.tags)

    def form_of(self, tag: dict) -> str:
        return next(form for form, t in zip(self.forms, self.tags) if t is tag) or tag["name"]

    def documents(self) -> dict[str, dict]:
        """What goes into each file."""
        return {
            TAGS_FILE: {"format": FORMAT, "tags": self.tags},
            CHATS_FILE: {"format": FORMAT, "chats": self.chats},
        }

    def problems(self) -> list[str]:
        """The same checks as for the files, for a changed catalog that isn't written yet."""
        documents = self.documents()
        problems = validate_tags(documents[TAGS_FILE])
        return problems + validate_chats(documents[CHATS_FILE], None if problems else self.tag_by_form)


def catalog_text(document: dict) -> str:
    """chat.json or tags.json as text, laid out as in design §5: a tag per line; a chat's keys on their
    own lines, with its tags and fields on one line each. Read back and compared, so a mistake in this
    layout could never damage a file."""

    def inline(value: object) -> str:
        if isinstance(value, dict) and value:
            return "{ " + ", ".join(f"{inline(k)}: {inline(v)}" for k, v in value.items()) + " }"
        return json.dumps(value, ensure_ascii=False)

    kind = "tags" if "tags" in document else "chats"
    entries = []
    for entry in document[kind]:
        if kind == "tags":
            entries.append(f"    {inline(entry)}")
        else:
            keys = ",\n".join(f"      {inline(key)}: {inline(value)}" for key, value in entry.items())
            entries.append(f"    {{\n{keys}\n    }}")
    body = "[\n" + ",\n".join(entries) + "\n  ]" if entries else "[]"
    text = f'{{\n  "format": {document["format"]},\n  "{kind}": {body}\n}}\n'
    if json.loads(text) != document:
        raise ChatlibError(f"Internal error: {kind} can't be written as JSON without changing them; nothing was written")
    return text


def load_catalog(library_dir: Path, *, missing_ok: bool = False) -> Catalog:
    """Read and check a library's chat.json and tags.json; one CheckStop lists every problem.

    missing_ok: a missing file counts as empty (`init`, before it makes one)."""
    problems: list[str] = []
    raw: dict[str, object] = {}
    for name in (TAGS_FILE, CHATS_FILE):
        if missing_ok and not (library_dir / name).exists():
            raw[name] = Catalog().documents()[name]
            continue
        try:
            raw[name] = read_json(library_dir / name)
        except CheckStop as e:
            problems.append(str(e))
    forms = None
    if TAGS_FILE in raw:
        tag_problems = validate_tags(raw[TAGS_FILE])
        problems += tag_problems
        if not tag_problems:
            forms = Catalog(tags=raw[TAGS_FILE]["tags"]).tag_by_form
    if CHATS_FILE in raw:
        problems += validate_chats(raw[CHATS_FILE], forms)
    if problems:
        hint = f"\nEarlier copies of both files are in {CHATLIB_DIR}/{BACKUPS_DIR}/, one zip per write."
        if not missing_ok and any(not (library_dir / name).exists() for name in (TAGS_FILE, CHATS_FILE)):
            hint = "\n`init` makes a missing file (empty) and changes nothing else."
        raise CheckStop(problem_list("The library's own files have problems", problems) + hint)
    return Catalog(raw[CHATS_FILE]["chats"], raw[TAGS_FILE]["tags"])


# --------------------------------------------------------------------------- lock, backup, disk space (M3)

LOCK_FILE = "lock"
LOCK_BYTE = 1 << 20  # the locked spot, far behind the lock file's text, so others can still read who holds it
WAIT_SECONDS = 5.0  # how long to wait for another program before stopping with a message
WAIT_PAUSE = 0.2


class LockedError(ChatlibError):
    """Another program is using the library right now: trying again later will work."""

    exit_code = EXIT_LOCKED


def _lock(handle: IO[bytes], lock: bool) -> bool:
    """Take or give back the operating system's lock on an open file; False if someone else has it."""
    try:
        if os.name == "nt":  # Windows: msvcrt; other systems use fcntl below
            import msvcrt

            handle.seek(LOCK_BYTE)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK if lock else msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), (fcntl.LOCK_EX | fcntl.LOCK_NB) if lock else fcntl.LOCK_UN)
    except OSError:
        return False
    return True


@contextlib.contextmanager
def library_lock(library_dir: Path, command: str) -> Iterator[None]:
    """One chatlib write at a time per library (S4). The system frees the lock when the program
    ends, however it ends, so a crash never leaves a library locked."""
    folder = library_dir / CHATLIB_DIR
    if not folder.is_dir():
        raise CheckStop(f"{folder} is missing: run `init` for this library first")
    with open(folder / LOCK_FILE, "a+b") as handle:
        deadline = time.monotonic() + WAIT_SECONDS
        while not _lock(handle, True):
            if time.monotonic() >= deadline:
                handle.seek(0)
                who = handle.read(200).decode("utf-8", errors="replace").strip()
                raise LockedError(
                    "Another chatlib command is writing to this library"
                    f"{f' ({who})' if who else ''}: try again when it's done. Nothing was changed."
                )
            time.sleep(WAIT_PAUSE)
        try:
            handle.truncate(0)
            handle.write(f"{command}, {dt.datetime.now():%Y-%m-%d %H:%M:%S}, process {os.getpid()}\n".encode())
            handle.flush()
            remove_leftovers(folder)
            yield
        finally:
            _lock(handle, False)


TEMP_NAMES = ("*.tmp", "backup-*", "new-*")  # chatlib's own temp files and folders in .chatlib/


def remove_leftovers(folder: Path) -> None:
    """Delete temp files a crashed run left in .chatlib/. Only called with the lock held, so nobody
    is using them; and only names chatlib itself gives to temp files."""
    for pattern in TEMP_NAMES:
        for path in folder.glob(pattern):
            if path.is_dir() and not path.is_symlink():
                shutil.rmtree(path, ignore_errors=True)
            else:
                with contextlib.suppress(OSError):
                    path.unlink()


SPARE_SPACE = 50_000_000  # bytes that must stay free after a write


def check_disk_space(library_dir: Path, new_files: int = 0) -> None:
    """Stop before changing anything when the disk is nearly full (waiting wouldn't help)."""
    db = library_db_path(library_dir)
    own = [db, db.with_name(db.name + "-wal"), library_dir / CHATS_FILE, library_dir / TAGS_FILE]
    needed = 3 * sum(p.stat().st_size for p in own if p.exists()) + 4096 * new_files + SPARE_SPACE
    free = shutil.disk_usage(library_dir).free
    if free < needed:
        raise ChatlibError(
            f"The disk is nearly full: {free // 1_000_000} MB free, but a safe write needs {needed // 1_000_000} MB."
            " Free some space and try again. Nothing was changed."
        )


def make_backup(library_dir: Path, command: str) -> Path:
    """Back up the database, chat.json and tags.json into one zip, before a write (S4, C5i).

    The database is copied with SQLite's own backup function, as TagStudio does, so it's complete
    also while TagStudio is open. The copy is tested for damage and the zip is read back: chatlib
    never writes to a library it couldn't back up.
    """
    folder = library_dir / CHATLIB_DIR / BACKUPS_DIR
    folder.mkdir(exist_ok=True)
    db = library_db_path(library_dir)
    stamp = f"{dt.datetime.now(dt.UTC):%Y-%m-%d_%H%M%S}Z_{command}"
    names = [f"{stamp}.zip", *(f"{stamp}-{n}.zip" for n in range(2, 1000))]
    target = next(folder / name for name in names if not (folder / name).exists())
    with tempfile.TemporaryDirectory(dir=library_dir / CHATLIB_DIR, prefix="backup-", ignore_cleanup_errors=True) as tmp:
        db_copy, zip_file = Path(tmp) / db.name, Path(tmp) / "backup.zip"
        try:
            with (
                contextlib.closing(sqlite3.connect(db, timeout=WAIT_SECONDS)) as source,
                contextlib.closing(sqlite3.connect(db_copy)) as target_db,
            ):
                source.backup(target_db)
                target_db.execute("PRAGMA journal_mode=DELETE")  # one file, nothing beside it
                state = target_db.execute("PRAGMA quick_check(1)").fetchone()[0]
        except sqlite3.OperationalError as e:
            if "locked" in str(e) or "busy" in str(e):
                raise LockedError(f"TagStudio is writing to this library: try again in a moment ({e})") from None
            raise ChatlibError(f"The library's database can't be backed up, so nothing was changed: {e}") from None
        except sqlite3.DatabaseError as e:
            state = str(e)
        if state != "ok":
            raise ChatlibError(
                f"The library's database is damaged ({' '.join(state.split())}), so nothing was changed. Earlier backups:"
                f" {folder} and {db.parent / 'backups'}"
            )
        with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED) as z:
            for path in (db_copy, library_dir / CHATS_FILE, library_dir / TAGS_FILE):
                z.write(path, path.name)
        with zipfile.ZipFile(zip_file) as z:
            if z.testzip() is not None or len(z.namelist()) != 3:
                raise ChatlibError(f"The backup can't be read back, so nothing was changed: {zip_file}")
        os.replace(zip_file, target)
    return target


BACKUPS_NOTE_SIZE = 1_000_000_000


def backups_size(library_dir: Path) -> int:
    folder = library_dir / CHATLIB_DIR / BACKUPS_DIR
    return sum(p.stat().st_size for p in folder.glob("*.zip")) if folder.is_dir() else 0


# --------------------------------------------------------------------------- .url files on disk (M3)


def list_chat_files(library_dir: Path) -> dict[str, os.DirEntry]:
    """The .url files directly in chats/, by file_key()."""
    folder = library_dir / CHATS_DIR
    if not folder.is_dir():
        return {}
    with os.scandir(folder) as entries:
        return {file_key(e.name): e for e in entries if e.name.lower().endswith(".url") and e.is_file()}


class FileTimes:
    """Gives every .url file its own modified time.

    TagStudio recognises a renamed file by its size and modified time alone, and all Claude links
    have the same size: with equal times it could hand one chat's tags to another chat's file (tested).
    """

    def __init__(self, used_ns: Iterable[int]) -> None:
        # Whole microseconds: finer differences get lost in the numbers TagStudio stores
        self.used = {ns // 1000 for ns in used_ns}

    def next(self) -> int:
        """Nanoseconds for os.utime: now, or the next microsecond that no other file has."""
        us = time.time_ns() // 1000
        while us in self.used:
            us += 1
        self.used.add(us)
        return us * 1000


def write_url_file(library_dir: Path, name: str, url: str, times: FileTimes) -> None:
    """Make or replace chats/<name>. The temp file is in .chatlib/, which TagStudio doesn't scan."""
    path = library_dir / CHATS_DIR / name
    if len(str(path)) > 259 and not _long_paths_work():
        raise ChatlibError(f"This path is too long for Windows ({len(str(path))} characters, 259 at most): {path}")
    write_file(path, url_file_content(url), library_dir / CHATLIB_DIR, mtime_ns=times.next())


def _long_paths_work() -> bool:
    # Windows: paths over 260 characters need this setting (on in many, but not all, installations)
    if os.name != "nt":
        return True
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            return winreg.QueryValueEx(key, "LongPathsEnabled")[0] == 1
    except OSError:
        return False


# --------------------------------------------------------------------------- TagStudio's code (M3)

RERUN_MARK = "CHATLIB_RERUN"  # set for the restarted process only, so a wrong setup can't restart forever


def rerun_in_venv(base_dir: Path, argv: list[str]) -> int | None:
    """Run the same command again with the active release's own Python (Q3-b) and return its exit
    code. None: this is that Python already, or it can't be found (the command's `check` says why)."""
    try:
        files = load_files(base_dir)
    except CheckStop:
        return None
    active = find_release(files.compat, files.settings["active"])
    venv_dir = venv_dir_of(files, active) if active else None
    if venv_dir is None or not venv_python(venv_dir).is_file() or same_path(Path(sys.prefix), venv_dir):
        return None
    if os.environ.get(RERUN_MARK):
        raise ChatlibError(f"{venv_python(venv_dir)} doesn't start as the Python of {venv_dir}: make that venv again")
    process = subprocess.Popen(
        [str(venv_python(venv_dir)), str(Path(__file__).resolve()), *argv], env={**os.environ, RERUN_MARK: "1"}
    )
    while True:
        try:
            return process.wait()
        except KeyboardInterrupt:
            continue  # Ctrl+C reaches the other process too, which then ends by itself


@dataclass(frozen=True)
class TagStudioCode:
    """What chatlib uses of TagStudio's own code (A3). Calls: docs/tagstudio-research.md §8."""

    Library: type
    Entry: type
    Tag: type
    TagAlias: type
    TextField: type
    file_dates: Callable[[os.stat_result], dict[str, float | int]]
    qt: str  # "real" or "stand-in" (D1)


_tagstudio: TagStudioCode | None = None
TAGSTUDIO_LOG: list[str] = []  # TagStudio's own error messages, which it only logs


def _remove_mnemonic_marker(label: str) -> str:
    """Stand-in for the one Qt helper TagStudio's core imports (D1): a copy of
    tagstudio.qt.helpers.mnemonics.remove_mnemonic_marker (v9.7.0-pr1), which strips "&" from labels."""
    result, skip = "", False
    for i, ch in enumerate(label):
        if skip:
            skip = False
        elif ch != "&":
            result += ch
        elif label[i + 1 : i + 2] == "&":
            result += "&&"
            skip = True
    return result


def load_tagstudio(source_dir: Path, app_version: str, db_version: int) -> TagStudioCode:
    """Import TagStudio's code from the active release's source copy, once per run.

    Only after `check` has passed. Looks again at what was really loaded: another copy of
    TagStudio could upgrade the library, or write to it with older code.
    """
    global _tagstudio
    if _tagstudio is None:
        _tagstudio = _import_tagstudio()
    module = sys.modules["tagstudio.core.library.alchemy.library"]
    loaded_from = Path(module.__file__).resolve().parents[5]
    version, db = sys.modules["tagstudio.core.constants"].VERSION, module.DB_VERSION
    if not same_path(loaded_from, source_dir) or not same_version(version, app_version) or db != db_version:
        raise CheckStop(
            f"The wrong TagStudio code was loaded: version {version}, database {db}, from {loaded_from}."
            f" Expected version {app_version}, database {db_version}, from {source_dir}. Nothing was changed."
        )
    return _tagstudio


def _import_tagstudio() -> TagStudioCode:
    try:
        import structlog

        def keep_errors(_logger: object, _method: str, event: dict) -> str:
            TAGSTUDIO_LOG.append(" ".join(str(v) for v in event.values()))
            raise structlog.DropEvent

        structlog.configure(processors=[keep_errors], wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
        try:
            import PySide6.QtGui  # noqa: F401
            import PySide6.QtWidgets  # noqa: F401

            qt = "real"
        except Exception:  # noqa: BLE001  (Qt is missing or broken: D1)
            stand_in = types.ModuleType("tagstudio.qt.helpers.mnemonics")
            stand_in.remove_mnemonic_marker = _remove_mnemonic_marker
            sys.modules["tagstudio.qt.helpers.mnemonics"] = stand_in
            qt = "stand-in"
        # library must be the first import: it loads the models before constants uses them (P2-2)
        from tagstudio.core.library.alchemy.library import Library  # isort: skip
        from tagstudio.core.library.alchemy.fields import TextField
        from tagstudio.core.library.alchemy.models import Entry, Tag, TagAlias
        from tagstudio.core.utils.stat import get_date_created, get_date_modified, get_file_size
    except Exception as e:  # noqa: BLE001  (whatever goes wrong while loading, nothing was changed yet)
        raise ChatlibError(
            f"TagStudio's code can't be loaded ({type(e).__name__}: {e}). Is this the release's own Python? It runs"
            f" with {sys.executable}. Nothing was changed."
        ) from e

    def file_dates(stat: os.stat_result) -> dict[str, float | int]:
        return {
            "date_created": get_date_created(stat),
            "date_modified": get_date_modified(stat),
            "file_size": get_file_size(stat),
        }

    return TagStudioCode(Library, Entry, Tag, TagAlias, TextField, file_dates, qt)


def tagstudio_seems_open(library_dir: Path) -> bool:
    """Whether TagStudio probably has this library open: SQLite keeps the -wal file beside the
    database until the last program closes it (or if one crashed). Without WAL (e.g. on a network
    share) there's no such sign, so then it's always "maybe"."""
    db = library_db_path(library_dir)
    if db.with_name(db.name + "-wal").exists():
        return True
    with db.open("rb") as f:
        return f.read(100)[18:20] != b"\x02\x02"


# --------------------------------------------------------------------------- a library, through TagStudio's code (M3)


@dataclass(frozen=True)
class TsTag:
    """A tag as TagStudio has it."""

    id: int
    name: str
    shorthand: str | None  # TagStudio's window saves a missing one as "": both are None here
    aliases: frozenset[str]
    parents: frozenset[int]
    disambiguation: int | None
    category: bool


@dataclass(frozen=True)
class TsField:
    """A field of an entry. `source` is TagStudio's own object, needed to change or remove it."""

    name: str
    value: str
    is_text: bool
    source: object = field(compare=False, repr=False)


@dataclass(frozen=True)
class TsEntry:
    """A file's entry as TagStudio has it."""

    id: int
    path: str  # relative to the library, "/" separators, accents in one spelling (NFC)
    filename: str  # TagStudio's own column for sorting by file name
    tags: frozenset[int]
    fields: tuple[TsField, ...]


@dataclass(frozen=True)
class NewEntry:
    """A file to add to TagStudio, complete with its tags and fields."""

    path: str
    tags: frozenset[int]
    fields: dict[str, str]


class TagStudioError(ChatlibError):
    """TagStudio refused something chatlib asked for."""


ENTRY_BATCH = 500  # entries per call: a file TagStudio added meanwhile makes it refuse the whole call


class OpenLibrary:
    """One library, opened with TagStudio's own code (A3). Use with `with`.

    Every call waits a few seconds when TagStudio's window is writing. Several of TagStudio's
    functions don't say whether they worked, so the caller reads the library again afterwards.
    """

    def __init__(self, code: TagStudioCode, library_dir: Path) -> None:
        self.code = code
        self.library_dir = library_dir
        self.lib = code.Library()

    def __enter__(self) -> OpenLibrary:
        from sqlalchemy import event

        try:
            result = self.call("open the library", lambda: self.lib.open_library(self.library_dir))
        except BaseException:
            self.lib.close()
            raise
        if not result.success:
            raise TagStudioError(f"TagStudio can't open {self.library_dir}: {result.error_description}")

        def wait_less(connection: sqlite3.Connection, _record: object) -> None:
            connection.execute(f"PRAGMA busy_timeout = {int(WAIT_SECONDS * 1000 / 5)}")  # TagStudio's own: 60 s

        event.listen(self.lib.engine, "connect", wait_less)
        self.lib.engine.dispose()  # drop the connections made before the listener was there
        return self

    def __exit__(self, *_exc: object) -> None:
        self.lib.close()

    def call(self, what: str, action: Callable[[], Any]) -> Any:
        """Run one of TagStudio's functions; again for a few seconds while its window holds the database."""
        from sqlalchemy.exc import DBAPIError, SQLAlchemyError

        deadline = time.monotonic() + WAIT_SECONDS
        while True:
            try:
                return action()
            except (DBAPIError, sqlite3.OperationalError) as e:
                if not re.search(r"locked|busy", str(e)):
                    raise TagStudioError(f"TagStudio couldn't {what}: {getattr(e, 'orig', None) or e}") from e
                if time.monotonic() >= deadline:
                    raise LockedError(
                        f"TagStudio is busy writing to this library, so chatlib couldn't {what}: try again in a moment"
                    ) from e
                time.sleep(WAIT_PAUSE)
            except SQLAlchemyError as e:
                raise TagStudioError(f"TagStudio couldn't {what}: {type(e).__name__}: {e}") from e

    # ---- reading

    def tags(self) -> dict[int, TsTag]:
        def read() -> dict[int, TsTag]:
            found = {}
            for tag_id in self.lib.search_tags(""):  # every tag
                t = self.lib.get_cached_tag(tag_id)
                aliases = frozenset(nfc(a) for a in t.aliases if a.strip())
                found[t.id] = TsTag(
                    t.id, nfc(t.name), nfc(t.shorthand or "") or None, aliases, frozenset(t.parent_ids),
                    t.disambiguation_id, bool(t.is_category),
                )  # fmt: skip
            return found

        return self.call("read its tags", read)

    def entry_paths(self) -> dict[int, str]:
        """Every entry's id and path."""
        return self.call("read its entries", lambda: {e.id: nfc(e.path.as_posix()) for e in self.lib.all_entries()})

    def entries(self, ids: Iterable[int]) -> dict[int, TsEntry]:
        """These entries with their tags and fields; an id that's gone is left out."""
        ids = sorted(set(ids))

        def read(part: list[int]) -> dict[int, TsEntry]:
            found = {}
            for e in self.lib.get_entries_full(part):
                texts = sorted(e.text_fields, key=lambda f: f.id)
                fields = [TsField(nfc(f.name), nfc(f.value or ""), True, f) for f in texts]
                fields += [TsField(nfc(f.name), str(f.value or ""), False, f) for f in e.datetime_fields]
                tags = frozenset(t.id for t in e.tags)
                found[e.id] = TsEntry(e.id, nfc(e.path.as_posix()), nfc(e.filename), tags, tuple(fields))
            return found

        out: dict[int, TsEntry] = {}
        for start in range(0, len(ids), 5000):
            part = ids[start : start + 5000]
            out.update(self.call("read its entries", lambda part=part: read(part)))
        return out

    # ---- tags

    def add_tag(
        self,
        name: str,
        *,
        shorthand: str | None = None,
        aliases: Iterable[str] = (),
        parents: Iterable[int] = (),
        disambiguation: int | None = None,
        category: bool = False,
    ) -> int:
        """Make a tag with everything in one step; returns its id (`ts_id`)."""

        def add() -> object:  # new objects at every try: TagStudio's can't be used again after an error
            new = self.code.Tag(name, shorthand=shorthand, disambiguation_id=disambiguation, is_category=category)
            return self.lib.add_tag(new, parent_ids=set(parents), aliases=[self.code.TagAlias(a) for a in aliases])

        made = self.call(f"make the tag {name!r}", add)
        if made is None:
            raise TagStudioError(f"TagStudio refused the tag {name!r}: {self.last_message()}")
        return made.id

    def change_tag(self, tag_id: int, changes: dict[str, object]) -> None:
        """Change some of a tag's name, shorthand, category, disambiguation (id), parents (ids) and
        aliases. Its colour, icon, hidden flag and category exclusions stay as they are."""

        def change() -> None:
            tag = self.lib.get_tag(tag_id)  # fresh at every try
            if tag is None:
                return
            columns = {"name": "name", "shorthand": "shorthand", "category": "is_category", "disambiguation": "disambiguation_id"}
            for key, column in columns.items():
                if key in changes:
                    setattr(tag, column, changes[key])
            aliases = None
            if "aliases" in changes:
                # TagStudio drops an alias when it gets a new object for a name the tag has already (tested)
                have = {nfc(a.name): a for a in tag.aliases}
                aliases = [have.get(a) or self.code.TagAlias(a, tag_id=tag_id) for a in changes["aliases"]]
            self.lib.update_tag(tag, parent_ids=set(changes["parents"]) if "parents" in changes else None, aliases=aliases)

        self.call(f"change tag {tag_id}", change)

    # ---- entries

    def add_entries(self, new: list[NewEntry]) -> None:
        """Add files with their tags and fields, a batch at a time, each batch in one step.

        Not every batch has to work: when TagStudio's window has added one of the files meanwhile,
        TagStudio refuses the batch, and the caller sees that when it reads the library again.
        """
        for start in range(0, len(new), ENTRY_BATCH):
            batch = new[start : start + ENTRY_BATCH]

            def add(batch: list[NewEntry] = batch) -> list[int]:
                # All tags from one read (TagStudio can't store two different objects for one tag
                # together), and a new read for every call: after a refused one they can't be used again
                tags = {t.id: t for t in self.lib.tags}
                entries = []
                for n in batch:
                    fields = [self._text_field(name, value) for name, value in n.fields.items()]
                    dates = self.code.file_dates((self.library_dir / n.path).stat())
                    entry = self.code.Entry(path=Path(n.path), fields=fields, date_added=dt.datetime.now(), **dates)
                    entry.tags = {tags[t] for t in n.tags}
                    entries.append(entry)
                return self.lib.add_entries(entries)

            self.call("add chats", add)

    def move_entry(self, entry_id: int, path: str) -> None:
        """Point an entry at its renamed file; tags and fields stay (II1). Does nothing if another
        entry has that path; TagStudio also says no when the entry has it already."""
        moved = self.call(f"rename entry {entry_id}", lambda: self.lib.update_entry_path(entry_id, Path(path)))
        if moved or self.lib.get_entry_id_from_path(Path(path)) == entry_id:
            self.fix_filename(entry_id, path)

    def fix_filename(self, entry_id: int, path: str) -> None:
        """Set the entry's file name column, which TagStudio forgets when a path changes (tested):
        sorting by file name would go on using the old name. The value is what TagStudio's own Entry
        class gives a new entry, and it's written through that class."""
        from sqlalchemy import update
        from sqlalchemy.orm import Session

        Entry = self.code.Entry  # noqa: N806
        fresh = Entry(path=Path(path), fields=[])

        def fix() -> None:
            with Session(self.lib.engine) as session:
                values = {"filename": fresh.filename, "suffix": fresh.suffix}
                session.execute(update(Entry).where(Entry.id == entry_id).values(**values))
                session.commit()

        self.call(f"rename entry {entry_id}", fix)

    def merge_entries(self, from_id: int, into_id: int) -> None:
        """Move one entry's tags and fields into another and remove the first."""

        def merge() -> None:
            source, target = self.lib.get_entry_full(from_id), self.lib.get_entry_full(into_id)
            if source is not None and target is not None:
                self.lib.merge_entries(source, target)

        self.call(f"merge entry {from_id} into {into_id}", merge)

    def remove_entries(self, ids: list[int]) -> None:
        self.call("remove chats", lambda: self.lib.remove_entries(list(ids)))

    def refresh_file_dates(self, entries: list[tuple[int, str]]) -> None:
        """Store the files' sizes and dates again after their content was rewritten."""
        self.call("read file dates", lambda: self.lib.refresh_entries_stats(entries))

    def tag_entries(self, tag_id: int, entry_ids: Iterable[int]) -> None:
        self.call("tag chats", lambda: self.lib.add_tags_to_entries(sorted(entry_ids), tag_id))

    def untag_entries(self, tag_id: int, entry_ids: Iterable[int]) -> None:
        self.call("untag chats", lambda: self.lib.remove_tags_from_entries(sorted(entry_ids), tag_id))

    # ---- fields

    def _text_field(self, name: str, value: str) -> object:
        """Long texts and texts with line breaks get TagStudio's multi-line box, which keeps them whole."""
        return self.code.TextField(name=name, value=value, is_multiline="\n" in value or len(value) > 120)

    def add_field(self, entry_id: int, name: str, value: str) -> None:
        self.call("add a field", lambda: self.lib.add_field_to_entries(entry_id, self._text_field(name, value)))

    def change_field(self, entry_id: int, old: TsField, value: str) -> None:
        """Change a field in place. Never remove and add: TagStudio uses a removed field's number
        again, and its window could then change the wrong chat's field (tested)."""
        new = self._text_field(old.name, value)
        self.call(
            "change a field",
            lambda: self.lib.update_text_field(entry_id, old.source, old.source.name, value, new.is_multiline),
        )

    def remove_field(self, entry_id: int, old: TsField) -> None:
        self.call("remove a field", lambda: self.lib.remove_entry_field(old.source, [entry_id]))

    def last_message(self) -> str:
        return TAGSTUDIO_LOG[-1].splitlines()[0][:300] if TAGSTUDIO_LOG else "no reason given"


def make_tagstudio_library(code: TagStudioCode, library_dir: Path) -> None:
    """Make an empty TagStudio library, with TagStudio's own code.

    It's made inside .chatlib/ first and then moved into place in one step, so a crash can't leave
    half a library.
    """
    with tempfile.TemporaryDirectory(dir=library_dir / CHATLIB_DIR, prefix="new-", ignore_cleanup_errors=True) as tmp:
        with OpenLibrary(code, Path(tmp)):
            pass
        os.replace(Path(tmp) / TAGSTUDIO_DIR, library_dir / TAGSTUDIO_DIR)


# --------------------------------------------------------------------------- init (M2)

# What a folder may already hold when init makes it a library: chatlib's and TagStudio's own things,
# and the files Windows puts everywhere.
LIBRARY_ITEMS = {CHATS_FILE, TAGS_FILE, CHATS_DIR, CHATLIB_DIR, TAGSTUDIO_DIR, "tag-conventions.md", "desktop.ini"}


def default_settings(compat: dict) -> dict:
    """A first settings.json for this computer (`init` writes it if it's missing)."""
    # Windows: TagStudio's installer puts the app in %LOCALAPPDATA%\Programs\TagStudio
    local = os.environ.get("LOCALAPPDATA") or "C:/Users/<your user name>/AppData/Local"
    return {
        "format": FORMAT,
        "library_dir": None,
        "dev_library_dir": "dev-libraries/dev-1",
        "app_install_dir": (Path(local) / "Programs" / "TagStudio").as_posix(),
        "source_root": "tagstudio-src",
        "venv_root": ".venvs",
        "active": compat["tested"][0]["release_tag"],
    }


def make_missing_settings(base_dir: Path) -> str | None:
    """Write a first settings.json if there is none; returns what to tell the user about it."""
    path = base_dir / SETTINGS_FILE
    if path.exists():
        return None
    compat = read_json(base_dir / COMPAT_FILE)
    problems = validate_compat(compat)
    if problems or not compat["tested"]:
        raise CheckStop(problem_list(f"Can't make {SETTINGS_FILE}", problems or [f"{COMPAT_FILE} lists no tested release"]))
    write_json(path, default_settings(compat))
    return f"{SETTINGS_FILE} with this computer's usual paths: check them ({path})"


def add_ts_ignore_line(library_dir: Path, report: Report) -> None:
    """Tell TagStudio to leave .chatlib/ alone. Only ever adds the line; the rest stays as it is.

    Done before .chatlib/ is made: files TagStudio has indexed once stay in the library, also when
    a pattern for them is added later (tested)."""
    path = library_dir / TAGSTUDIO_DIR / TS_IGNORE
    if ts_ignore_has_chatlib(library_dir):
        report.add("OK", f"{TAGSTUDIO_DIR}/{TS_IGNORE} lists {CHATLIB_DIR} already")
        return
    old = path.read_bytes() if path.exists() else b""
    eol = b"\r\n" if b"\r\n" in old else b"\n"
    gap = b"" if not old or old.endswith(b"\n") else eol
    new = old + gap + b"# chatlib's lock file and backups" + eol + CHATLIB_DIR.encode() + eol
    write_file(path, new)
    report.add("MADE", f"{CHATLIB_DIR} line in {TAGSTUDIO_DIR}/{TS_IGNORE}")


def check_init_folder(library_dir: Path, *, make_parents: bool) -> None:
    """Refuse folders init must not turn into a library: a typing mistake could hit any folder."""
    if library_dir.exists() and not library_dir.is_dir():
        raise UsageError(f"{library_dir} is a file, not a folder")
    if not library_dir.exists():
        if not make_parents and not library_dir.parent.is_dir():
            raise UsageError(f"{library_dir.parent} doesn't exist: make it first, or check the path")
        return
    if (library_dir / TAGSTUDIO_DIR).is_dir() or (library_dir / CHATS_FILE).is_file():
        return
    others = sorted(p.name for p in list_folder(library_dir) if p.name.lower() not in {x.lower() for x in LIBRARY_ITEMS})
    if others:
        raise UsageError(
            f"{library_dir} holds other files ({', '.join(others[:5])}{', ...' if len(others) > 5 else ''}) and isn't a"
            " TagStudio library: init would turn the whole folder into one. Use an empty folder, or open this one"
            " once in TagStudio first."
        )


def run_init(base_dir: Path = SCRIPT_DIR, *, dev: bool = False, library: str | os.PathLike | None = None) -> Report:
    """`chatlib.py init`: make what's missing in a library, never overwrite anything."""
    report = Report()
    made = make_missing_settings(base_dir)
    if made:
        report.add("MADE", made)
    files = load_files(base_dir)
    library_dir = resolve_library(files, dev=dev, library=library, for_write=True)
    check_init_folder(library_dir, make_parents=dev)
    has_library = library_db_path(library_dir).is_file()
    if not has_library and (library_dir / TAGSTUDIO_DIR).exists():
        raise CheckStop(
            f"{library_dir / TAGSTUDIO_DIR} exists but has no database (ts_library.sqlite): open the folder once in"
            " TagStudio, or remove that folder, then run init again. Nothing was changed."
        )
    leave_out = ("catalog",) if has_library else ("library", "catalog")
    if not check_first(report, base_dir, library=library_dir, leave_out=leave_out):
        return report
    load_catalog(library_dir, missing_ok=True)  # files that exist must be valid, before anything is made

    def make_folder(name: str) -> None:
        if not (library_dir / name).is_dir():
            (library_dir / name).mkdir()
            report.add("MADE", f"{name}/")

    if not library_dir.exists():
        library_dir.mkdir(parents=True)
        report.add("MADE", f"folder {files.show(library_dir)}")
    if has_library:
        add_ts_ignore_line(library_dir, report)  # before .chatlib/ exists: see there
    make_folder(CHATLIB_DIR)
    with library_lock(library_dir, "init"):
        if not has_library:
            active = find_release(files.compat, files.settings["active"])
            code = load_tagstudio(source_dir_of(files, active), active["app_version"], active["db_version"])
            make_tagstudio_library(code, library_dir)
            report.add("MADE", f"TagStudio library (database version {read_library_db_version(library_dir)})")
            add_ts_ignore_line(library_dir, report)
        make_folder(CHATS_DIR)
        for name, document in Catalog().documents().items():
            if (library_dir / name).exists():
                continue
            write_file(library_dir / name, catalog_text(document).encode("utf-8"), library_dir / CHATLIB_DIR)
            report.add("MADE", f"{name} (empty)")
        catalog = load_catalog(library_dir)
    report.add("OK", f"{CHATS_FILE}: {len(catalog.chats)} chats; {TAGS_FILE}: {len(catalog.tags)} tags")
    report.result = f"library ready: {files.show(library_dir)}"
    return report


# --------------------------------------------------------------------------- check


def source_dir_of(files: Files, entry: dict) -> Path:
    return files.path(files.settings["source_root"]) / entry["source_dir"]


def venv_dir_of(files: Files, entry: dict) -> Path:
    return files.path(files.settings["venv_root"]) / entry["release_tag"]


def verify_source(files: Files, entry: dict) -> tuple[str, list[str]]:
    """The release's offline source copy has the tested app and DB versions."""
    source_dir = source_dir_of(files, entry)
    version, db = read_source_versions(source_dir)
    where = files.show(source_dir)
    if not same_version(version, entry["app_version"]):
        raise CheckStop(
            f"Source copy {where} is TagStudio {version}, but {COMPAT_FILE} lists"
            f" {entry['release_tag']} as {entry['app_version']}"
        )
    if db != entry["db_version"]:
        raise CheckStop(
            f"Source copy {where} has DB_VERSION {db}, but {COMPAT_FILE} lists"
            f" {entry['db_version']} for {entry['release_tag']}"
        )
    return f"source {where}: version {version}, DB_VERSION {db}", []


_SHELL_SPECIAL = ("$", "`")  # expanded inside "..." by PowerShell (and by Git Bash)


def quote_path(path: Path) -> str:
    """A path for a printed command, with '/' separators (so it never ends in a backslash before
    its closing quote, X4).

    Normally in "...", which PowerShell, cmd and Git Bash all read the same way. But inside
    "..." PowerShell and Git Bash expand $name and backticks, so a path holding $ or ` goes in
    '...' instead, where both take it literally; a ' inside is doubled, as PowerShell wants.
    """
    text = path.as_posix()
    if any(c in text for c in _SHELL_SPECIAL):
        # PowerShell: '...' is literal there and in Git Bash, but cmd doesn't know '...', so such
        # a command works in PowerShell (this project's shell) and Git Bash, not cmd. A path with
        # both $ and ' would lose its ' in Git Bash (PowerShell's '' doubling): very rare.
        return "'" + text.replace("'", "''") + "'"
    # Windows: cmd still expands %NAME% inside "..." when NAME is a set variable (rare in paths).
    return f'"{text}"'


def reinstall_command(venv_dir: Path, source_dir: Path) -> str:
    """X4: one line that works in PowerShell, cmd and Git Bash (a command can't start with a quoted
    path in PowerShell). '/' separators, so a path never ends in a backslash before its quote."""
    # Windows: "py -3.14" is the Windows launcher (elsewhere: python3.14 -m pip ...).
    return (
        f"py -3.14 -m pip --python {quote_path(venv_python(venv_dir))} install --no-deps -e {quote_path(source_dir)}"
    )


def verify_venv(files: Files, entry: dict) -> tuple[str, list[str]]:
    """The release's venv (Q3-b) has TagStudio installed from that source copy."""
    venv_dir, source_dir = venv_dir_of(files, entry), source_dir_of(files, entry)
    version, installed_from, editable = read_venv_tagstudio(venv_dir)
    where = files.show(venv_dir)
    reinstall = "Reinstall it: " + reinstall_command(venv_dir, source_dir)
    if not same_path(installed_from, source_dir):
        raise CheckStop(f"venv {where} has TagStudio from {installed_from}, not from {source_dir}. {reinstall}")
    if not same_version(version, entry["app_version"]):
        raise CheckStop(f"venv {where} has TagStudio {version}, not {entry['app_version']}. {reinstall}")
    warnings = [] if editable else [f"venv {where}: TagStudio is installed as a copy, not editable (-e). {reinstall}"]
    return f"venv {where}: TagStudio {version}, installed from that source", warnings


def release_problems(files: Files, entry: dict) -> list[str]:
    """What keeps a tested release from being used on this computer: its source copy or venv."""
    problems = []
    for verify in (verify_source, verify_venv):
        try:
            verify(files, entry)
        except CheckStop as e:
            problems.append(str(e))
    return problems


def switch_active(report: CheckReport, files: Files, app_version: str | None, release: str) -> bool:
    """--set-active (K2a): point settings.json -> active at another tested release, never an untested one."""
    current = files.settings["active"]
    if release == current:
        report.add("NOTE", f"--set-active: {release} is the active release already")
        return True
    entry = find_release(files.compat, release)
    if entry is None:
        report.stop(
            f"--set-active {release}: not in {COMPAT_FILE} -> tested."
            " chatlib never switches to an untested release (K2a)."
        )
        return False
    if app_version is None or not same_version(entry["app_version"], app_version):
        report.stop(
            f"--set-active {release}: that release is TagStudio {entry['app_version']},"
            f" but the installed app is {app_version or 'unknown'}"
        )
        return False
    problems = release_problems(files, entry)
    if problems:
        report.stop(f"--set-active {release}: not ready on this computer:\n" + "\n".join(f"- {p}" for p in problems))
        return False
    files.settings["active"] = release
    try:
        files.save_settings()
    except OSError as e:
        files.settings["active"] = current
        report.stop(f"--set-active {release}: can't save {SETTINGS_FILE} ({e}); the active release stays {current}")
        return False
    report.add("OK", f"active release switched: {current} -> {release} ({SETTINGS_FILE})")
    if files.state["fallback"] is not None:
        files.state["fallback"] = None
        report.add("NOTE", "fallback confirmation removed: a tested release is active now")
    return True


def _way_back(active: dict, library_dir: Path, *, reinstall: bool = True) -> str:
    """Q2-b: the manual way back, printed but never done by chatlib (X5: in a safe order)."""
    tagstudio = library_dir / ".TagStudio"
    first = (
        f"reinstall TagStudio {active['app_version']} (release {active['release_tag']}), then " if reinstall else ""
    )
    return (
        f"go back by hand: {first}close TagStudio; move ts_library.sqlite and its -wal and -shm files (if any) out of"
        f" {tagstudio} and keep them; copy TagStudio's own pre-upgrade backup"
        f" {tagstudio / 'backups'}/ts_library_backup_<date>.sqlite in as ts_library.sqlite."
        " chatlib never does this itself."
    )


def _new_release_steps(files: Files, tag: str, rerun: str) -> str:
    """K2a: the steps before chatlib may switch to a TagStudio release it hasn't tested yet."""
    s = files.settings
    return (
        f'1. get its source copy: the release\'s "Source code (zip)" from {RELEASES_PAGE},'
        f" unzipped as {s['source_root']}/{tag}/\n"
        f"2. build its venv {s['venv_root']}/{tag}/ and pass both P2 tests there, with real Qt and"
        " with the stand-in (by hand until `chatlib.py test` exists, M6)\n"
        f"3. add the release to {COMPAT_FILE} -> tested\n"
        f"4. {files.command('check --set-active ' + tag + rerun)}"
    )


def apply_rules(
    report: CheckReport,
    files: Files,
    app_version: str,
    active: dict,
    library_dir: Path | None,
    library_db: int | None,
    *,
    accept_fallback: str | None,
    today: dt.date,
    rerun: str,
) -> None:
    """May chatlib write with the active release's code? Rules: research §9, K2a, Q2.

    accept_fallback is the app version given with --accept-fallback (X2): it confirms the
    fallback only for that version, so a TagStudio update between two runs can't slip through.
    """
    tag, db = active["release_tag"], active["db_version"]
    state = files.state

    if same_version(app_version, active["app_version"]):
        if state["fallback"] is not None:
            state["fallback"] = None
            report.add("NOTE", "fallback confirmation removed: the installed app is the active release again")
        if accept_fallback is not None:
            report.add("NOTE", "--accept-fallback not needed: the installed app is the active release")
        if library_dir is None:
            report.add("OK", f"app {app_version} = active release {tag}")
        elif library_db == db:
            report.add("OK", f"versions match: app {app_version} = release {tag}, library database {library_db} = {db}")
        elif library_db > db:
            # X5: name the tested release that matches the newer database, if there is one
            newer = next((e for e in files.compat["tested"] if e["db_version"] == library_db), None)
            if newer is not None:
                forward = (
                    f"release {newer['release_tag']} is tested with database {library_db}: install TagStudio"
                    f" {newer['app_version']}, then run:\n  {files.command('check --set-active ' + newer['release_tag'] + rerun)}"
                )
            else:
                forward = (
                    f"no tested release uses database {library_db} yet: test the TagStudio release that saved it"
                    f" (steps:\n{_new_release_steps(files, '<release tag>', rerun)})\nand install its app before step 4"
                )
            report.stop(
                f"The library's database is version {library_db}, newer than {db} (release {tag}):"
                f" a newer TagStudio saved it, and old code must never write a newer database.\n"
                f"Ways forward: {forward}\n"
                f"Or {_way_back(active, library_dir, reinstall=False)}"
            )
        else:
            report.stop(
                f"The library's database is version {library_db}, older than {db} (release {tag}): TagStudio's code"
                f" would upgrade it. Open the library once in TagStudio {app_version} (it upgrades it and saves its"
                f" own backup in .TagStudio/backups/), then run check again."
            )
        return

    # K2a: the installed app isn't the active release (TagStudio was updated, or changed back).
    header = (
        f"TagStudio {app_version} is installed, but the active release is {tag}"
        f" (app {active['app_version']}, DB {db})."
    )
    if accept_fallback is not None and not same_version(accept_fallback, app_version):
        report.stop(
            f"--accept-fallback {accept_fallback}: the installed app is TagStudio {app_version}, so nothing was"
            " confirmed. A fallback is confirmed only for the app version check names."
        )
        accept_fallback = None
    match = next((e for e in files.compat["tested"] if same_version(e["app_version"], app_version)), None)
    if match is not None:
        problems = release_problems(files, match)
        if not problems:
            report.stop(
                f"{header}\nRelease {match['release_tag']} is tested with this app. Switch to it with:\n"
                f"  {files.command('check --set-active ' + match['release_tag'] + rerun)}"
            )
            if accept_fallback is not None:
                report.add("NOTE", "--accept-fallback not used: switch to the tested release instead")
            return
        s = files.settings
        report.add(
            "NOTE",
            f"Release {match['release_tag']} is tested with TagStudio {app_version}, but not ready on this computer:\n"
            + "\n".join(f"- {p}" for p in problems)
            + f"\nTo get it ready (N2):\n1. its source copy as {s['source_root']}/{match['source_dir']}/\n"
            f"2. its venv {s['venv_root']}/{match['release_tag']}/, with that source installed editable"
            " (by hand until `chatlib.py test` exists, M6)\n"
            f"3. {files.command('check --set-active ' + match['release_tag'] + rerun)}",
        )
        until = f"release {match['release_tag']} is ready on this computer"
    else:
        report.add(
            "NOTE",
            f"TagStudio {app_version} is not tested with chatlib yet. Before switching to it (K2a):\n"
            + _new_release_steps(files, "<release tag>", rerun),
        )
        until = f"TagStudio {app_version} is tested"

    # Q2: meanwhile, may chatlib keep using the active release?
    fallback = state["fallback"]
    recorded = (
        fallback is not None and same_version(fallback["app_version"], app_version) and fallback["release"] == tag
    )
    if library_dir is None:
        if recorded:
            report.stop(
                f"{header} A fallback is recorded for libraries at database {fallback['db_version']}:"
                " choose a library (--dev or --library) to confirm it applies."
            )
        else:
            report.stop(
                f"{header} Choose a library (--dev or --library) to see whether chatlib may keep using {tag} (Q2)."
            )
        return
    if library_db == db:
        if recorded and fallback["db_version"] == library_db:
            report.add(
                "WARN",
                f"{header}\nFallback in use (confirmed on {fallback['date']}): the library's database is unchanged"
                f" ({db}), so chatlib keeps using {tag}. Probably safe, but untested.",
            )
            if accept_fallback is not None:
                report.add("NOTE", f"--accept-fallback not needed: confirmed already on {fallback['date']}")
        elif accept_fallback is not None:
            state["fallback"] = {
                "app_version": app_version,
                "db_version": library_db,
                "release": tag,
                "date": today.isoformat(),
            }
            report.add(
                "WARN",
                f"{header}\nFallback confirmed for TagStudio {app_version} + database {db} (saved in {STATE_FILE}):"
                f" chatlib keeps using {tag}, with this warning on every run. Probably safe, but untested.",
            )
        else:
            report.stop(
                f"{header}\nThe library's database is unchanged ({db}), so chatlib may keep using {tag} until"
                f" {until}: probably safe, but untested (Q2). To confirm once for"
                f" TagStudio {app_version} + database {db}:\n"
                f"  {files.command('check --accept-fallback ' + app_version + rerun)}"
            )
        return
    if accept_fallback is not None:
        report.add("NOTE", "--accept-fallback can't be used: the library's database changed")
    if library_db > db:
        report.stop(
            f"Writes blocked. {header} The library's database is now version {library_db}, and old code must never"
            f" write a newer database (Q2).\nWays forward: make chatlib support TagStudio {app_version} (steps above).\n"
            f"Or {_way_back(active, library_dir)}"
        )
    else:
        report.stop(
            f"{header} The library's database ({library_db}) is older than {db}: release {tag}'s code would upgrade it."
        )


def lookup_releases(
    report: CheckReport,
    files: Files,
    app_version: str | None,
    *,
    offline: bool,
    online: bool,
    today: dt.date,
    fetch: Callable[[], list],
) -> None:
    """research §9 steps 5-6: newer TagStudio releases on GitHub, at most once a day (N4)."""
    last = files.state["last_check"]
    fresh = False
    if offline:
        report.add("SKIP", "GitHub release lookup (--offline)")
        seen = last["latest_release_seen"] if last else None
    elif not online and last is not None and last["date"] == today.isoformat():
        answered = "GitHub answered" if last["online"] else "GitHub wasn't reached"
        report.add("SKIP", f"GitHub release lookup: done today already ({answered}); --online looks again")
        seen = last["latest_release_seen"]
    else:
        earlier = last["latest_release_seen"] if last else None
        try:
            newest = newest_release(fetch())
        except (OSError, ValueError, http.client.HTTPException) as e:
            # X6 (N4): keep the release seen earlier, and still note it below
            files.state["last_check"] = {"date": today.isoformat(), "online": False, "latest_release_seen": earlier}
            if isinstance(e, urllib.error.HTTPError):
                problem = f"GitHub answered with an error (HTTP {e.code} {e.reason})"
            elif isinstance(e, ValueError):
                problem = f"GitHub's answer couldn't be read ({e})"
            else:
                problem = f"GitHub wasn't reached ({e})"
            report.add("NOTE", f"{problem}: no release lookup; next try tomorrow, or now with --online")
            seen = earlier
        else:
            seen = newest[0] if newest else None
            if seen is None:
                report.add("NOTE", "GitHub answered, but with no release tag chatlib can read")
                seen = earlier  # X6: an unreadable answer doesn't erase what was seen before
            else:
                fresh = True
            files.state["last_check"] = {"date": today.isoformat(), "online": True, "latest_release_seen": seen}
    if seen is not None and app_version is not None and is_newer(seen, app_version):
        s = files.settings
        report.add(
            "NOTE",
            f"A newer TagStudio release exists: {seen} (installed: {app_version}). Update when you choose; until then"
            " chatlib keeps using the offline copy. To update safely:\n"
            f'1. get its "Source code (zip)" from {RELEASES_PAGE}/tag/{seen}, unzipped as {s["source_root"]}/{seen}/\n'
            f"2. build {s['venv_root']}/{seen}/, pass both P2 tests there (by hand until `chatlib.py test`, M6) and add"
            f" the release to {COMPAT_FILE} -> tested\n"
            "3. install the new TagStudio app\n"
            f"4. {files.command('check --set-active ' + seen)}",
        )
    elif fresh:
        # X6: "not older" only when both versions were read and compared
        if app_version is not None and version_key(app_version) is not None and version_key(seen) is not None:
            report.add("OK", f"GitHub: newest release {seen}; the installed app is not older")
        else:
            report.add("NOTE", f"GitHub: newest release {seen}; the installed app's version couldn't be compared with it")


def check_catalog(report: CheckReport, library_dir: Path) -> None:
    """The library's chat.json and tags.json are valid (M2)."""
    if not any((library_dir / name).exists() for name in (CHATS_FILE, TAGS_FILE)):
        report.add("SKIP", f"{CHATS_FILE} and {TAGS_FILE}: not in this library yet (`init` makes them)")
        return
    try:
        catalog = load_catalog(library_dir)
    except CheckStop as e:
        report.stop(str(e))
        return
    report.add("OK", f"{CHATS_FILE} ({len(catalog.chats)} chats) and {TAGS_FILE} ({len(catalog.tags)} tags) are valid")


def check_first(report: Report, base_dir: Path, **options: object) -> bool:
    """`check` before a command that writes: only its warnings and stops are shown. It never uses
    the internet, so a slow or lost connection can't delay a write."""
    check = run_check(base_dir, offline=True, **options)
    for status, text in check.lines:
        if status in ("WARN", "STOP"):
            report.add(status, text)
    report.exit_code = check.exit_code
    if check.exit_code != EXIT_OK:
        report.result = f"{check.verdict()}. Nothing was changed."
        return False
    return True


def rerun_flags(dev: bool, library_dir: Path | None, library_given: bool) -> str:
    """The library flag to repeat in suggested commands. X4: the full library path with '/'
    separators, so a trailing backslash can never escape the closing quote."""
    if dev:
        return " --dev"
    if library_given and library_dir is not None:
        return f" --library {quote_path(library_dir)}"
    return ""


def run_check(
    base_dir: Path = SCRIPT_DIR,
    *,
    dev: bool = False,
    library: str | os.PathLike | None = None,
    offline: bool = False,
    online: bool = False,
    set_active: str | None = None,
    accept_fallback: str | None = None,
    today: dt.date | None = None,
    fetch: Callable[[], list] | None = None,
    leave_out: Iterable[str] = (),
) -> CheckReport:
    """`chatlib.py check` (design §5, research §9). Standard library only: never imports TagStudio.

    accept_fallback: the app version given with --accept-fallback (X2), or None.
    leave_out: for `init`, which makes what is missing: "library" (no TagStudio library yet) and
    "catalog" (chat.json and tags.json).

    Order: chatlib's files -> app version -> [--set-active] -> active release is tested ->
    its source copy -> its venv -> library database (read-only) -> .ts_ignore -> chat.json and
    tags.json -> rules (research §9, K2a, Q2) -> GitHub release lookup. state.json is written only
    when something in it changed.
    """
    today = today or dt.date.today()
    report = CheckReport()

    # 1. chatlib's own files are valid
    try:
        files = load_files(base_dir)
    except CheckStop as e:
        report.stop(str(e))
        return report
    state_before = json.dumps(files.state, sort_keys=True)
    library_dir = None if "library" in leave_out else resolve_library(files, dev=dev, library=library)
    not_yet = "" if files.state_on_disk else " (not written yet)"
    report.add("OK", f"{SETTINGS_FILE}, {COMPAT_FILE} and {STATE_FILE}{not_yet} are valid")

    # 2. the installed app's version
    app_version = None
    app_dir = files.path(files.settings["app_install_dir"])
    try:
        app_version = find_app_version(app_dir)
        report.add("OK", f"TagStudio app {app_version} ({app_dir})")
    except CheckStop as e:
        report.stop(str(e))

    # K2a: --set-active switches to another tested release; the normal checks then run on it
    if set_active is not None and not switch_active(report, files, app_version, set_active):
        return _finish(report, files, state_before)

    # 3. the active release is tested (K1); 4. its source copy; 5. its venv (Q3-b)
    active = find_release(files.compat, files.settings["active"])
    if active is None:
        report.stop(
            f"{SETTINGS_FILE} -> active is {files.settings['active']!r}, which isn't in {COMPAT_FILE} -> tested (K1)"
        )
    else:
        runs = len(active["runs"])
        report.add(
            "OK",
            f"active release {active['release_tag']} is tested (app {active['app_version']},"
            f" DB {active['db_version']}, {runs} test run{'' if runs == 1 else 's'})",
        )
        for verify in (verify_source, verify_venv):
            try:
                text, warnings = verify(files, active)
                report.add("OK", text)
                for warning in warnings:
                    report.add("WARN", warning)
            except CheckStop as e:
                report.stop(str(e))

    # 6. the library's database version, read-only; 7. .chatlib in .ts_ignore
    library_db = None
    if library_dir is None:
        report.add(
            "SKIP",
            f"library: none chosen ({SETTINGS_FILE} -> library_dir stays empty until go-live);"
            " --dev or --library <folder> checks one",
        )
    else:
        try:
            db_path = library_db_path(library_dir)
            had_wal = db_path.with_name(db_path.name + "-wal").exists()
            library_db = read_library_db_version(library_dir)
            how = (
                "read-only; a -wal file exists, so SQLite may create or update its -shm index, nothing else"
                if had_wal
                else "read-only, nothing changed"
            )
            report.add("OK", f"library {files.show(library_dir)}: database version {library_db} ({how})")
        except CheckStop as e:
            made_later = " (the dev library is made by `init --dev`)" if dev and not library_dir.exists() else ""
            report.stop(f"{e}{made_later}")
        if library_db is not None:
            listed = ts_ignore_has_chatlib(library_dir)
            consequence = "TagStudio would index .chatlib/ (`init` adds the line, M2)"
            if listed is None:
                report.add("WARN", f"the library has no readable .TagStudio/.ts_ignore: {consequence}")
            elif not listed:
                report.add("WARN", f".TagStudio/.ts_ignore has no .chatlib line: {consequence}")
            if "catalog" not in leave_out:
                check_catalog(report, library_dir)
            if (size := backups_size(library_dir)) > BACKUPS_NOTE_SIZE:
                where = library_dir / CHATLIB_DIR / BACKUPS_DIR
                report.add("NOTE", f"chatlib's backups take {size / 1e9:.1f} GB; delete old ones when you like: {where}")

    # 8. may chatlib write? (research §9, K2a, Q2)
    if app_version is not None and active is not None and (library_dir is None or library_db is not None):
        apply_rules(
            report,
            files,
            app_version,
            active,
            library_dir,
            library_db,
            accept_fallback=accept_fallback,
            today=today,
            rerun=rerun_flags(dev, library_dir, library is not None),
        )

    # 9. newer releases on GitHub (at most once a day)
    lookup_releases(
        report,
        files,
        app_version,
        offline=offline,
        online=online,
        today=today,
        fetch=fetch or fetch_github_releases,
    )
    return _finish(report, files, state_before)


def _finish(report: CheckReport, files: Files, state_before: str) -> CheckReport:
    """Save state.json if something in it changed. X7: a failed save is reported, never a crash."""
    if json.dumps(files.state, sort_keys=True) != state_before:
        fallback_changed = files.state["fallback"] != json.loads(state_before)["fallback"]
        try:
            files.save_state()
        except OSError as e:
            if fallback_changed:
                report.stop(f"Can't save {STATE_FILE} ({e}): the fallback confirmation is not saved")
            else:
                report.add("WARN", f"Can't save {STATE_FILE} ({e}): the release lookup will run again next time")
    return report


# --------------------------------------------------------------------------- command line


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="chatlib.py",
        description="Keep AI chats, their .url files and TagStudio's tags in step (docs/design.md).",
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    library_options = argparse.ArgumentParser(add_help=False)
    which = library_options.add_mutually_exclusive_group()
    which.add_argument("--dev", action="store_true", help="use the fake library (settings.json -> dev_library_dir)")
    which.add_argument(
        "--library", metavar="FOLDER", help="use this library for this run (relative: from the current folder)"
    )

    check = commands.add_parser(
        "check",
        parents=[library_options],
        help="check that TagStudio's app, source copy, venv and library match",
        description=(
            "Compare the installed TagStudio app, the active release's source copy and venv, and the library's"
            " database version. Any mismatch stops writes (exit 3); the one exception is a fallback the user confirmed"
            " once with --accept-fallback (Q2), which then warns on every run. Never imports TagStudio, never changes"
            " a library; it writes only its own state.json (and settings.json with --set-active)."
        ),
    )
    network = check.add_mutually_exclusive_group()
    network.add_argument("--offline", action="store_true", help="skip the GitHub release lookup")
    network.add_argument(
        "--online", action="store_true", help="look GitHub releases up now, even if done today already"
    )
    check.add_argument(
        "--set-active",
        metavar="RELEASE",
        help="switch settings.json -> active to this tested release (K2a), then check",
    )
    check.add_argument(
        "--accept-fallback",
        metavar="APP_VERSION",
        help="confirm once, for this installed TagStudio version only, that chatlib keeps using the active release"
        " while that version is untested or not ready, and the library's database is unchanged (Q2)",
    )

    commands.add_parser(
        "init",
        parents=[library_options],
        help="make a library, or what's missing in one: chats/, chat.json, tags.json, .chatlib/",
        description=(
            "Make a library, or what's missing in one: the TagStudio library itself in an empty or new folder, chats/,"
            " an empty chat.json and tags.json, .chatlib/ (chatlib's lock and backups) and its line in TagStudio's"
            " ignore list; and settings.json if that's missing. Never overwrites anything, so it's safe to run again."
        ),
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    if tuple(sys.version_info[:2]) != REQUIRED_PYTHON:
        # Windows: "py -3.14" is the Windows launcher; on Linux/macOS it would be python3.14
        this = ".".join(str(n) for n in sys.version_info[:3])
        print(
            f"chatlib.py needs Python 3.14, as TagStudio does; this is {this}. Run: py -3.14 chatlib.py ...",
            file=sys.stderr,
        )
        return EXIT_ERROR
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            # Windows: a console with an old code page (e.g. cp1252) can't print every path
            stream.reconfigure(errors="backslashreplace")  # odd characters in paths never crash the output
    argv = sys.argv[1:] if argv is None else argv
    args = build_parser().parse_args(argv)  # a bad command line exits with 2 (S5)
    try:
        if args.command != "check":  # needs TagStudio's code, so the active release's own Python (Q3-b)
            if args.command == "init" and (made := make_missing_settings(SCRIPT_DIR)):
                print(f"  MADE  {made}", flush=True)
            code = rerun_in_venv(SCRIPT_DIR, argv)
            if code is not None:
                return code
        report = run_command(args)
    except ChatlibError as e:
        print(f"chatlib.py: {e}", file=sys.stderr)
        return e.exit_code
    except OSError as e:
        print(f"chatlib.py {args.command}: a file or folder can't be used: {e}", file=sys.stderr)
        return EXIT_ERROR
    print(f"chatlib.py {args.command}, {dt.date.today().isoformat()}")
    print(report.render())
    return report.exit_code


def run_command(args: argparse.Namespace) -> Report:
    """Run one command from the command line; its report is printed by main()."""
    which = {"dev": args.dev, "library": args.library}
    if args.command == "check":
        return run_check(
            SCRIPT_DIR,
            **which,
            offline=args.offline,
            online=args.online,
            set_active=args.set_active,
            accept_fallback=args.accept_fallback,
        )
    assert args.command == "init", args.command
    return run_init(SCRIPT_DIR, **which)


if __name__ == "__main__":
    sys.exit(main())
