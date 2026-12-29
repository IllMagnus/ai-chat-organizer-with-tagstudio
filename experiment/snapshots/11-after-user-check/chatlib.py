"""chatlib.py: keep AI chats, their .url files and TagStudio's tags in step.

One file (S1): its functions can be imported, so tests call them directly, and the command
line is a thin layer on top. Design: docs/design.md (§4 decisions; §5 files, formats and build
plan). Version safety: docs/tagstudio-research.md §9.

Commands: `check`, `init`, `sync`, `add`, `import`, `tag`, `untag`, `rename`, `newtag`, `field`,
`remove`, `restore`, `test`. `py -3.14 chatlib.py <command> --help` explains each one.

`check` uses the standard library only and never imports TagStudio, so it can't migrate or
change a library. It runs under any Python 3.14. Every other command except `test` first starts itself
again with the active release's own Python (.venvs/<release>/), and runs `check` there before it loads
TagStudio's code:

    py -3.14 chatlib.py check --dev                 the fake library (settings.json -> dev_library_dir)
    py -3.14 chatlib.py check --library <folder>    any library, for this run only
    py -3.14 chatlib.py check                       your library: settings.json -> library_dir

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
import csv  # noqa: E402
import datetime as dt  # noqa: E402
import difflib  # noqa: E402
import hashlib  # noqa: E402
import http.client  # noqa: E402
import io  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import os  # noqa: E402
import platform  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import sqlite3  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import tomllib  # noqa: E402
import traceback  # noqa: E402
import types  # noqa: E402
import unicodedata  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402
import zipfile  # noqa: E402
from collections import Counter  # noqa: E402
from collections.abc import Callable, Iterable, Iterator  # noqa: E402
from concurrent.futures import ThreadPoolExecutor  # noqa: E402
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
    except UnicodeDecodeError:
        raise CheckStop(f"{path.name} can't be read: open it in your editor and save it again as UTF-8") from None
    except OSError as e:
        raise CheckStop(f"{path.name} can't be read: {e}") from None
    try:
        return json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except DuplicateKeyError as e:
        raise CheckStop(f"{path.name}: key {str(e)!r} appears twice in one object") from None
    except json.JSONDecodeError as e:
        raise CheckStop(f"{path.name} is not valid JSON (line {e.lineno}, column {e.colno}): {e.msg}{json_hint(e)}") from None


def json_hint(e: json.JSONDecodeError) -> str:
    """What the most typical mistakes in a JSON file edited by hand are."""
    if "escape" in e.msg or "control character" in e.msg:
        return ". In JSON a \\ has a special meaning: in paths, use / instead"
    if "Expecting value" in e.msg or "property name" in e.msg:
        return ". Texts need straight quotes around them, like \"this\"; or there is a comma too many just before"
    if "delimiter" in e.msg:
        return ". Often a comma or a quote is missing just before, maybe at the end of the line above"
    return ""


# Windows: antivirus or indexers may hold a file a moment, so os.replace is retried (harmless elsewhere)
REPLACE_TRIES = 5


def write_json(path: Path, data: object) -> None:
    """Write UTF-8 JSON with a 2-space indent and LF line ends (design §5 "File formats")."""
    write_file(path, (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))


def write_file(
    path: Path, content: bytes, tmp_dir: Path | None = None, mtime_ns: int | None = None, tries: int = REPLACE_TRIES
) -> None:
    """Write a file so that a crash can't leave half of it.

    The content goes to a temp file with a unique name first, which then replaces the old file.
    The temp file is in the same folder, or in tmp_dir (on the same drive): inside a library
    that is .chatlib/tmp/, so a TagStudio refresh at that moment can't index it. mtime_ns: the modified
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
        for attempt in range(tries):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == tries - 1:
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
# "C:\new" is valid JSON for "C:", a line break and "ew"
FOLDER: Rule = (lambda v: _is_text(v) and v.isprintable(), 'a folder, written with "/" instead of "\\"')
FOLDER_OR_NULL: Rule = (lambda v: v is None or FOLDER[0](v), f"null or {FOLDER[1]}")
DATE: Rule = (_is_date, "a date YYYY-MM-DD")
DB_NUMBER: Rule = (lambda v: _is_int(v) and v > 0, "a whole number above 0")
LIST: Rule = (lambda v: isinstance(v, list), "a list")
OBJECT_OR_NULL: Rule = (lambda v: v is None or isinstance(v, dict), "null or an object")

SETTINGS_RULES: dict[str, Rule] = {
    "format": FORMAT_RULE,
    "library_dir": FOLDER_OR_NULL,
    "dev_library_dir": FOLDER_OR_NULL,
    "app_install_dir": FOLDER,
    "source_root": FOLDER,
    "venv_root": FOLDER,
    "active": TEXT,
}
COMPAT_RULES: dict[str, Rule] = {"format": FORMAT_RULE, "tested": LIST}
TESTED_RULES: dict[str, Rule] = {
    "release_tag": TEXT,
    "app_version": TEXT,
    "db_version": DB_NUMBER,
    "source_dir": TEXT,
    "result": (lambda v: v == "ok", '"ok" (a release is listed only after its tests passed)'),  # K3b
    "runs": LIST,
    "fingerprint": (lambda v: isinstance(v, str) and re.fullmatch(r"[0-9a-f]{32}", v) is not None, "32 hex digits"),
}
TESTED_OPTIONAL = ("fingerprint",)  # X12: added in M6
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
        entry_problems = object_problems(entry, where, TESTED_RULES, TESTED_OPTIONAL)
        problems += entry_problems
        if entry_problems:
            continue
        if not entry["runs"]:
            problems.append(f"{where}: 'runs' is empty (a release is listed only after its tests passed)")  # K3b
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
            f"No library chosen: {SETTINGS_FILE} -> library_dir is empty. Fill in your library's folder there (README,"
            " Setup, step 2), or use --dev or --library <folder>."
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


# The part of TagStudio's source that chatlib loads: its core and the few files that needs
FINGERPRINT_FILES = ("pyproject.toml", "src/tagstudio/core/**/*.py", "src/tagstudio/i18n/*.py", "src/tagstudio/qt/helpers/mnemonics.py")


def source_fingerprint(source_dir: Path) -> str:
    """A fingerprint of a TagStudio source copy (X12): the version number alone can't tell the tested
    release from a later copy of the main branch. Line ends don't count: they depend on the download."""
    digest = hashlib.sha256()
    for path in sorted({p for pattern in FINGERPRINT_FILES for p in source_dir.glob(pattern)}):
        digest.update(path.relative_to(source_dir).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).digest())
    return digest.hexdigest()[:32]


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
        raise CheckStop(f"venv not found: {venv_python(venv_dir)} doesn't exist (`chatlib.py test {venv_dir.name}` makes it)")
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
        hint = ". `restore` goes back to one of chatlib's backups" if way_back(library_dir) else ""
        raise CheckStop(f"No TagStudio library in {library_dir}: .TagStudio/ts_library.sqlite is missing{hint}")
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
        elif "malformed" in text or "not a database" in text:
            hint = ". The database seems damaged: `chatlib.py restore` goes back to a backup"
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
    changed: bool = False  # whether a command that writes changed (or would change) anything
    in_window: str = ""  # what to do in TagStudio, if it's open, to see the changes: "", SELECT or REOPEN
    kept: list[str] = field(default_factory=list)  # chat.json or tags.json, if edited meanwhile and left that way
    again: Callable[[str], str] = str  # the command to run again with one more option
    tool: Callable[[str], str] = str  # another chatlib command for the same library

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
TEMP_DIR = "tmp"
UNFINISHED_FILE = "unfinished.json"
LAST_SYNC_FILE = "last-sync.json"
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
    """A file name or path as Windows and TagStudio compare it: upper/lower case doesn't matter."""
    return nfc(nfc(name).lower())  # not casefold(): "Straße" and "Strasse" are two names for both of them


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
TITLE_BYTES = 210  # and in UTF-8: Git Bash, Linux and others can't handle names over 255 bytes with the id
CUT_MARK = "…"


def file_title(title: str) -> str:
    """The title as it goes into the file name (S6)."""
    text = _FORBIDDEN_IN_NAMES.sub("_", nfc(title)).strip()
    if text.count("%") > 1:
        # Windows: TagStudio opens files through cmd, which would replace %PATH% and the like (tested)
        text = text.replace("%", "_")
    if len(text.encode("utf-16-le")) // 2 > TITLE_LIMIT or len(text.encode("utf-8")) > TITLE_BYTES:
        kept, size, size_in_bytes = [], len(CUT_MARK), len(CUT_MARK.encode("utf-8"))
        for c in text:
            size += 2 if ord(c) > 0xFFFF else 1
            size_in_bytes += len(c.encode("utf-8"))
            if size > TITLE_LIMIT or size_in_bytes > TITLE_BYTES:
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


def url_file_content(url: str) -> bytes:
    """A standard Windows internet shortcut, CRLF line ends."""
    return f"[InternetShortcut]\r\nURL={url}\r\n".encode("ascii")


def read_url_file(path: Path) -> str | None:
    """The link in a .url file, as Windows reads it: also from UTF-16, which PowerShell likes to write,
    and with spaces around the "=". Other lines (Windows may add an icon) don't matter.

    "" if the file is as good as empty; None if it holds something, but no link chatlib can read."""
    raw = path.read_bytes()
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig", errors="replace")
    in_section = other_content = False
    links = []
    for line in filter(None, map(str.strip, text.splitlines())):
        key, equals, value = line.partition("=")
        if line.startswith("["):
            in_section = line.lower() == "[internetshortcut]"
            other_content = other_content or not in_section
        elif in_section and equals and key.strip().lower() == "url":
            links.append(value.strip())
        else:
            other_content = True
    links = sorted(filter(None, links), key=lambda link: not _is_url(link))  # a web link first
    return links[0] if links else None if other_content else ""


# --------------------------------------------------------------------------- chat.json and tags.json (M2)

ONE_LINE: Rule = (_is_line, "one line of text, with no spaces around it")
ONE_LINE_OR_NULL: Rule = (lambda v: v is None or _is_line(v), "null or one line of text, with no spaces around it")
CHAT_ID: Rule = (
    lambda v: isinstance(v, str) and re.fullmatch(r"[\x21-\x7e]{1,200}", v) is not None and "://" not in v,
    "the platform's chat id: plain characters, no spaces, and not the whole link",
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
    close = same or [k for k in known if tag_key(k).startswith(tag_key(name) + " (") or tag_key(name).startswith(tag_key(k) + " (")]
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
            problems.append(f"{TAGS_FILE}: two tags are shown as {form!r}: change one's name or disambiguation")  # F3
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
            entry_problems += list_problems(entry.get("aliases", []), where, "alias", key=nfc)  # TagStudio has "Rift" and "RIFT"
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
            problems.append(f"{where}: TagStudio has a built-in tag with this name, which chatlib leaves alone")  # C4
        for parent in tag["parents"]:
            if parent not in known:
                problems.append(f"{where}: parent {parent!r} isn't in {TAGS_FILE}{suggest(parent, known)}")
            elif parent == form:
                problems.append(f"{where} is its own parent")
        if tag["disambiguation"] is not None and tag["disambiguation"] not in tag["parents"]:
            problems.append(f"{where}: disambiguation {tag['disambiguation']!r} must be one of its parents")
        if tag["ts_id"] is not None and tag["ts_id"] in ids:
            problems.append(f"{where}: ts_id {tag['ts_id']} is also the id of {ids[tag['ts_id']]!r}: take it out of the new one")
        elif tag["ts_id"] is not None:
            ids[tag["ts_id"]] = form or tag["name"]
    for same in by_name.values():
        if len(same) > 1 and any(tag["disambiguation"] is None for tag in same):  # J1
            problems.append(
                f"{TAGS_FILE}: {len(same)} tags are named {same[0]['name']!r}: each needs a disambiguation (one of"
                " its parents), so they can be told apart"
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
        self.forgotten: dict[str, dict] = {}  # chats of the last write that aren't in chat.json any more, by id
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


def load_catalog(library_dir: Path, instead: dict[str, dict] | None = None, *, advice: bool = True) -> Catalog:
    """Read and check a library's chat.json and tags.json; one CheckStop lists every problem, and with
    `advice` what to do. instead: what to take for a file that is missing (`init`, before it makes one)."""
    problems: list[str] = []
    raw: dict[str, object] = {}
    for name in (TAGS_FILE, CHATS_FILE):
        if instead and name in instead and not (library_dir / name).exists():
            raw[name] = instead[name]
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
        hint = "\nEarlier copies of both files are in chatlib's backups, one per write: `restore` lists them."
        if (library_dir / CHATLIB_DIR / LAST_SYNC_FILE).exists():
            hint = "\nIf you can't find the mistake: rename the file, then run `init`. It makes it again as it was after the last write."
        if not instead and any(not (library_dir / name).exists() for name in (TAGS_FILE, CHATS_FILE)):
            record = (library_dir / CHATLIB_DIR / LAST_SYNC_FILE).exists()
            again = " again, as it was after the last write" if record else " (empty)"
            hint = f"\n`init` makes a missing file{again}, and changes nothing else."
            if not record and (newest := way_back(library_dir)):
                hint = f"\nThe newest backup that has both files is {newest}: `restore` goes back to it."
        raise CheckStop(problem_list("The library's own files have problems", problems) + (hint if advice else ""))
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
            # Nobody else is using it now: it's what a crashed run left behind
            shutil.rmtree(folder / TEMP_DIR, ignore_errors=True)
            yield
        finally:
            shutil.rmtree(folder / TEMP_DIR, ignore_errors=True)
            _lock(handle, False)


def work_dir(library_dir: Path) -> Path:
    """.chatlib/tmp/, for temp files and folders: on the library's drive, never scanned by TagStudio, and
    emptied by library_lock. Everything else in .chatlib/ is kept, also files of the user's own."""
    folder = library_dir / CHATLIB_DIR / TEMP_DIR
    folder.mkdir(exist_ok=True)
    return folder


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


DB_NAME = "ts_library.sqlite"


def new_backup_path(library_dir: Path, command: str) -> Path:
    """A name that sorts after all others: by time, also within a second, and if the clock was ahead once."""
    folder = library_dir / CHATLIB_DIR / BACKUPS_DIR
    folder.mkdir(exist_ok=True)
    now = dt.datetime.now(dt.UTC).replace(tzinfo=None)
    newest = re.match(r"([\d-]{10}_\d{6})(\.\d{3})?Z_", newest_backup(library_dir))
    if newest:
        with contextlib.suppress(ValueError, OverflowError):  # no real date
            last = dt.datetime.strptime(newest[1] + (newest[2] or ".000"), "%Y-%m-%d_%H%M%S.%f")
            now = max(now, last + dt.timedelta(milliseconds=1))
    return folder / f"{now:%Y-%m-%d_%H%M%S}.{now.microsecond // 1000:03}Z_{command}.zip"


def list_backups(library_dir: Path) -> list[Path]:
    """chatlib's backups, newest first. Other files in that folder don't count."""
    folder = library_dir / CHATLIB_DIR / BACKUPS_DIR
    own = (p for p in folder.glob("*.zip") if re.match(r"\d{4}-\d\d-\d\d_\d{6}", p.name))
    return sorted(own, key=lambda p: p.name, reverse=True)


def newest_backup(library_dir: Path) -> str:
    """The name of the newest backup, as `restore` takes it; "" if there is none. Every write makes one, so
    as long as it stays the same, nothing was written (see conflict_code)."""
    return next((p.stem for p in list_backups(library_dir)), "")


def way_back(library_dir: Path) -> str:
    """The newest backup that `restore` can go back to; "" if there is none. One that `restore` itself made
    of a damaged or incomplete library isn't (see backup_as_it_is)."""
    return next((p.stem for p in list_backups(library_dir) if not p.stem.endswith(("_damaged", "_incomplete"))), "")


def database_damage(db: Path) -> str | None:
    """What SQLite finds wrong with a database that nobody else is using; None if it's fine."""
    try:
        with contextlib.closing(sqlite3.connect(db)) as con:
            state = con.execute("PRAGMA quick_check(1)").fetchone()[0]
    except sqlite3.DatabaseError as e:
        state = str(e)
    return None if state == "ok" else " ".join(state.split())


def make_backup(library_dir: Path, command: str) -> Path:
    """Back up the database, chat.json, tags.json and last-sync.json into one zip, before a write (S4, C5i).

    The database is copied with SQLite's own backup function, as TagStudio does, so it's complete
    also while TagStudio is open. The copy is tested for damage and the zip is read back: chatlib
    never writes to a library it couldn't back up.
    """
    target = new_backup_path(library_dir, command)
    db = library_db_path(library_dir)
    busy = LockedError("Another program, e.g. TagStudio, is writing to this library: try again in a moment. Nothing was changed.")
    deadline = time.monotonic() + WAIT_SECONDS

    def give_up(status: int, _left: int, _total: int) -> None:
        """Python's backup() would go on trying forever while the database is locked."""
        if status in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) and time.monotonic() >= deadline:
            raise busy

    with tempfile.TemporaryDirectory(dir=work_dir(library_dir), prefix="backup-", ignore_cleanup_errors=True) as tmp:
        db_copy, zip_file = Path(tmp) / DB_NAME, Path(tmp) / "backup.zip"
        damage = None
        try:
            with (
                contextlib.closing(sqlite3.connect(db, timeout=WAIT_PAUSE)) as source,
                contextlib.closing(sqlite3.connect(db_copy)) as target_db,
            ):
                source.backup(target_db, progress=give_up, sleep=WAIT_PAUSE)
                target_db.execute("PRAGMA journal_mode=DELETE")  # one file, nothing beside it
        except sqlite3.OperationalError as e:
            if "locked" in str(e) or "busy" in str(e):
                raise busy from None
            raise ChatlibError(f"The library's database can't be backed up, so nothing was changed: {e}") from None
        except sqlite3.DatabaseError as e:
            damage = str(e)
        damage = damage or database_damage(db_copy)
        if damage:
            raise ChatlibError(
                f"The library's database is damaged ({damage}), so nothing was changed. `restore` goes back to an earlier"
                f" backup; TagStudio's own ones are in {db.parent / 'backups'}"
            )
        paths = [db_copy, library_dir / CHATS_FILE, library_dir / TAGS_FILE, library_dir / CHATLIB_DIR / LAST_SYNC_FILE]
        zip_files(zip_file, [p for p in paths if p.exists()])
        os.replace(zip_file, target)
    return target


def zip_files(zip_file: Path, paths: list[Path]) -> None:
    """Zip files and read the zip back."""
    # A zip can't hold dates before 1980 or after 2107: such a file gets the nearest one
    with zipfile.ZipFile(zip_file, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
        for path in paths:
            z.write(path, path.name)
    with zipfile.ZipFile(zip_file) as z:
        if z.testzip() is not None or len(z.namelist()) != len(paths):
            raise ChatlibError(f"The backup can't be read back, so nothing was changed: {zip_file}")


BACKUPS_NOTE_SIZE = 1_000_000_000


def backups_size(library_dir: Path) -> int:
    folder = library_dir / CHATLIB_DIR / BACKUPS_DIR
    return sum(p.stat().st_size for p in folder.glob("*.zip")) if folder.is_dir() else 0


# --------------------------------------------------------------------------- .url files on disk (M3)


@dataclass(frozen=True)
class ChatFile:
    """A .url file in chats/, or in a folder below it."""

    path: str  # from the library's folder on, "/" separators, spelled as on the disk
    modified_ns: int


def list_chat_files(library_dir: Path) -> dict[str, ChatFile]:
    """The .url files in chats/ and in the folders below it, by file_key() of their path. chatlib keeps
    its own directly in chats/; what is in a folder below, the user moved or copied there."""
    files: dict[str, ChatFile] = {}
    folders = [CHATS_DIR] if (library_dir / CHATS_DIR).is_dir() else []
    while folders:
        folder = folders.pop()
        with os.scandir(library_dir / folder) as entries:
            for e in entries:
                path = f"{folder}/{e.name}"
                if e.is_dir(follow_symlinks=False):
                    if not e.is_junction():  # Windows: a link to another folder, maybe to one above
                        folders.append(path)
                elif e.name.lower().endswith(".url") and e.is_file():
                    key = file_key(path)
                    if key not in files or nfc(path) == path:  # the same name twice, with accents stored in two ways
                        files[key] = ChatFile(path, e.stat().st_mtime_ns)
    return files


# Windows: longer paths need a setting that is on in many, but not all, installations
PATH_LIMIT = 259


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
    """Make or replace chats/<name>; name may be a path from there, like "games/x.url"."""
    path = library_dir / CHATS_DIR / name
    if len(str(path)) > PATH_LIMIT and not _long_paths_work():
        raise ChatlibError(f"This path is too long for Windows ({len(str(path))} characters, {PATH_LIMIT} at most): {path}")
    write_file(path, url_file_content(url), work_dir(library_dir), mtime_ns=times.next())


def _long_paths_work() -> bool:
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
    database until the last program closes it. A program that was killed leaves it, too, but chatlib's
    own use of the library then removes it: so ask afterwards. Without WAL (e.g. on a network share)
    there's no such sign, so then it's always "maybe"."""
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
        self.watch: sqlite3.Connection | None = None  # only for changed_outside()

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
        try:
            # Only now: opening may switch the database's journal mode, which counts as a change
            self.watch = sqlite3.connect(library_db_path(self.library_dir), timeout=WAIT_PAUSE, isolation_level=None)
            self.version = self._data_version()
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_exc: object) -> None:
        if self.watch is not None:
            self.watch.close()
        self.lib.close()

    def _data_version(self) -> int:
        """SQLite's own number that changes whenever another connection saves something."""
        return self.call("look for changes", lambda: self.watch.execute("PRAGMA data_version").fetchone()[0])

    def changed_outside(self) -> bool:
        """Whether anything was saved in the database since it was opened here. chatlib's own changes
        count too, so this only means something before the first one."""
        return self._data_version() != self.version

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

    def sizes_and_times(self, ids: list[int]) -> dict[int, tuple[float, int]]:
        """The modified time and size that TagStudio has stored for these entries' files."""

        def read() -> dict[int, tuple[float, int]]:
            return {e.id: (e.stat.date_modified, e.stat.file_size) for e in self.lib.get_file_entry_tuples(ids) if e.stat}

        return self.call("read its entries", read)

    # ---- tags

    def _as_now(self, tag: Any) -> TsTag:
        """One of TagStudio's own tag objects, just read from the database."""
        aliases = frozenset(nfc(a.name) for a in tag.aliases if a.name.strip())
        return TsTag(
            tag.id, nfc(tag.name), nfc(tag.shorthand or "") or None, aliases, frozenset(tag.parent_ids),
            tag.disambiguation_id, bool(tag.is_category),
        )  # fmt: skip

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

    def change_tag(self, tag_id: int, changes: dict[str, object], seen: TsTag | None = None) -> None:
        """Change some of a tag's name, shorthand, category, disambiguation (id), parents (ids) and
        aliases. Its colour, icon, hidden flag and category exclusions stay as they are. seen: do it only
        if the tag is still like this; otherwise it was saved in TagStudio this very moment."""

        def change() -> None:
            tag = self.lib.get_tag(tag_id)  # fresh at every try
            if tag is None or seen is not None and self._as_now(tag) != seen:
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
                    entry.tags = {tags[t] for t in n.tags if t in tags}  # deleted this very moment: the next look shows it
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

    It's made inside .chatlib/tmp/ first and then moved into place in one step, so a crash can't leave
    half a library.
    """
    with tempfile.TemporaryDirectory(dir=work_dir(library_dir), prefix="new-", ignore_cleanup_errors=True) as tmp:
        with OpenLibrary(code, Path(tmp)):
            pass
        os.replace(Path(tmp) / TAGSTUDIO_DIR, library_dir / TAGSTUDIO_DIR)


# --------------------------------------------------------------------------- one write, as data (M4)
#
# Every command that writes goes through the same routine (S3). A write compares three sides:
#   last    what chatlib last wrote into TagStudio (.chatlib/last-sync.json)
#   target  chat.json and tags.json as they should be after the command
#   actual  what TagStudio and the chats/ folder hold now
# and decides for each name, tag, field, link and file:
#   actual = target          nothing to do
#   actual = last            only our side changed: change it in TagStudio
#   anything else            TagStudio's side was changed: ask first (W1), never overwrite silently
# The write itself is saved in .chatlib/unfinished.json before anything changes. After a crash the
# next command runs the same write again: what is done already then counts as "nothing to do".


def checkpoint(step: str) -> None:
    """Called before every single change a write makes. A crash at any of these points must be
    harmless; the tests put one at each of them."""


@dataclass
class Synced:
    """What chatlib last wrote into TagStudio, with TagStudio's own tag numbers."""

    tags: dict[int, dict] = field(default_factory=dict)  # name, shorthand, aliases, parents, disambiguation, category
    chats: dict[str, dict] = field(default_factory=dict)  # platform, title, url, file, tags (numbers), fields

    def document(self) -> dict:
        return {
            "format": FORMAT,
            "tags": [{"id": tag_id, **tag} for tag_id, tag in self.tags.items()],
            "chats": [{"id": chat_id, **chat} for chat_id, chat in self.chats.items()],
        }

    @classmethod
    def from_document(cls, data: dict) -> Synced:
        def split(entries: list[dict]) -> dict:
            return {e["id"]: {k: v for k, v in e.items() if k != "id"} for e in entries}

        if data["format"] != FORMAT:
            raise ValueError(f"format {data['format']}")
        def all_are(kind: type, values: Iterable) -> bool:
            return all(isinstance(value, kind) for value in values)

        synced = cls(split(data["tags"]), split(data["chats"]))
        for number, tag in synced.tags.items():
            numbers = [number, *tag["parents"], *([tag["disambiguation"]] if tag["disambiguation"] is not None else [])]
            if not all_are(int, numbers) or not all_are(str, [tag["name"], tag["shorthand"] or "", *tag["aliases"]]):
                raise ValueError(f"tag {number} is damaged")
            _ = tag["category"]
        for chat_id, chat in synced.chats.items():
            chat.setdefault("platform", None)
            texts = [chat_id, chat["title"], chat["url"], chat["file"] or "", chat["platform"] or "", *chat["fields"], *chat["fields"].values()]
            if not all_are(str, texts) or not all_are(int, chat["tags"]):
                raise ValueError(f"chat {chat_id} is damaged")
        return synced

    def shown(self, tag_id: int) -> str:
        """How TagStudio showed a tag at that time (F3)."""
        tag = self.tags[tag_id]
        parent = self.tags.get(tag["disambiguation"])
        return f"{tag['name']} ({parent['shorthand'] or parent['name']})" if parent else tag["name"]

    def catalog(self, tags: list[dict] | None = None) -> Catalog:
        """chat.json and tags.json as they were after that write. tags: the ones in tags.json now, if
        only chat.json is wanted; a chat's tag that isn't there any more is left out."""
        if tags is None:
            tags = [
                {
                    **tag,
                    "parents": [self.shown(p) for p in tag["parents"] if p in self.tags],
                    "disambiguation": self.shown(tag["disambiguation"]) if tag["disambiguation"] in self.tags else None,
                    "ts_id": number if number > 0 else None,  # see next_last_sync
                }
                for number, tag in self.tags.items()
            ]
        now = Catalog(tags=tags)
        numbers, _exchanged = numbers_at_last_write(self, now)
        forms = {number: form for form, (number, _sure) in zip(now.forms, numbers)}
        chats = [
            {
                **chat,
                "id": chat_id,
                "platform": chat["platform"] or platform_of(chat["url"]) or "Other",
                "tags": [forms[n] for n in chat["tags"] if n in forms],
            }
            for chat_id, chat in self.chats.items()
            if not chat_id.endswith(BEFORE)
        ]
        return Catalog(chats, tags)


def numbers_at_last_write(last: Synced, catalog: Catalog) -> tuple[list[tuple[int | None, bool]], list[str]]:
    """For each tag in tags.json its number (ts_id) at the last write, and whether the file says so itself.

    A number that got lost, e.g. while editing tags.json by hand, is found by the tag's name. If numbers
    were exchanged by hand, so that "Code" has the number of "Rift" and the other way round, the names
    count: chats name their tags, too. The second result: the tags whose numbers were exchanged."""
    numbers = [tag["ts_id"] for tag in catalog.tags]
    before = {tag_key(last.shown(n)): n for n in last.tags}
    exchanged = {}  # position in tags.json -> the number that this name had at the last write
    for i, form in enumerate(catalog.forms):
        number = before.get(tag_key(form))
        if numbers[i] in last.tags and number not in (None, numbers[i]):
            exchanged[i] = number
    # only full circles: "Rift renamed to Code, and Code to Programming" is a real change of names
    while wrong := [i for i, n in exchanged.items() if n not in {numbers[j] for j in exchanged}]:
        for i in wrong:
            del exchanged[i]
    for i, number in exchanged.items():
        numbers[i] = number
    # a line that was copied took the number along, and the original has none now
    for i, form in enumerate(catalog.forms):
        number = before.get(tag_key(form))
        if numbers[i] is None and number in numbers:
            copied = numbers.index(number)
            if tag_key(catalog.forms[copied]) != tag_key(form):
                numbers[copied], numbers[i], exchanged[i] = None, number, number
    spare = {tag_key(last.shown(n)): n for n in last.tags if n not in numbers}
    found = [(n, True) if n is not None else (spare.pop(tag_key(form), None), False) for n, form in zip(numbers, catalog.forms)]
    return found, [catalog.forms[i] for i in exchanged]


def synced_tag(catalog: Catalog, tag: dict) -> dict:
    """An entry of tags.json in the terms of last-sync.json."""

    def number(form: str) -> int | None:
        return catalog.tag_by_form[form]["ts_id"]

    return {
        "name": tag["name"],
        "shorthand": tag["shorthand"],
        "aliases": list(tag["aliases"]),
        "parents": [number(p) for p in tag["parents"]],
        "disambiguation": None if tag["disambiguation"] is None else number(tag["disambiguation"]),
        "category": tag["category"],
    }


def synced_chat(catalog: Catalog, chat: dict) -> dict:
    """An entry of chat.json in the terms of last-sync.json."""
    return {
        "platform": chat["platform"],
        "title": chat["title"],
        "url": chat["url"],
        "file": chat["file"],
        "tags": [n for form in chat["tags"] if (n := catalog.tag_by_form[form]["ts_id"]) is not None],
        "fields": dict(chat["fields"]),
    }


def load_last_sync(library_dir: Path) -> tuple[Synced | None, str | None]:
    """last-sync.json; None if it's missing or can't be used, with a note about it in the second case."""
    path = library_dir / CHATLIB_DIR / LAST_SYNC_FILE
    if not path.exists():
        return None, None
    try:
        return Synced.from_document(read_json(path)), None
    except (CheckStop, KeyError, TypeError, ValueError, AttributeError) as e:
        return None, f"{CHATLIB_DIR}/{LAST_SYNC_FILE} can't be used ({e}): differences will be asked about"


def synced_from(catalog: Catalog) -> Synced:
    """What to go by without last-sync.json: a tag with a number and a chat with a file were written at
    some time, so chat.json and tags.json are taken at their word. A difference in TagStudio then
    counts as made there: chatlib asks more often, but never overwrites more."""
    tags = {t["ts_id"]: synced_tag(catalog, t) for t in catalog.tags if t["ts_id"] is not None}
    chats = {c["id"]: synced_chat(catalog, c) for c in catalog.chats if c["file"]}
    for chat_id, chat in chats.items():
        if not name_fits(file_name(chat["file"]), chat["title"], chat_id):  # who renamed it isn't known: ask
            chat["file"] = f"{CHATS_DIR}/{chat_file_name(chat['title'], chat_id)}"
    return Synced(tags, chats)


BEFORE = " (before)"  # marks the record of a chat whose id another chat has now; no real id has a space


def follow_ids(last: Synced, target: Catalog, report: Report) -> Synced:
    """Which chat in chat.json is which chat of the last write, if ids or links were changed by hand.

    A chat's id, link, title and file are four signs, and the most of them decide: so a corrected id, a
    corrected link and two chats with exchanged ids or links are all recognised. The file and the title
    alone are too little. What chatlib knows about a chat then follows it to its new id."""
    settled = {c["id"] for c in target.chats if c["id"] in last.chats and last.chats[c["id"]]["url"] == c["url"]}
    free = {chat_id: chat for chat_id, chat in last.chats.items() if chat_id not in settled}
    rest = [c for c in target.chats if c["id"] not in settled]
    if not free or not rest:
        return last
    by_url = {chat["url"]: chat_id for chat_id, chat in free.items()}
    by_place = {(file_key(chat["file"]), chat["title"]): chat_id for chat_id, chat in free.items() if chat["file"]}
    pairs = []
    for n, chat in enumerate(rest):
        place = (file_key(chat["file"]), chat["title"]) if chat["file"] else None
        for old in {chat["id"], by_url.get(chat["url"]), by_place.get(place)} & free.keys():
            was = free[old]
            same_file = bool(chat["file"] and was["file"]) and file_key(was["file"]) == file_key(chat["file"])
            signs = (old == chat["id"]) + (was["url"] == chat["url"]) + (was["title"] == chat["title"]) + same_file
            pairs.append((-signs, old != chat["id"], n, old))
    new_ids: dict[str, str] = {}  # old id -> new id
    done = set()
    for _signs, _other_id, n, old in sorted(pairs):
        if n not in done and old not in new_ids:
            new_ids[old] = rest[n]["id"]
            done.add(n)
    changed = {old: new for old, new in new_ids.items() if old != new}
    if not changed:
        return last
    for old, new in changed.items():
        report.add("NOTE", f"{last.chats[old]['title']}: its id was changed in {CHATS_FILE}, from {old} to {new}")
    chats = {}
    for chat_id, chat in last.chats.items():
        new_id = changed.get(chat_id, chat_id)
        if new_id == chat_id and chat_id in changed.values():
            new_id = chat_id + BEFORE  # another chat has this id now, and this one is gone from chat.json
        chats[new_id] = chat
    return Synced(last.tags, chats)


@dataclass
class Write:
    """One write, complete enough to run it again after a crash."""

    command: str
    last: Synced
    target: Catalog
    chats: list[str] | None = None  # the chats it's about; None: everything (`sync`)
    tags: list[str] = field(default_factory=list)  # tags whose own properties it sets (`newtag`)
    named: list[list[str]] = field(default_factory=list)  # what the user named: see Scope
    approved: set[str] = field(default_factory=set)  # differences the user agreed to overwrite
    started: str = ""
    request: str = ""  # the command line, to recognise the same command after a crash
    made: set[int] = field(default_factory=set)  # numbers of the tags it has made so far
    # chat id -> where its file was before this write moved, renamed or deleted it: its entry is still there
    was_at: dict[str, str] = field(default_factory=dict)

    @property
    def everything(self) -> bool:
        return self.chats is None


@dataclass(frozen=True)
class Conflict:
    """Something changed in TagStudio, or to a file, that this write would overwrite (W1)."""

    what: str
    there: str  # as it is in TagStudio or on the disk
    here: str  # as chat.json or tags.json has it
    keep: str  # how to keep it as it is there
    side: str = "TagStudio"  # or "the file"
    chat: str = ""  # the chat's id
    whole: str = ""  # the whole texts, if `there` and `here` are shortened
    deletes_chat: bool = False  # overwriting would delete a chat's file and entry
    unsure: bool = False  # chatlib may have mixed something up: overwriting is never recommended

    @property
    def id(self) -> str:
        return "\n".join([self.what, self.there, self.here, self.chat, self.whole])

    def both_sides(self) -> str:
        width = max(len(self.side), len("chatlib")) + 1
        return f"{self.what}\n{f'{self.side}:':<{width}} {self.there}\n{'chatlib:':<{width}} {self.here}"


def conflict_code(conflicts: Iterable[Conflict], newest_backup: str = "") -> str:
    """A short code for exactly these differences: `--overwrite <code>` can't overwrite others. Every
    write makes a backup, and the newest one's name is part of the code: so it works only until the
    next write, and not again when the same difference comes back some day."""
    text = "\n\n".join([newest_backup, *sorted(c.id for c in conflicts)])
    return hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest()[:4]


ALL = "all"  # `--overwrite all`: whatever the differences are; no code looks like that


@dataclass(eq=False)
class KnownTag:
    """A tag chatlib knows, on all three sides."""

    form: str  # how it's shown (F3)
    target: dict | None  # its entry in tags.json; None: it was deleted there
    last: dict | None  # as chatlib last wrote it
    old_id: int | None  # its number in tags.json (ts_id)
    sure: bool = True  # False: tags.json has no number for it, and this one is from the last write
    id: int | None = None  # its number in TagStudio now; None: it isn't there
    state: str = "new"  # "found", "new" (never written yet), "gone" (deleted there), "unclear" (several fit)
    renamed: KnownTag | None = None  # for a new tag: the one that TagStudio's tag with this name belongs to


@dataclass
class Plan:
    """What a write has to change, in the order it's done, and what must be asked first."""

    conflicts: dict[str, Conflict] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)  # chatlib can't solve these: nothing is written
    notes: list[str] = field(default_factory=list)
    lines: list[tuple[str, str]] = field(default_factory=list)  # (kind, text) for the report
    files: dict[str, str] = field(default_factory=dict)  # chat id -> `file` for chat.json
    strays: list[str] = field(default_factory=list)  # files in chats/ that belong to no chat
    was_at: dict[str, str] = field(default_factory=dict)  # see Write
    tags_by_form: dict[str, KnownTag] = field(default_factory=dict)
    # What was left different on purpose. last-sync.json keeps the old state of it, so the next `sync` asks:
    unwritten: set[str] = field(default_factory=set)  # chats that were left alone altogether
    left: dict[str, dict] = field(default_factory=dict)  # chat id -> its old {"file": ...} and {"fields": {...}}

    # paths are relative to the library, like "chats/x.url"
    delete_files: list[str] = field(default_factory=list)
    rename_files: list[tuple[str, str]] = field(default_factory=list)
    write_files: list[tuple[str, str]] = field(default_factory=list)  # path, link
    new_tags: list[KnownTag] = field(default_factory=list)  # parents first
    change_tags: list[tuple[KnownTag, dict]] = field(default_factory=list)
    merges: list[tuple[int, int]] = field(default_factory=list)  # entry, into entry
    moves: list[tuple[int, str]] = field(default_factory=list)
    file_columns: list[tuple[int, str]] = field(default_factory=list)
    new_entries: list[tuple[str, list[KnownTag], dict]] = field(default_factory=list)
    remove_entries: list[int] = field(default_factory=list)
    tag_chats: dict[KnownTag, list[int]] = field(default_factory=dict)
    untag_chats: dict[KnownTag, list[int]] = field(default_factory=dict)
    change_fields: list[tuple[int, TsField, str]] = field(default_factory=list)
    add_fields: list[tuple[int, str, str]] = field(default_factory=list)
    remove_fields: list[tuple[int, TsField]] = field(default_factory=list)
    new_dates: list[tuple[int, str]] = field(default_factory=list)

    FILE_ACTIONS = ("delete_files", "rename_files", "write_files")
    ACTIONS = (
        *FILE_ACTIONS, "new_tags", "change_tags", "merges", "moves", "file_columns",
        "new_entries", "remove_entries", "tag_chats", "untag_chats", "change_fields", "add_fields", "remove_fields",
    )  # fmt: skip
    # An open TagStudio window reads its lists of tags and files only when it opens the library (tested)
    NEED_REOPENING = (
        "delete_files", "rename_files", "new_tags", "change_tags", "merges", "moves", "file_columns", "new_entries", "remove_entries",
    )  # fmt: skip

    def changes_something(self) -> bool:
        return any(getattr(self, name) for name in self.ACTIONS)

    def needs_reopening(self) -> bool:
        return any(getattr(self, name) for name in self.NEED_REOPENING)


def file_name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def is_direct(path: str) -> bool:
    """Whether a file is directly in chats/, where chatlib keeps its own."""
    return path.count("/") == 1 and file_key(path).startswith(CHATS_DIR + "/")


def in_chats(path: str) -> str:
    """A path for messages: as seen from chats/."""
    return path[len(CHATS_DIR) + 1 :] if file_key(path).startswith(CHATS_DIR + "/") else f"../{path}"


def short_ids_in(name: str) -> list[str]:
    """What could be a chat's short id in a file name: everything after each "__". There can be more
    than one: titles and ids may have underscores too ("What now?" gives What now___04444444.url)."""
    stem = file_key(name).removesuffix(".url")
    return [stem[n + 2 :] for n in range(len(stem) - 1) if stem.startswith("__", n)]


def title_in(name: str, chat_id: str) -> str:
    """The title part of a file name that someone else gave to a chat's file."""
    stem = re.sub(r"\.url$", "", name, flags=re.IGNORECASE)
    for short in reversed(id_prefixes(chat_id)):
        if file_key(stem).endswith(file_key(f"__{short}")):
            return stem[: -len(short) - 2]
    return stem


class Actual:
    """TagStudio's side and the files on disk; entries and links are read when they're needed."""

    def __init__(self, lib: OpenLibrary, read_all: bool) -> None:
        self.lib = lib
        self.files = list_chat_files(lib.library_dir)
        self.tags = lib.tags()
        self.paths = lib.entry_paths()
        self.ids_by_path: dict[str, list[int]] = {}
        for entry_id, path in sorted(self.paths.items()):
            self.ids_by_path.setdefault(file_key(path), []).append(entry_id)
        in_chats_dir = [i for path, ids in self.ids_by_path.items() if path.startswith(CHATS_DIR + "/") for i in ids]
        self._entries = lib.entries(in_chats_dir) if read_all else {}
        self._links: dict[str, str | None] = {}
        self._followers: dict[tuple[float, int], list[int]] | None = None
        if read_all:
            # Windows: the virus scanner looks at every new file when it's first read, which takes
            # milliseconds each; several at once make a big import three times as fast (measured)
            paths = [f.path for f in self.files.values()]
            with ThreadPoolExecutor(16) as pool:
                self._links = dict(zip(paths, pool.map(self._read_link, paths)))
        self.lost: dict[str, list[str]] = {}  # short id -> paths of entries in chats/ whose file is gone
        for path in self.ids_by_path:
            if path.startswith(CHATS_DIR + "/") and path not in self.files:
                for short in short_ids_in(file_name(path)):
                    self.lost.setdefault(short, []).append(path)

    def entry(self, entry_id: int) -> TsEntry | None:
        if entry_id not in self._entries:
            self._entries.update(self.lib.entries([entry_id]))
        return self._entries.get(entry_id)

    def ids_at(self, path: str) -> list[int]:
        return self.ids_by_path.get(file_key(path), [])

    def has_file(self, path: str) -> bool:
        key = file_key(path)
        return key in self.files or not key.startswith(CHATS_DIR + "/") and (self.lib.library_dir / path).is_file()

    def url_files_elsewhere(self) -> list[str]:
        """.url files outside chats/. Looked up on the disk, because TagStudio may not have looked since; and
        only when a chat's file can't be found, because the library may be large."""
        top, found = self.lib.library_dir, []
        for folder, below, names in os.walk(top):
            if Path(folder) == top:
                below[:] = [f for f in below if f.lower() not in (CHATS_DIR, CHATLIB_DIR.lower(), TAGSTUDIO_DIR.lower())]
            found += [(Path(folder) / name).relative_to(top).as_posix() for name in names if name.lower().endswith(".url")]
        return found

    def entry_that_followed(self, path: str) -> int | None:
        """The entry for a file that was renamed or moved once more after TagStudio's last look: its own path
        leads nowhere, but it has this file's size and time. That's how TagStudio itself recognises renamed
        files, and it's sure, because chatlib gives every file its own time. None if there isn't exactly one."""
        if self._followers is None:
            gone = [i for i, p in self.paths.items() if p.lower().endswith(".url") and not self.has_file(p)]
            self._followers = {}
            for entry_id, key in self.lib.sizes_and_times(gone).items():
                self._followers.setdefault(key, []).append(entry_id)
        dates = self.lib.code.file_dates((self.lib.library_dir / path).stat())
        fitting = self._followers.get((dates["date_modified"], dates["file_size"]), [])
        return fitting[0] if len(fitting) == 1 else None

    def _read_link(self, path: str) -> str | None:
        file = self.lib.library_dir / path
        return use_file(lambda: read_url_file(file), file)

    def link(self, path: str) -> str | None:
        """The link in a .url file, as read_url_file() gives it."""
        if path not in self._links:
            self._links[path] = self._read_link(path)
        return self._links[path]


def same_text(a: str, b: str) -> bool:
    """Whether two field texts are the same for a reader: TagStudio's window changes line ends and
    no-break spaces when it saves a text (tested), and spaces around a text can't be seen."""

    def plain(text: str) -> str:
        return re.sub(r"\r\n?|\u2028|\u2029", "\n", text).replace("\u00a0", " ").strip()

    return a == b or plain(a) == plain(b)


def shorten(text: str, limit: int = 100) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def side_by_side(a: str, b: str, limit: int = 100) -> tuple[str, str]:
    """Two texts for a question: line breaks can be seen, and long texts are shown where they differ."""
    start = 0
    if max(len(a), len(b)) > limit:
        same = next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        start = max(0, same - limit // 3)

    def part(text: str) -> str:
        return repr(("…" if start else "") + text[start : start + limit] + ("…" if start + limit < len(text) else ""))

    return part(a), part(b)


# --------------------------------------------------------------------------- planning a write (M4)


class Unclear(Exception):
    """Something about one chat that only the user can decide."""


class Planner:
    """Compares the three sides of a write and says what to change and what to ask.

    Before the first change (`started` is False) all questions are collected, and the plan is made as
    if you agree to every one: so they all come at once, and with the right code the plan is ready.
    Nothing is done without that code. Once a write has started, nothing is asked any more: what was
    changed in TagStudio meanwhile is left as it is, and the next `sync` asks about it.
    """

    def __init__(self, write: Write, actual: Actual, *, started: bool = False) -> None:
        self.write = write
        self.actual = actual
        self.started = started
        self.plan = Plan()
        self.known: list[KnownTag] = []
        self.needed: dict[KnownTag, bool] = {}  # tags asked for so far -> whether they'll be there
        self.named = {tuple(n) for n in write.named}
        self._own_things = 0  # chats with tags or fields of the user's own in TagStudio
        self._paths_by_short_id: dict[str, list[str]] | None = None
        self._strays: dict[str, list[str]] | None = None
        self._short_id_counts: Counter[str] | None = None
        # which chat each file belongs to: only where chatlib itself put it counts, so a `file` that was
        # mixed up by hand in chat.json can't bring two chats together
        self.owners = {file_key(chat["file"]): chat_id for chat_id, chat in write.last.chats.items() if chat["file"]}
        titles = {chat_id: chat["title"] for chat_id, chat in write.last.chats.items()}
        titles.update({chat["id"]: chat["title"] for chat in write.target.chats})
        self._titles = Counter(map(file_key, titles.values()))

    def run(self) -> Plan:
        self.match_tags()
        for tag in self.known:
            if tag.target is not None and (self.write.everything or tag.form in self.write.tags):
                if tag.id is None:
                    self.need(tag)
                else:
                    self.compare_tag(tag)
        if self.write.everything:
            ids = [chat["id"] for chat in self.write.target.chats]
            ids += [chat_id for chat_id in self.write.last.chats if chat_id not in self.write.target.chat_by_id]
        else:
            ids = self.write.chats
        for chat_id in ids:
            try:
                self.plan_chat(chat_id)
            except Unclear as e:
                self.problem(str(e))
                self.plan.unwritten.add(chat_id)
        if self.write.everything:
            self.note_leftovers()
        return self.plan

    # ---- asking and noting

    def ask(self, conflict: Conflict) -> bool:
        """A difference that this write would overwrite: whether to do it."""
        if not self.started:
            self.plan.conflicts.setdefault(conflict.id, conflict)
            return True
        if conflict.id in self.write.approved:
            return True
        self.leave(conflict)
        return False

    def differs(self, conflict: Conflict, *named: str) -> bool:
        """A difference in something that is the same in our files as at the last write: `sync` asks
        about it, other commands leave it as it is and only mention it (W1). But when the user has
        named exactly this (`tag`, `untag` or `rename`), it's done: nothing gets lost by it."""
        if self.write.everything:
            return self.ask(conflict)
        if named in self.named:
            return True
        self.leave(conflict)
        return False

    def leave(self, conflict: Conflict) -> None:
        where = f"in {conflict.side}" if conflict.side == "TagStudio" else "on the disk"
        self.note(f"{conflict.what}: {conflict.there} {where}, but {conflict.here} here. Left as it is; `sync` asks about it")

    def problem(self, text: str) -> None:
        """Something only the user can solve: nothing is written, or, once the write has started, it's
        left as it is, and the next `sync` stops there."""
        if self.started:
            self.note(f"{text}. Left as it is")
        elif text not in self.plan.problems:
            self.plan.problems.append(text)

    def note(self, text: str) -> None:
        if text not in self.plan.notes:
            self.plan.notes.append(text)

    def line(self, kind: str, text: str) -> None:
        self.plan.lines.append((kind, text))

    def shown(self, chat_id: str, title: str) -> str:
        """A chat's title for messages; with its id if another chat has the same title."""
        return title if self._titles[file_key(title)] < 2 else f"{title} ({chat_id.removesuffix(BEFORE)})"

    # ---- tags

    def match_tags(self) -> None:
        """Find out which of TagStudio's tags is which tag of tags.json (F2).

        TagStudio never uses a number again in one library, so the number (ts_id) is normally right,
        also when the tag was renamed there. But in a rebuilt library, or when an older database was
        put back, the same numbers may belong to other tags, also to the user's own. So the number
        counts together with the name; then the name alone; and the number alone only when nothing
        speaks against it. When it's unclear, the tag counts as gone, and the question says why.
        """
        last, target, tags = self.write.last, self.write.target, self.actual.tags
        numbers, exchanged = numbers_at_last_write(last, target)
        if exchanged:
            names_put_right = ", ".join(map(repr, exchanged))
            self.note(f"the numbers (ts_id) of these tags were mixed up in {TAGS_FILE}, and are put right by name: {names_put_right}")
            for tag, (number, sure) in zip(target.tags, numbers):  # once for this write: new tags change the numbers
                tag["ts_id"] = number if sure else None
        for form, tag, (number, sure) in zip(target.forms, target.tags, numbers):
            self.known.append(KnownTag(form, tag, last.tags.get(number), number, sure))
        used = {k.old_id for k in self.known}
        self.known += [KnownTag(last.shown(n), None, tag, n) for n, tag in last.tags.items() if n not in used]
        self.by_old_id = {k.old_id: k for k in self.known if k.old_id is not None}

        by_form: dict[str, list[int]] = {}
        for tag_id in tags:
            if tag_id >= FIRST_FREE_TAG_ID:
                by_form.setdefault(tag_key(self.shown_there(tag_id)), []).append(tag_id)
        taken: set[int] = set()

        def found(known: KnownTag, tag_id: int) -> None:
            known.id, known.state = tag_id, "found"
            taken.add(tag_id)
            if known.target is not None and known.old_id not in (None, tag_id):
                self.note(f"tag {known.form!r} found again by its name: number {known.old_id} -> {tag_id}")

        def names(known: KnownTag) -> list[tuple[str, int | None]]:
            """Its name and disambiguation, at the last write and now."""
            both = [known.last] if known.last else []
            both += [synced_tag(target, known.target)] if known.target else []
            return [(tag_key(t["name"]), t["disambiguation"]) for t in both]

        # 1. the number and the name fit
        for k in self.known:
            there = tags.get(k.old_id)
            if there is not None and (tag_key(there.name), not_built_in(there.disambiguation)) in names(k):
                found(k, k.old_id)

        def by_name(tags_to_find: list[KnownTag], shown: Callable[[KnownTag], str]) -> None:
            for k in tags_to_find:
                if k.id is None and k.target is not None and k.state == "new":
                    fitting = [i for i in by_form.get(tag_key(shown(k)), []) if i not in taken]
                    if len(fitting) == 1:
                        found(k, fitting[0])
                    elif fitting:
                        k.state = "unclear"

        # 2. the name alone, as in a rebuilt library
        written = [k for k in self.known if k.last is not None]
        by_name(written, lambda k: k.form)
        # 3. the number: with the same name and another parent in brackets; or alone, if most numbers are
        #    still there, and most of these have proved right: the tag was moved or renamed in TagStudio
        there_still = sum(k.old_id in tags for k in written)
        for same_name in (True, False):
            proved_right = sum(k.id == k.old_id for k in written)
            trust_numbers = 2 * there_still > len(written) and 2 * proved_right > there_still
            for k in self.known:
                there = tags.get(k.old_id)
                if k.id is not None or k.target is None or k.state == "unclear" or there is None or there.id in taken:
                    continue
                if k.last is None:
                    right = k.old_id in self.write.made
                elif same_name:
                    right = k.sure and tag_key(there.name) in [name for name, _parent in names(k)]
                else:
                    right = k.sure and trust_numbers and not self.taken_off_every_chat(k)
                if right:
                    found(k, k.old_id)
        # 4. the name at the last write, if the tag was renamed in tags.json since; then the name alone for new
        #    entries in tags.json: a tag that TagStudio has already is taken over
        by_name(written, lambda k: last.shown(k.old_id))
        new = [k for k in self.known if k.last is None]
        by_name(new, lambda k: k.form)
        renamed = {i: k for k in written if (i := k.id) is not None and k.target is not None}
        for k in new:
            if k.id is None:
                k.renamed = next((renamed[i] for i in by_form.get(tag_key(k.form), []) if i in renamed), None)
        for k in self.known:
            if k.state == "new" and (k.last is not None or k.old_id in self.write.made):
                k.state = "gone"

        self.by_id = {k.id: k for k in self.known if k.id is not None}
        self.by_form = self.plan.tags_by_form = {k.form: k for k in self.known if k.target is not None}
        gone = [k for k in written if k.target is not None and k.state == "gone"]
        if self.write.everything and len(gone) >= 3 and len(gone) == sum(k.target is not None for k in written):
            self.note(f"TagStudio has none of the tags in {TAGS_FILE}: its library looks new or rebuilt")
        hidden = [k.form for k in self.by_form.values() if k.target["disambiguation"] and not self.found_by_its_form(k.target, k.form)]
        if self.write.everything and hidden:
            self.note(
                f"TagStudio's search doesn't find {', '.join(map(repr, hidden))} by that name: to change that, add it to the"
                f" tag's aliases in {TAGS_FILE}"
            )
        dropped = [k.form for k in self.known if k.target is None and k.id is not None]
        if self.write.everything and dropped:
            self.note(f"no longer in {TAGS_FILE}, but TagStudio keeps the tag itself: {', '.join(sorted(dropped))}")

    @staticmethod
    def found_by_its_form(tag: dict, form: str) -> bool:
        """Whether searching TagStudio for a tag's shown name, like "Mods (VS)", finds it."""
        return tag_key(form) in map(tag_key, tag["aliases"])

    def taken_off_every_chat(self, known: KnownTag) -> bool:
        """Whether chats had this tag at the last write, and none that is still there has its number now:
        then the number probably belongs to another tag."""
        had_it = False
        for chat in self.write.last.chats.values():
            if known.old_id in chat["tags"] and chat["file"]:
                for entry_id in self.actual.ids_at(chat["file"]):
                    entry = self.actual.entry(entry_id)
                    if entry is not None:
                        had_it = True
                        if known.old_id in entry.tags:
                            return False
        return had_it

    def need(self, tag: KnownTag) -> bool:
        """This tag must be in TagStudio: plan to make it, after its parents. False: it's left alone."""
        if tag.id is not None:
            return True
        if tag not in self.needed:
            self.needed[tag] = self._plan_new_tag(tag)
        return self.needed[tag]

    def _plan_new_tag(self, tag: KnownTag) -> bool:
        if tag.state == "unclear":
            self.problem(f"TagStudio has several tags shown as {tag.form!r}: rename or delete all but one there (Tag Manager)")
            return False
        if tag.renamed is not None:
            other = tag.renamed
            keep = self.how_to_keep(other, "name", self.actual.tags[other.id].name).replace("give this tag", f"give the tag {other.form!r}")
            if not self.ask(Conflict(f"tag {tag.form!r}", f"the tag {other.form!r}, renamed there", "a new tag", keep, unsure=True)):
                return False
        if tag.state == "gone":
            there, keep = "deleted", f"remove it from {TAGS_FILE}, and from the chats in {CHATS_FILE}{self.also_named_by(tag)}"
            other = self.actual.tags.get(tag.old_id)
            if other is not None and other.id not in self.by_id:
                there = f"deleted, or renamed: its number {other.id} is now the tag {other.name!r}"
                same = self.how_to_keep(tag, "name", other.name)
                keep = f"if {other.name!r} is this tag, {same}. If it was deleted, {keep}"
            if not self.ask(Conflict(f"tag {tag.form!r}", there, f"in {TAGS_FILE}", keep, unsure=other is not None)):
                return False
        if not all([self.need(self.by_form[parent]) for parent in tag.target["parents"]]):
            return False
        self.plan.new_tags.append(tag)
        self.line("tag made", tag.form)
        return True

    def also_named_by(self, tag: KnownTag) -> str:
        """If a tag goes from tags.json: where else its name has to go."""
        under = [form for form, t in self.write.target.tag_by_form.items() if tag.form in t["parents"]]
        text = f", and from the parents of {', '.join(map(repr, under))}" if under else ""
        if any(t["disambiguation"] == tag.form for t in self.write.target.tags):
            text += " (a tag that has it as disambiguation needs another parent for that, and gets a new name in brackets)"
        return text

    def still_there(self, number: int | None) -> bool:
        """Whether TagStudio still has a tag of the last write."""
        known = self.by_old_id.get(number)
        return known.id is not None if known else number in self.actual.tags

    def sides(self, tag: KnownTag) -> tuple[dict, dict, dict | None]:
        """A tag's own properties as tags.json wants them, as TagStudio has them, and as chatlib last
        wrote them. Other tags are KnownTags, or plain numbers when chatlib doesn't know them. That a
        tag is under one of TagStudio's built-in tags is the user's own business, like C4. A parent
        that was deleted there is gone from its children, too: that's no edit of theirs."""
        there, t, last = self.actual.tags[tag.id], tag.target, tag.last
        want = {
            "name": t["name"],
            "shorthand": t["shorthand"],
            "aliases": frozenset(t["aliases"]),
            "parents": frozenset(self.by_form[p] for p in t["parents"]),
            "disambiguation": None if t["disambiguation"] is None else self.by_form[t["disambiguation"]],
            "category": t["category"],
        }
        shown_under, told_apart = not_built_in(there.disambiguation), last and last["disambiguation"]
        has = {
            "name": there.name,
            "shorthand": there.shorthand,
            "aliases": there.aliases,
            "parents": frozenset(self.by_id.get(p, p) for p in there.parents if not_built_in(p) is not None),
            "disambiguation": self.by_id.get(shown_under, shown_under),
            "category": there.category,
        }
        was = last and {
            "name": last["name"],
            "shorthand": last["shorthand"],
            "aliases": frozenset(last["aliases"]),
            "parents": frozenset(self.by_old_id.get(p, p) for p in last["parents"] if self.still_there(p)),
            "disambiguation": self.by_old_id.get(told_apart, told_apart) if self.still_there(told_apart) else None,
            "category": last["category"],
        }
        return want, has, was

    def is_written(self, tag: KnownTag) -> bool:
        """Whether TagStudio has this tag exactly as tags.json wants it."""
        if tag.target is None or tag.id is None:
            return False
        want, has, _was = self.sides(tag)
        return want == has

    def shown_there(self, tag_id: int) -> str:
        """How TagStudio shows one of its tags now."""
        tag = self.actual.tags[tag_id]
        parent = self.actual.tags.get(tag.disambiguation)
        return f"{tag.name} ({parent.shorthand or parent.name})" if parent else tag.name

    def name_of(self, ref: object) -> str:
        if isinstance(ref, KnownTag):
            return ref.form
        return self.shown_there(ref) if ref in self.actual.tags else f"tag number {ref}"

    def in_brackets(self, ref: object) -> str:
        """What a tag is called in the brackets after the name of a tag below it."""
        if isinstance(ref, KnownTag):
            known = ref.target or ref.last  # the last one: it was deleted in tags.json
            return known["shorthand"] or known["name"]
        there = self.actual.tags.get(ref)
        return there.shorthand or there.name if there else f"tag number {ref}"

    def not_in_tags_json(self, refs: Iterable[object]) -> list[str]:
        """Which of TagStudio's tags tags.json doesn't have (any more), each after the one it has in brackets."""
        names: dict[str, None] = {}
        for number in sorted(ref.id if isinstance(ref, KnownTag) else ref for ref in refs if ref is not None):
            chain = []
            while number in self.actual.tags and (number not in self.by_id or self.by_id[number].target is None):
                chain.append(self.shown_there(number))
                number = not_built_in(self.actual.tags[number].disambiguation)
            names.update(dict.fromkeys(reversed(chain)))
        return list(names)

    def readable(self, key: str, value: object) -> str:
        if key == "aliases":
            return ", ".join(sorted(value)) or "none"
        if key == "parents":
            return ", ".join(sorted(map(self.name_of, value))) or "none"
        if key == "category":
            return "yes" if value else "no"
        if value is None:
            return "none"
        return self.name_of(value) if key == "disambiguation" else str(value)

    def how_to_keep(self, tag: KnownTag, key: str, value: object) -> str:
        """What to do to keep TagStudio's side of a tag's property."""
        refs = value if key == "parents" else [value] if key == "disambiguation" else []
        missing = self.not_in_tags_json(refs)
        brackets = f" ({self.in_brackets(value)})" if key == "disambiguation" and value is not None else ""
        if key == "parents":
            value = sorted(map(self.name_of, value))
        elif key == "aliases":
            value = sorted(value)
        elif key == "disambiguation" and value is not None:
            value = self.name_of(value)
        if self.write.command == "newtag" and tag.last is None:  # not in tags.json yet, so there's nothing to edit
            texts = value if isinstance(value, list) else [] if value in (None, False) else [str(value)]
            option = {"aliases": "--alias", "parents": "--parent"}.get(key, f"--{key}")
            words = "" if key == "category" else "".join(f" {quote_word(t)}" for t in texts)
            return f"run your command again with {option}{words}" if texts else f"run your command again without {option}"
        if key == "disambiguation" and value is None:
            same_name = [f for f, t in self.write.target.tag_by_form.items() if f != tag.form and tag_key(t["name"]) == tag_key(tag.target["name"])]
            if same_name:
                return (
                    f"not possible while there's another tag of that name ({', '.join(map(repr, same_name))}): give this one"
                    f" another of its parents as disambiguation, there and in {TAGS_FILE}, or overwrite"
                )
        first = f"add {' and '.join(map(repr, missing))} to {TAGS_FILE} first (`newtag`), then " if missing else ""
        text = f'{first}in {TAGS_FILE}, give this tag "{key}": {json.dumps(value, ensure_ascii=False)}'
        if key in ("name", "shorthand", "disambiguation"):  # parts of how tags are shown, and chat.json names them that way
            new, shown = {**tag.target, key: value}, {}
            if key == "name":
                shown[tag.form] = value + tag.form[len(tag.target["name"]) :]
            elif key == "disambiguation":
                shown[tag.form] = tag.target["name"] + brackets
            for form, t in self.write.target.tag_by_form.items():
                if t["disambiguation"] == tag.form:
                    shown[form] = f"{t['name']} ({new['shorthand'] or new['name']})"
            lists = [c["tags"] for c in self.write.target.chats] + [t["parents"] for t in self.write.target.tags]
            in_use = {name for names in lists for name in names}
            changed = [f"{old!r} -> {now!r}" for old, now in shown.items() if old != now and old in in_use]
            if changed:
                text += f", and change its name wherever {CHATS_FILE} and {TAGS_FILE} use it: {', '.join(changed)}"
        return text

    def compare_tag(self, tag: KnownTag) -> None:
        """Plan the changes to a tag's own properties."""
        want, has, was = self.sides(tag)
        changes: dict[str, object] = {}
        for key, wanted in want.items():
            if has[key] == wanted:
                continue
            there, here = self.readable(key, has[key]), self.readable(key, wanted)
            only_ours = was is not None and has[key] == was[key]
            # a tag of the user's own that chatlib takes over: adding something to it loses nothing
            only_more = was is None and (not has[key] or isinstance(wanted, frozenset) and has[key] <= wanted)
            if not only_ours and not only_more:
                keep, renamed = self.how_to_keep(tag, key, has[key]), key == "name" and was is not None
                if renamed:
                    keep += f'. Or, if {there!r} is another tag of yours, give this one "ts_id": null'
                if not self.ask(Conflict(f"tag {tag.form!r}, {key}", there, here, keep, unsure=renamed)):
                    continue
            changes[key] = wanted
            self.line("tag changed", f"{tag.form}: {key} {there} -> {here}")
        if "parents" in changes:
            there = self.actual.tags[tag.id]
            if not all([self.need(parent) for parent in want["parents"]]):
                return
            changes["parents"] = want["parents"] | {p for p in there.parents if not_built_in(p) is None}
            # TagStudio clears the disambiguation when the parents change
            changes["disambiguation"] = want["disambiguation"]
            if want["disambiguation"] is None and not_built_in(there.disambiguation) is None:
                changes["disambiguation"] = there.disambiguation
        if changes:
            self.plan.change_tags.append((tag, changes))

    # ---- chats: files

    def plan_chat(self, chat_id: str) -> None:
        target = self.write.target.chat_by_id.get(chat_id)
        last = self.write.last.chats.get(chat_id)
        if target is None:
            if last is not None:
                self.plan_removal(chat_id, last)
            return
        title = self.shown(chat_id, target["title"])
        found = self.find_file(chat_id, {target["url"], last["url"]} if last else {target["url"]}, last)
        entry_ids = self.entry_ids(chat_id, found, last)
        if found is None and last is not None and not entry_ids:
            keep = f"run: remove {self.typed(chat_id)}"
            conflict = Conflict(f"chat {title}", "deleted (its file and its entry)", f"in {CHATS_FILE}", keep, chat=chat_id)
            if not self.ask(conflict):
                self.plan.unwritten.add(chat_id)
                return
        new_id = id_in_link(target["url"])
        if last is not None and last["url"] != target["url"] and id_in_link(last["url"]) == chat_id and new_id not in (None, chat_id):
            self.note(f"{title}: its link was changed, but its id is still the one of its old link: change \"id\" to {new_id}, too")
        path = self.plan_file(target, last, found, entry_ids)
        self.owners[file_key(path)] = chat_id
        if is_direct(path):
            self.plan.files[chat_id] = nfc(path)
        if entry_ids:
            self.plan_entry(target, last, path, entry_ids)
            return
        tags = [self.by_form[form] for form in target["tags"]]
        there = [tag for tag in tags if self.need(tag)]
        if len(there) == len(tags) or self.started:
            self.plan.new_entries.append((path, there, target["fields"]))
            self.line("chat added", title + (f"  [{', '.join(t.form for t in there)}]" if there else ""))
        if found is not None and last is not None:
            self.note(f"{title}: TagStudio had no entry for its file, so it's added again")

    def known_path(self, chat_id: str, last: dict | None) -> str | None:
        """Where chatlib last put a chat's file."""
        path = last and last["file"]
        return path if path and self.owners.get(file_key(path)) == chat_id else None

    def find_file(self, chat_id: str, links: set[str], last: dict | None, *, own_place: bool = False) -> str | None:
        """Where a chat's .url file is now; None: it's gone.

        Where chatlib last put it, or found by its link (G1): first among the files in chats/ whose
        name ends with the chat's short id. If chatlib had written it before, then also among all
        others that belong to no chat: renamed without the id, or moved to another folder.
        own_place: leave out this last step.
        """
        known = self.known_path(chat_id, last)
        if known and (there := self.actual.files.get(file_key(known))):
            return there.path
        steps = [self.paths_with_id(chat_id, links)]
        if last is not None and not own_place:
            strays = self.strays_with(links)
            steps += [[p for p in strays if is_direct(p)], [p for p in strays if not is_direct(p)]]
        for paths in steps:
            if len(paths) > 1:
                paths = [p for p in paths if self.actual.ids_at(p)] or paths
            if len(paths) > 1:
                names = ", ".join(map(in_chats, paths))
                chat = self.write.target.chat_by_id.get(chat_id) or last
                place = f", or move the right one back to {known}: then the others can stay" if known else ""
                raise Unclear(
                    f"several files hold the link of {self.shown(chat_id, chat['title'])}, and none is where chatlib put it:"
                    f" {names}. Delete all but one{place}"
                )
            if paths:
                return paths[0]
        return None

    def paths_with_id(self, chat_id: str, links: set[str]) -> list[str]:
        """Files directly in chats/ with a chat's short id in the name and one of these links inside."""
        if self._paths_by_short_id is None:
            self._paths_by_short_id = {}
            for file in self.actual.files.values():
                for short in short_ids_in(file_name(file.path)) if is_direct(file.path) else ():
                    self._paths_by_short_id.setdefault(short, []).append(file.path)
        found: dict[str, None] = {}
        for short in id_prefixes(chat_id):
            found.update(dict.fromkeys(self._paths_by_short_id.get(file_key(short), ())))
        return [p for p in found if self.owners.get(file_key(p), chat_id) == chat_id and self.actual.link(p) in links]

    def strays_with(self, links: set[str]) -> list[str]:
        """All .url files with one of these links that belong to no chat, wherever they are."""
        if self._strays is None:
            self._strays = {}
            in_chats_dir = [f.path for key, f in self.actual.files.items() if key not in self.owners]
            for path in [*in_chats_dir, *self.actual.url_files_elsewhere()]:
                if link := self.actual.link(path):
                    self._strays.setdefault(link, []).append(path)
        return [p for link in sorted(links) for p in self._strays.get(link, ()) if file_key(p) not in self.owners]

    def entry_ids(self, chat_id: str, found: str | None, last: dict | None) -> list[int]:
        """A chat's entries in TagStudio. After a file was renamed outside chatlib, TagStudio may still
        have the entry at the old path, or have made a second one. An old path counts only if no file
        is there: a file that is there has its own entry."""
        paths = []
        for path in (self.known_path(chat_id, last), self.write.was_at.get(chat_id)):
            if path and not self.actual.has_file(path):
                paths.append(path)
        if found:
            paths.append(found)
        for short in id_prefixes(chat_id):
            for path in self.actual.lost.get(file_key(short), ()):
                if self.owners.get(path, chat_id) == chat_id and self.is_only_one_with(short):
                    paths.append(path)
        ids: dict[int, None] = {}
        for path in paths:
            ids.update(dict.fromkeys(self.actual.ids_at(path)))
        if not ids and found and last is not None:
            follower = self.actual.entry_that_followed(found)
            if follower is not None and self.owners.get(file_key(self.actual.paths[follower]), chat_id) == chat_id:
                ids[follower] = None
        return list(ids)

    def is_only_one_with(self, short: str) -> bool:
        """Whether no two chats share this short id: ids made of words often start alike."""
        if self._short_id_counts is None:
            ids = self.write.last.chats.keys() | self.write.target.chat_by_id.keys()
            self._short_id_counts = Counter(file_key(s) for chat_id in ids for s in id_prefixes(chat_id))
        return self._short_id_counts[file_key(short)] < 2

    def free_path(self, chat: dict, own: str | None, entry_ids: list[int]) -> str:
        """The path for a chat's file: where it is now if the name still fits, or a new one."""
        chat_id = chat["id"]

        def taken(name: str) -> bool:
            """By another file, by another chat, or by an entry of another file that is gone: TagStudio
            can't have two entries with one path."""
            key = file_key(f"{CHATS_DIR}/{name}")
            another_file = key in self.actual.files and key != (own and file_key(own))
            another_entry = any(i not in entry_ids for i in self.actual.ids_at(key))
            return another_file or another_entry or self.owners.get(key, chat_id) != chat_id

        names = [f"{file_title(chat['title'])}__{short}.url" for short in id_prefixes(chat_id)]
        path = f"{CHATS_DIR}/{chat_file_name(chat['title'], chat_id, {file_key(n) for n in names if taken(n)})}"
        whole = str(self.actual.lib.library_dir / path)
        if len(whole) > PATH_LIMIT and not _long_paths_work():
            raise Unclear(
                f"The path of {self.shown(chat_id, chat['title'])} is too long for Windows ({len(whole)} characters,"
                f" {PATH_LIMIT} at most): give it a shorter title, or move the library to a folder nearer to the top"
            )
        return path

    def plan_file(self, chat: dict, last: dict | None, found: str | None, entry_ids: list[int]) -> str:
        """Make, rename or repair the chat's .url file; returns its path afterwards."""
        chat_id, url = chat["id"], chat["url"]
        title = self.shown(chat_id, chat["title"])
        if found is None:
            path = self.free_path(chat, None, entry_ids)
            self.plan.write_files.append((path, url))
            if entry_ids:
                self.note(f"{title}: its file was missing, so it's made again")
                self.line("file made again", in_chats(path))
            return path
        path = found
        if not is_direct(found) or not name_fits(file_name(found), chat["title"], chat_id) or nfc(found) != found:
            wanted = self.free_path(chat, found, entry_ids)
            rename = True
            if last is not None and nfc(found) != last["file"]:  # renamed or moved outside chatlib
                keep = f"run: rename {self.typed(chat_id)} {quote_word(title_in(file_name(found), chat_id))}"
                if not is_direct(found):
                    keep = (
                        "chatlib keeps its files directly in chats/, so it can't stay there. To have it in that folder"
                        " too, put a copy there afterwards"
                    )
                conflict = Conflict(f"{title}, file name", in_chats(found), in_chats(wanted), keep, "the file", chat=chat_id)
                rename = self.differs(conflict, "title", chat_id)
                if not rename:
                    self.plan.left.setdefault(chat_id, {})["file"] = last["file"]
            if rename:
                path = wanted
                self.plan.was_at[chat_id] = nfc(found)
                self.plan.rename_files.append((found, path))
                self.line("chat renamed", f"{in_chats(found)} -> {in_chats(path)}")
        link = self.actual.link(found)
        if link != url:
            if link == "":
                rewrite = True
                self.note(f"{title}: its file was empty, so it's written again")
            elif last is not None and link == last["url"]:
                rewrite = True
            else:
                keep = f"in {CHATS_FILE}, give this chat that url (or move the right file back)"
                shown = "no link that chatlib can read" if link is None else link
                rewrite = self.ask(Conflict(f"{title}, link in its file", shown, url, keep, "the file", chat=chat_id))
            if rewrite:
                self.plan.write_files.append((path, url))
                self.line("link written", f"{title}: {url}")
        return path

    # ---- chats: entries, tags, fields

    def plan_entry(self, chat: dict, last: dict | None, path: str, entry_ids: list[int]) -> None:
        main, *doubles = entry_ids
        entries = [e for e in map(self.actual.entry, entry_ids) if e is not None]
        if not entries:
            return  # removed this very moment: the next look at the library shows it
        for double in doubles:
            # TagStudio made a second entry when it met a renamed file before chatlib did
            self.plan.merges.append((double, main))
            self.note(f"{self.shown(chat['id'], chat['title'])}: TagStudio had two entries for it, now merged")
        if entries[0].path != nfc(path):
            self.plan.moves.append((main, path))
        elif entries[0].filename != nfc(file_name(path)):
            self.plan.file_columns.append((main, path))
        if any(written == path for written, _link in self.plan.write_files[-1:]):
            self.plan.new_dates.append((main, path))
        tags = frozenset().union(*(e.tags for e in entries))
        fields = [f for e in entries for f in e.fields]
        actions = [*self.compare_tags(chat, last, main, tags), *self.compare_fields(chat, last, main, fields)]
        if not doubles:  # after a merge the fields are new ones: the next look at the library handles them
            for action in actions:
                action()

    def compare_tags(self, chat: dict, last: dict | None, entry_id: int, there: frozenset[int]) -> Iterator[Callable[[], None]]:
        chat_id, plan = chat["id"], self.plan
        title = self.shown(chat_id, chat["title"])
        want = {self.by_form[form]: None for form in chat["tags"]}
        was = {self.by_old_id[n] for n in last["tags"] if n in self.by_old_id} if last else set()
        has = {self.by_id[n]: None for n in sorted(there) if n in self.by_id}
        if self.write.everything and any(n not in self.by_id for n in there):
            self._own_things += 1
        for tag in want:
            if tag in has:
                continue
            is_named = ("tag", chat_id, tag.form) in self.named
            if tag in was and tag.id is not None and not (self.started and tag.id != tag.old_id):
                keep = f"run: untag {self.typed(chat_id)} {quote_word(tag.form)}"
                conflict = Conflict(f"{title}, tag {tag.form!r}", "not tagged", "tagged", keep, chat=chat_id)
                add = self.differs(conflict, "tag", chat_id, tag.form)
            elif tag in was and tag.id is None and not self.write.everything and not is_named:
                self.note(f"tag {tag.form!r} was deleted or renamed in TagStudio; `sync` asks about it")
                add = False
            else:  # a new tag for this chat, or one that this very write has made again
                add = self.need(tag)
            if add:
                self.line("tag added to a chat", f"{title}: {tag.form}")
                yield lambda tag=tag: plan.tag_chats.setdefault(tag, []).append(entry_id)
        for tag in was:
            if tag.id is None and tag not in want and ("tag", chat_id, tag.form) in self.named:
                self.note(f"{title}: tag {tag.form!r} was deleted or renamed in TagStudio, so it can't be taken off there")
        for tag in has:
            if tag in want or (tag.target is None and tag not in was):
                continue  # as it should be, or a tag chatlib no longer manages
            remove = tag in was
            if not remove:
                keep = f"run: tag {self.typed(chat_id)} {quote_word(tag.form)}"
                conflict = Conflict(f"{title}, tag {tag.form!r}", "tagged", "not tagged", keep, chat=chat_id)
                remove = self.differs(conflict, "tag", chat_id, tag.form)
            if remove:
                self.line("tag taken off a chat", f"{title}: {tag.form}")
                yield lambda tag=tag: plan.untag_chats.setdefault(tag, []).append(entry_id)

    def compare_fields(self, chat: dict, last: dict | None, entry_id: int, there: list[TsField]) -> Iterator[Callable[[], None]]:
        chat_id, plan = chat["id"], self.plan
        title = self.shown(chat_id, chat["title"])
        want, was = chat["fields"], last["fields"] if last else {}
        if self.write.everything and any(not f.is_text or f.name not in want for f in there):
            self._own_things += 1
        for name in [*want, *(n for n in was if n not in want)]:
            wanted, before = want.get(name), was.get(name)
            have = [f for f in there if f.is_text and f.name == name]
            if wanted is not None and any(same_text(f.value, wanted) for f in have):
                continue
            unchanged = [f for f in have if before is not None and same_text(f.value, before)]
            shown = [side_by_side(f.value, wanted or before or "") for f in have]
            conflict = Conflict(
                f"{title}, field {name!r}",
                " / ".join(text for text, _here in shown) or "no such field",
                "removed" if wanted is None else shown[0][1] if shown else repr(shorten(wanted)),
                self.keep_field(chat_id, have[0]) if have else f"run: field {self.typed(chat_id)} --remove {quote_word(name)}",
                chat=chat_id,
                whole="\n".join([wanted or "", *(f.value for f in have)]),
            )
            if wanted is None:  # taken out of chat.json
                gone = unchanged or [f for f in have if not f.value.strip()]  # an empty one holds nothing to lose
                if have and not gone:
                    if self.ask(conflict):
                        gone = have
                    else:
                        plan.left.setdefault(chat_id, {}).setdefault("fields", {})[name] = before
                for f in gone:
                    self.line("field removed", f"{title}: {name}")
                    yield lambda f=f: plan.remove_fields.append((entry_id, f))
                continue
            is_named = ("field", chat_id, name) in self.named
            if before is not None and same_text(before, wanted) and not is_named:  # only TagStudio's side changed
                act = self.differs(conflict)
            elif unchanged or not have and (before is None or is_named):  # only our side changed
                act = True
            else:
                act = self.ask(conflict)
            if not act:
                continue
            old = (unchanged or have or [None])[0]
            if old is None:
                self.line("field added", f"{title}: {name} = {shorten(wanted)}")
                yield lambda name=name, wanted=wanted: plan.add_fields.append((entry_id, name, wanted))
            else:
                self.line("field changed", f"{title}: {name} = {shorten(wanted)}")
                yield lambda old=old, wanted=wanted: plan.change_fields.append((entry_id, old, wanted))

    def keep_field(self, chat_id: str, there: TsField) -> str:
        """How to take over TagStudio's text of a field."""
        text = there.value.strip()
        if not text:
            return f"run: field {self.typed(chat_id)} --remove {quote_word(there.name)}"
        if "\n" in text or len(text) > 200:
            return f"in {CHATS_FILE}, give this chat the field {json.dumps(there.name)} with TagStudio's text"
        return f"run: field {self.typed(chat_id)} {quote_word(f'{there.name}={text}')}"

    def typed(self, chat_id: str) -> str:
        """A chat as a word of a printed command: its id, or its link if the id looks like an option."""
        if not chat_id.startswith("-"):
            return chat_id
        return quote_word((self.write.target.chat_by_id.get(chat_id) or self.write.last.chats[chat_id])["url"])

    # ---- chats: removing

    def plan_removal(self, chat_id: str, last: dict) -> None:
        """The chat isn't in chat.json (any more): delete its file and its entry (C3). A file that was
        moved to another folder, or renamed without the chat's id, is left where it is."""
        title = self.shown(chat_id, last["title"])
        found = self.find_file(chat_id, {last["url"]}, last, own_place=True)
        entry_ids = self.entry_ids(chat_id, found, last)
        if found is None:
            elsewhere = ", ".join(map(in_chats, self.strays_with({last["url"]})))
            if elsewhere:
                self.note(f"{title}: there's another file with its link, which stays: {elsewhere}")
            if not entry_ids:
                return
        extras, whole = [], []
        for entry in filter(None, map(self.actual.entry, entry_ids)):
            own = [n for n in sorted(entry.tags) if n in self.actual.tags and self.tag_added_there(n, last)]
            extras += [f"tag {self.name_of(self.by_id.get(n, n))!r}" for n in own]
            for f in entry.fields:
                if not f.is_text or f.name not in last["fields"] or not same_text(f.value, last["fields"][f.name]):
                    extras.append(f"field {f.name!r}: {shorten(f.value, 60)!r}")
                    whole.append(f.value)
        there = f"has things added there: {', '.join(extras)}" if extras else "still there"
        agreed = True
        if self.write.everything or extras:
            here = f"not in {CHATS_FILE}" if self.write.everything else "to be removed"
            keep = self.how_to_add_again(chat_id, last) if self.write.everything else "do nothing"
            whole_text = "\n".join(whole)
            agreed = self.ask(Conflict(f"chat {title}", there, here, keep, chat=chat_id, whole=whole_text, deletes_chat=True))
        if found is not None and self.actual.link(found) not in ("", last["url"]):
            link = self.actual.link(found) or "no link that chatlib can read"
            keep = "rename that file, so that it isn't taken for this chat"
            conflict = Conflict(f"{title}, link in its file", link, last["url"], keep, "the file", chat=chat_id)
            agreed = self.ask(conflict) and agreed
        if not agreed:
            self.plan.unwritten.add(chat_id)
            return
        if found is not None:
            self.plan.was_at[chat_id] = nfc(found)
            self.plan.delete_files.append(found)
        self.plan.remove_entries += entry_ids
        self.line("chat removed", title)

    def how_to_add_again(self, chat_id: str, last: dict) -> str:
        """The command that brings a chat back: `add` takes its tags and fields from last-sync.json."""
        if chat_id.endswith(BEFORE):
            other = self.write.target.chat_by_id[chat_id.removesuffix(BEFORE)]["title"]
            return f"another chat has its id now: in {CHATS_FILE}, give {other} its own id again, and then run `sync` once more"
        words = ["add", last["url"], last["title"]]
        words += [f"--id={chat_id}"] if id_in_link(last["url"]) != chat_id else []
        words += ["--platform", last["platform"]] if last["platform"] not in (None, platform_of(last["url"])) else []
        return "run: " + " ".join(map(quote_word, words))

    def tag_added_there(self, number: int, last: dict) -> bool:
        known = self.by_id.get(number)
        return known is None or known.old_id not in last["tags"]

    # ---- the rest

    def note_leftovers(self) -> None:
        moving = {old for old, _new in self.plan.rename_files}
        strays = [f.path for key, f in self.actual.files.items() if is_direct(f.path) and key not in self.owners]
        strays = sorted(in_chats(p) for p in strays if p not in moving)
        self.plan.strays = strays
        if self._own_things:
            self.note("tags and fields you added yourself in TagStudio stay as they are (chatlib doesn't manage them)")


def not_built_in(tag_id: int | None) -> int | None:
    """None for one of TagStudio's built-in tags."""
    return None if tag_id is None or tag_id < FIRST_FREE_TAG_ID else tag_id


# --------------------------------------------------------------------------- doing a write (M4)


def use_file(action: Callable[[], Any], path: Path) -> Any:
    """Read or change a file; again for a few seconds while another program holds it."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        try:
            return action()
        except PermissionError as e:
            if time.monotonic() >= deadline:
                raise LockedError(f"{path} is in use by another program, or write-protected ({e.strerror})") from None
            time.sleep(WAIT_PAUSE)


FIELDS_AT_ONCE = 10  # chats whose fields are read again together, right before they're changed: about 0.05 s


def apply_plan(plan: Plan, lib: OpenLibrary, actual: Actual, tags_made: Callable[[], None], *, careful: bool = True) -> bool:
    """Do everything in a plan: files first, then TagStudio (S4).

    tags_made: called right after the new tags are made. careful: stop before TagStudio's part if
    something was saved there since chatlib looked; the answer is then False, and it has to look again.

    A long write takes seconds, in which the user may save something in TagStudio or in a file. So
    everything that could get lost by a change is read again right before it, and left alone if it isn't
    as it was when the plan was made: the next look at the library then notices.
    """
    folder = lib.library_dir
    renamed = {file_key(new): old for old, new in plan.rename_files}
    times = FileTimes(f.modified_ns for f in actual.files.values())

    def step(text: str, action: Callable[..., object], *args: object) -> None:
        checkpoint(text)
        action(*args)

    def as_seen(path: str) -> bool:
        """Whether a file still has the link that chatlib saw in it, or still isn't there."""
        old, file = renamed.get(file_key(path), path), folder / path
        if not actual.has_file(old):
            return not file.exists()
        return file.exists() and use_file(lambda: read_url_file(file), file) == actual.link(old)

    def unchanged(entry_ids: list[int]) -> list[int]:
        """The entries that still have the fields that chatlib saw."""
        now = lib.entries(entry_ids)
        return [i for i in entry_ids if i in now and now[i].fields == actual.entry(i).fields]

    if plan.rename_files or plan.write_files:
        (folder / CHATS_DIR).mkdir(exist_ok=True)
    for path in filter(as_seen, plan.delete_files):
        step("delete a file", use_file, lambda path=path: (folder / path).unlink(missing_ok=True), folder / path)
    for old, new in plan.rename_files:
        # Windows: os.rename refuses to replace another file
        step("rename a file", use_file, lambda old=old, new=new: os.rename(folder / old, folder / new), folder / old)
    for path, link in plan.write_files:
        if not as_seen(path):
            continue
        write = lambda path=path, link=link: write_url_file(folder, in_chats(path), link, times)  # noqa: E731
        step("write a file", use_file, write, folder / path)
    if careful and any(getattr(plan, name) for name in Plan.FILE_ACTIONS) and lib.changed_outside():
        return False

    def number(tag: KnownTag | int | None) -> int | None:
        return tag.id if isinstance(tag, KnownTag) else tag

    def make_tag(tag: KnownTag) -> None:
        t, by_form = tag.target, plan.tags_by_form
        tag.id = lib.add_tag(
            t["name"],
            shorthand=t["shorthand"],
            aliases=t["aliases"],
            parents=[number(by_form[p]) for p in t["parents"]],
            disambiguation=number(by_form[t["disambiguation"]]) if t["disambiguation"] else None,
            category=t["category"],
        )

    for tag in plan.new_tags:
        step("make a tag", make_tag, tag)
    if plan.new_tags:
        tags_made()
    for tag, changes in plan.change_tags:
        changes = dict(changes)
        if "parents" in changes:
            changes["parents"] = {number(p) for p in changes["parents"]}
        if "disambiguation" in changes:
            changes["disambiguation"] = number(changes["disambiguation"])
        if "aliases" in changes:
            changes["aliases"] = sorted(changes["aliases"])
        step("change a tag", lib.change_tag, tag.id, changes, actual.tags[tag.id])
    for double, main in plan.merges:
        step("merge entries", lib.merge_entries, double, main)
    for entry_id, path in plan.moves:
        step("move an entry", lib.move_entry, entry_id, path)
    for entry_id, path in plan.file_columns:
        step("set a file name", lib.fix_filename, entry_id, path)
    new = [NewEntry(path, frozenset(number(t) for t in tags), fields) for path, tags, fields in plan.new_entries]
    for start in range(0, len(new), ENTRY_BATCH):
        step("add entries", lib.add_entries, new[start : start + ENTRY_BATCH])
    if to_remove := unchanged(plan.remove_entries):
        step("remove entries", lib.remove_entries, to_remove)
    for tag, entry_ids in plan.tag_chats.items():
        step("tag chats", lib.tag_entries, tag.id, entry_ids)
    for tag, entry_ids in plan.untag_chats.items():
        step("untag chats", lib.untag_entries, tag.id, entry_ids)
    fields: dict[int, list[tuple]] = {}  # entry -> what to do with its fields
    for entry_id, old, value in plan.change_fields:
        fields.setdefault(entry_id, []).append(("change a field", lib.change_field, entry_id, old, value))
    for entry_id, name, value in plan.add_fields:
        fields.setdefault(entry_id, []).append(("add a field", lib.add_field, entry_id, name, value))
    for entry_id, old in plan.remove_fields:
        fields.setdefault(entry_id, []).append(("remove a field", lib.remove_field, entry_id, old))
    for start in range(0, len(fields), FIELDS_AT_ONCE):
        for entry_id in unchanged(list(fields)[start : start + FIELDS_AT_ONCE]):
            for words, action, *args in fields[entry_id]:
                step(words, action, *args)
    if plan.new_dates:
        step("read file dates", lib.refresh_file_dates, plan.new_dates)
    return True


def file_hash(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


class Unfinished:
    """.chatlib/unfinished.json: the write that is being done, so a cut-off one can be finished."""

    def __init__(self, library_dir: Path) -> None:
        self.library_dir = library_dir
        self.path = library_dir / CHATLIB_DIR / UNFINISHED_FILE
        self.before: dict[str, str | None] = {}  # chat.json and tags.json as they were when chatlib read them
        self.backup = ""

    def look_at_files(self) -> None:
        """Remember chat.json and tags.json as they are now, just before they're read."""
        self.before = {name: file_hash(self.library_dir / name) for name in (CHATS_FILE, TAGS_FILE)}

    def save(self, write: Write) -> None:
        data = {
            "format": FORMAT,
            "command": write.command,
            "request": write.request,
            "started": write.started,
            "backup": self.backup,
            "before": self.before,
            "chats": write.chats,
            "tags": write.tags,
            "named": write.named,
            "approved": sorted(write.approved),
            "made": sorted(write.made),
            "was_at": write.was_at,
            "last": write.last.document(),
            "target": {"tags": write.target.tags, "chats": write.target.chats},
        }
        checkpoint("save unfinished.json")
        content = json.dumps(data).encode("ascii")  # not UTF-8: a file's name may hold half an emoji
        use_file(lambda: write_file(self.path, content, work_dir(self.library_dir)), self.path)

    def load(self) -> Write | None:
        """The cut-off write; None if the last write was finished."""
        if not self.path.exists():
            return None
        try:
            data = read_json(self.path)
            target = Catalog(data["target"]["chats"], data["target"]["tags"])
            if data["format"] != FORMAT or target.problems():
                raise ValueError("unexpected content")
            last = Synced.from_document(data["last"])
            write = Write(
                data["command"], last, target, data["chats"], data["tags"], data["named"], set(data["approved"]),
                data["started"], data["request"], set(data["made"]), dict(data["was_at"]),
            )  # fmt: skip
            self.before = {name: data["before"][name] for name in (CHATS_FILE, TAGS_FILE)}
            self.backup = data["backup"]
        except (CheckStop, KeyError, TypeError, ValueError, AttributeError) as e:
            raise CheckStop(f"The record of a write that was cut off can't be read: {e}.\n{self.way_out()}") from None
        return write

    def way_out(self) -> str:
        return (
            f"To go on without finishing that write, delete this file and nothing else: {self.path}\n"
            f"Then run `sync`: it compares {CHATS_FILE} and {TAGS_FILE} with TagStudio and asks about every difference."
            " Or go back to how it was before that write: `restore` lists the backups."
        )

    def was_edited(self, name: str, document: dict) -> bool:
        """Whether someone else changed chat.json or tags.json since chatlib read it for this write.
        `document`: what chatlib is going to write; its own keys don't count."""

        def without_own_keys(data: object) -> object:
            if not isinstance(data, dict):
                return data
            return {
                key: [{k: v for k, v in e.items() if k not in ("ts_id", "file")} if isinstance(e, dict) else e for e in value]
                if isinstance(value, list)
                else value
                for key, value in data.items()
            }

        path = self.library_dir / name
        if not path.exists() or file_hash(path) == self.before.get(name):
            return False
        try:
            there = read_json(path)
        except CheckStop:
            return True
        return without_own_keys(there) != without_own_keys(document)

    def remove(self) -> None:
        checkpoint("remove unfinished.json")
        use_file(lambda: self.path.unlink(missing_ok=True), self.path)


MAX_ROUNDS = 4  # looks at the library for one write: normally two, one to plan and one to make sure
MAX_DISTURBED = 5  # how often to look again because something was saved in TagStudio at that moment


STRAYS_FILE = "files-of-no-chat.txt"


def note_strays(plan: Plan, library_dir: Path, *, dry_run: bool) -> None:
    """A note about files in chats/ that belong to no chat; if there are many, all names go into a file."""
    path, many = library_dir / CHATLIB_DIR / STRAYS_FILE, len(plan.strays) > 5
    if plan.strays:
        rest = "" if not many else ", ..." if dry_run else f", ... (all of them: {path})"
        text = f"{len(plan.strays)} .url file{'s' if len(plan.strays) > 1 else ''} in {CHATS_DIR}/ in no chat of {CHATS_FILE}: "
        text += f"{', '.join(plan.strays[:5])}{rest}. If you want them in the list, `add` their links; if not, you can delete them"
        plan.notes.append(text)
    if many and not dry_run:
        write_file(path, ("\n".join(plan.strays) + "\n").encode("utf-8", errors="replace"), work_dir(library_dir))
    elif not dry_run:
        path.unlink(missing_ok=True)


def set_files(catalog: Catalog, files: dict[str, str]) -> None:
    """Put the paths of chats' files (chat id -> path) into `file`, but only what chatlib accepts itself when
    it reads chat.json again: the user can name a file as they like, and two chats can't have the same."""
    owners = {file_key(path): chat_id for chat_id, path in files.items()}
    for chat in catalog.chats:
        path = files.get(chat["id"])
        if path is not None and _is_chat_file(path):
            chat["file"] = path
        elif chat["file"] and owners.get(file_key(chat["file"]), chat["id"]) != chat["id"]:
            chat["file"] = None  # mixed up by hand; its own path is in the record of the last write


def set_number(catalog: Catalog, tag: dict, number: int) -> None:
    """Give a tag its number (ts_id). In a rebuilt library, another tag may have had it before."""
    for other in catalog.tags:
        if other["ts_id"] == number:
            other["ts_id"] = None
    tag["ts_id"] = number


def execute(
    code: TagStudioCode,
    library_dir: Path,
    write: Write,
    report: Report,
    unfinished: Unfinished,
    *,
    overwrite: str | None = None,
    dry_run: bool = False,
    resumed: bool = False,
) -> bool:
    """Do one write: compare, ask if needed, back up, change, look again until nothing is left to do.

    Looking again with a freshly opened library is also the proof that the write worked: several of
    TagStudio's functions don't say when they fail. False: something has to be asked or solved first,
    and nothing was changed; the report says what. resumed: a write that was cut off and is finished
    now; like any write that has started, it asks nothing any more (see Planner).
    """
    write.started = write.started or f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}"
    newest = newest_backup(library_dir)
    secured = False
    rounds = disturbed = 0

    def secure(lib: OpenLibrary, new_files: int = 0) -> bool:
        """Before the first change: disk space, a backup, and the record of this write. False: something
        was saved in TagStudio since chatlib looked, so nothing was done yet: look again."""
        nonlocal secured
        if secured:
            return True
        if disturbed >= MAX_DISTURBED:
            text = "Another program, e.g. TagStudio, keeps saving something in this library: try again when it's done."
            raise LockedError(text if resumed else f"{text} Nothing was changed.")
        check_disk_space(library_dir, new_files)
        checkpoint("make a backup")
        backup = make_backup(library_dir, "finish" if resumed else write.command)
        if lib.changed_outside():
            with contextlib.suppress(OSError):  # an extra backup does no harm
                backup.unlink()
            return False
        if not resumed:
            unfinished.backup = backup.name
            unfinished.save(write)
        secured = True
        return True

    def tags_made() -> None:
        """TagStudio's numbers of new tags belong in the record: later their names may have changed."""
        for tag in plan.new_tags:
            set_number(write.target, tag.target, tag.id)
            write.made.add(tag.id)
        unfinished.save(write)

    while rounds < MAX_ROUNDS:
        with OpenLibrary(code, library_dir) as lib:
            actual = Actual(lib, read_all=write.everything or len(write.chats) > 20)
            planner = Planner(write, actual, started=resumed or secured)
            plan = planner.run()
            if write.everything:
                note_strays(plan, library_dir, dry_run=dry_run)
            if plan.problems or plan.conflicts:
                right_code = conflict_code(plan.conflicts.values(), newest)
                loses_chats = write.everything and any(c.deletes_chat for c in plan.conflicts.values())
                if plan.problems or not (overwrite == right_code or overwrite == ALL and not loses_chats):
                    report_plan(report, plan, None)
                    if plan.problems:
                        report.stop(problem_list("chatlib can't solve this by itself", plan.problems))
                        report.result = f"{CheckReport.verdict(report)}. Nothing was changed."
                    else:
                        report_conflicts(report, plan, write, overwrite, right_code, library_dir)
                    return False
            if not planner.started:  # an earlier look may have found other differences: only these count
                write.approved = set(plan.conflicts)
            set_files(write.target, plan.files)
            if dry_run:
                report_plan(report, plan, "WOULD")
                report.changed = plan.changes_something()
                return True
            if plan.changes_something():
                before, write.was_at = write.was_at, {**write.was_at, **plan.was_at}
                saved = secured or resumed
                if not secure(lib, len(plan.write_files)):
                    disturbed += 1
                    continue
                if saved and write.was_at != before:  # otherwise secure() has just saved it
                    unfinished.save(write)
                if plan.conflicts and overwrite == ALL:  # they weren't shown before
                    shown = [c.both_sides() for c in plan.conflicts.values()][:LINES_SHOWN]
                    rest = [f"... and {len(plan.conflicts) - LINES_SHOWN} more"] if len(plan.conflicts) > LINES_SHOWN else []
                    report.add("NOTE", "\n".join([f"overwriting {count(len(plan.conflicts), 'change')} made outside chatlib:", *shown, *rest]))
                elif plan.conflicts:
                    differences = count(len(plan.conflicts), "difference")
                    report.add("NOTE", f"overwriting {differences} made outside chatlib, as confirmed with the code {overwrite}")
                report_plan(report, plan, "DONE")
                report.changed = True
                if plan.needs_reopening():
                    report.in_window = REOPEN
                report.in_window = report.in_window or SELECT
                if apply_plan(plan, lib, actual, tags_made, careful=disturbed < MAX_DISTURBED):
                    rounds += 1
                else:
                    disturbed += 1
            elif finish_files(library_dir, write, planner, unfinished, report, lambda: secure(lib)):
                report_plan(report, plan, "DONE")
                with contextlib.suppress(OSError):  # the list of an earlier question
                    (library_dir / CHATLIB_DIR / DIFFERENCES_FILE).unlink(missing_ok=True)
                return True
            else:
                disturbed += 1
    raise TagStudioError(
        "TagStudio still doesn't show everything chatlib wrote"
        + (f" (its last message: {TAGSTUDIO_LOG[-1][:200]})" if TAGSTUDIO_LOG else "")
    )


def finish_files(
    library_dir: Path,
    write: Write,
    planner: Planner,
    unfinished: Unfinished,
    report: Report,
    secure: Callable[[], bool],
) -> bool:
    """TagStudio shows what it should: now write tags.json, chat.json and last-sync.json, each only
    if it changes, and forget unfinished.json. A file that was edited meanwhile stays as it was
    edited. False: look at the library again first (see execute)."""
    numbers = {tag.id for tag in planner.known if tag.id is not None}
    for tag in planner.known:
        if tag.target is not None and tag.id is not None:
            tag.target["ts_id"] = tag.id
        elif tag.target is not None and tag.target["ts_id"] in numbers:
            tag.target["ts_id"] = None  # in a rebuilt library, another tag has this number now
    last = next_last_sync(write, planner)
    documents = write.target.documents()
    contents = {name: catalog_text(document).encode("utf-8") for name, document in documents.items()}
    contents[f"{CHATLIB_DIR}/{LAST_SYNC_FILE}"] = (json.dumps(last.document(), ensure_ascii=False) + "\n").encode("utf-8")

    kept: list[str] = []

    def differs(name: str) -> bool:
        path = library_dir / name
        return not path.exists() or path.read_bytes() != contents[name]

    def replace(name: str) -> None:
        # Asked again at every try: an editor may hold the file because it's saving a new version
        if name in documents and unfinished.was_edited(name, documents[name]):
            kept.append(name)
        else:
            write_file(library_dir / name, contents[name], work_dir(library_dir), tries=1)
            report.changed = report.changed or name in documents

    to_write = [name for name in contents if differs(name)]
    if any(name not in documents or not unfinished.was_edited(name, documents[name]) for name in to_write):
        if not secure():
            return False
        # From here on TagStudio's part is done: if this is cut off, later edits there are yours, not half a write
        write.last, write.approved = last, set()
        unfinished.save(write)
    for name in to_write:
        checkpoint(f"write {name}")
        use_file(lambda name=name: replace(name), library_dir / name)
    if unfinished.path.exists():
        unfinished.remove()
    report.kept += kept
    for name in kept:
        text = f"{name} was edited while chatlib was working, or after the write was cut off, so it stays as you saved it."
        if write.command == "sync":
            text += " Run `sync` (again) to bring your edit into TagStudio"
        else:
            text += f" What `{write.request or write.command}` changed isn't in it: if you still want that, run it again"
        report.add("NOTE", text)
    return True


def next_last_sync(write: Write, planner: Planner) -> Synced:
    """What chatlib has now written into TagStudio. What was left different keeps its old record: edits
    that are still waiting for a `sync` stay different, and `sync` goes on asking about the others."""
    plan, everything = planner.plan, write.everything
    numbers = {k.old_id: k.id for k in planner.known if k.old_id is not None and k.id is not None}
    in_use = {k.id for k in planner.known if k.id is not None}

    def now(number: int | None) -> int | None:
        """A tag's number may be another one than at the last write. If another tag has it now, the record
        goes on with a number no tag can have: so the next `sync` still asks about the tag that is gone."""
        return numbers.get(number, -number if number in in_use else number)

    def known_numbers(old: Iterable[int]) -> list[int]:
        return list(map(now, old))

    tags: dict[int, dict] = {}
    for tag in planner.known:
        if planner.is_written(tag) or tag.target is not None and tag.last is None and tag.old_id in write.made:
            tags[tag.id or tag.old_id] = synced_tag(write.target, tag.target)
        elif tag.last is not None and not (everything and tag.target is None):
            parents, told_apart = known_numbers(tag.last["parents"]), now(tag.last["disambiguation"])
            tags[now(tag.old_id)] = {**tag.last, "parents": parents, "disambiguation": told_apart}

    def old_record(chat_id: str) -> dict:
        chat = write.last.chats[chat_id]
        return {**chat, "tags": known_numbers(chat["tags"])}

    chats: dict[str, dict] = {}
    if not everything:
        chats = {chat_id: old_record(chat_id) for chat_id in write.last.chats if chat_id not in write.chats}
    for chat_id in [*(write.target.chat_by_id if everything else write.chats), *plan.unwritten]:
        if chat_id in plan.unwritten:
            if chat_id in write.last.chats:
                chats[chat_id] = old_record(chat_id)
        elif chat_id in write.target.chat_by_id:
            chat, left = synced_chat(write.target, write.target.chat_by_id[chat_id]), plan.left.get(chat_id, {})
            chats[chat_id] = {**chat, "file": left.get("file", chat["file"]), "fields": {**chat["fields"], **left.get("fields", {})}}
    in_order = dict.fromkeys([*write.target.chat_by_id, *chats])  # as in chat.json: a later `sync` finds the file as it should be
    return Synced(tags, {chat_id: chats[chat_id] for chat_id in in_order if chat_id in chats})


# --------------------------------------------------------------------------- what the user sees of a write (M4)


def count(n: int, thing: str) -> str:
    return f"{n} {thing}" if n == 1 else f"{n} {thing}s"


LINES_SHOWN = 30


def report_plan(report: Report, plan: Plan, status: str | None) -> None:
    """The notes, and what was (or would be) done: line by line, or as numbers when it's a lot. Called
    after every look at the library, so only what's new is added. status None: only the notes."""

    def add(status: str, text: str) -> None:
        if (status, text) not in report.lines:
            report.add(status, text)

    for note in plan.notes[:LINES_SHOWN]:
        add("NOTE", note)
    if len(plan.notes) > LINES_SHOWN:
        add("NOTE", f"... and {len(plan.notes) - LINES_SHOWN} more notes")
    if status is None:
        return
    kinds: dict[str, list[str]] = {}
    for kind, text in plan.lines:
        kinds.setdefault(kind, []).append(text)
    for kind, texts in kinds.items():
        if len(plan.lines) <= LINES_SHOWN or len(texts) <= 3:
            for text in texts:
                add(status, f"{kind}: {text}")
        else:
            add(status, f"{kind}: {len(texts)}, e.g. {texts[0]}")


DIFFERENCES_FILE = "differences.txt"


def report_conflicts(
    report: Report, plan: Plan, write: Write, overwrite: str | None, right_code: str, library_dir: Path
) -> None:
    """W1: show both sides of every difference, how to keep TagStudio's, and how to overwrite it."""
    conflicts = sorted(plan.conflicts.values(), key=lambda c: not c.deletes_chat)  # what would be deleted comes first
    if overwrite == ALL:
        report.add("NOTE", f"--overwrite {ALL} never deletes chats that are missing in {CHATS_FILE}, so nothing was overwritten: that needs the code")
    elif overwrite is not None:
        text = f"--overwrite {overwrite} was for other differences than there are now, so nothing was overwritten"
        report.add("NOTE", f"{text} (a code counts only for what was shown with it, and only until the next write)")
    texts = []
    for c in conflicts:
        keep = report.tool(c.keep.removeprefix("run: ")) if c.keep.startswith("run: ") else c.keep
        texts.append(f"{c.both_sides()}\nto keep the {'chat' if c.deletes_chat else 'first'}: {keep}")
    for text in texts[:LINES_SHOWN]:
        report.add("ASK", text)
    if len(texts) > LINES_SHOWN:
        # nobody should agree to something that wasn't shown
        path = library_dir / CHATLIB_DIR / DIFFERENCES_FILE
        write_file(path, ("\n\n".join(texts) + "\n").encode("utf-8", errors="replace"), work_dir(library_dir))
        report.add("ASK", f"... and {len(texts) - LINES_SHOWN} more. All {len(texts)} are in {path}")
    deleted = sum(c.deletes_chat for c in conflicts)
    advice = " (recommended if you don't know them)"
    if deleted:
        advice = f". THIS DELETES {count(deleted, 'chat').upper()} FROM TAGSTUDIO AND {CHATS_DIR}/"
    elif any(c.unsure for c in conflicts):
        advice = ""
    lost = (
        f"\n  If {CHATS_FILE} was emptied or damaged by mistake: rename it, then run {report.tool('init')}\n"
        "  That makes it again as it was after the last write"
        if deleted > 1
        else ""
    )
    report.exit_code = EXIT_CONFLICT
    would = f"overwrite {count(len(conflicts), 'change')} made outside chatlib"
    them, overwrite_them = "them", f"overwrite them with {TAGS_FILE} and {CHATS_FILE}"
    how = "do what the ASK lines say, then run the command again" if write.command != "remove" else "do nothing"
    if deleted == len(conflicts):  # "keep them" would sound like keeping the deletion
        them = "the chat" if deleted == 1 else "the chats"
        overwrite_them = f"delete {them}"
        are, have = ("is", "has") if deleted == 1 else ("are", "have")
        gone = f"no longer in {CHATS_FILE}" if write.everything else f"no longer wanted, but {have} things added in TagStudio"
        would = f"delete {count(deleted, 'chat')} that {are} {gone}"
    report.result = (
        f"STOPPED (exit {EXIT_CONFLICT}): `{write.command}` would {would}, so"
        f" {'nothing else' if report.changed else 'nothing'} was changed.\n"
        f"  A. keep {them}: {how}\n"
        f"  B. {overwrite_them}{advice}:\n"
        f"     {report.again(f'--overwrite {right_code}')}\n"
        f"  C. leave everything as it is: do nothing{lost}"
    )


SELECT = "TagStudio seems to have this library open: select the chat again there to see the change"
REOPEN = (
    "TagStudio seems to have this library open: reopen it there (File > Open Recent) to see the changes. A sync"
    " (Ctrl+R) isn't enough, and a tag window that is open there now should be closed without saving"
)


# --------------------------------------------------------------------------- running a command that writes (M4)


@dataclass
class Scope:
    """What a command is about."""

    chats: list[str] | None = field(default_factory=list)  # ids; None: everything
    tags: list[str] = field(default_factory=list)  # tags whose own properties it sets
    # What the user named: ["tag", chat, tag], ["field", chat, field] or ["title", chat]
    named: list[list[str]] = field(default_factory=list)


Edit = Callable[[Catalog, Report], Scope]


def run_write(
    command: str,
    edit: Edit,
    base_dir: Path = SCRIPT_DIR,
    *,
    dev: bool = False,
    library: str | os.PathLike | None = None,
    overwrite: str | None = None,
    dry_run: bool = False,
    again: Callable[[str], str] | None = None,
    request: str = "",
) -> Report:
    """The frame of every command that writes (S4).

    `edit` gets a copy of the library's files and changes it as the command wants; it returns what
    the command is about. `again` gives the command to print for a re-run with one more option;
    `request` is the command line itself.
    """
    report = Report(again=again or (lambda option: f"{command} {option}"))
    files = load_files(base_dir)
    library_dir = resolve_library(files, dev=dev, library=library, for_write=True)
    report.tool = lambda words: files.command(words + rerun_flags(dev, library_dir, library is not None))
    if not check_first(report, base_dir, dev=dev, library=library, leave_out=("catalog",)):
        return report
    active = find_release(files.compat, files.settings["active"])
    refuse_files_as_folders(library_dir)

    def tagstudio() -> TagStudioCode:
        code = load_tagstudio(source_dir_of(files, active), active["app_version"], active["db_version"])
        if code.qt != "real" and ("NOTE", STAND_IN) not in report.lines:
            report.add("NOTE", STAND_IN)
        return code

    unfinished = Unfinished(library_dir)
    with library_lock(library_dir, command):
        try:
            cut_off = unfinished.load()
            if cut_off is not None:
                what = f"The last write (`{cut_off.command}`, {cut_off.started}) was cut off"
                if dry_run:
                    report.add("NOTE", f"{what}. The next command that writes finishes it first; --dry-run doesn't")
                    report.result = "nothing was changed (--dry-run)"
                    return report
                report.add("NOTE", f"{what}: finishing it first")
                report.in_window = REOPEN  # what it did before it was cut off isn't known
                execute(tagstudio(), library_dir, cut_off, report, unfinished, resumed=True)
                if request and request == cut_off.request and not report.kept:
                    report.result = "done: this command was cut off before, and is finished now"
                    if tagstudio_seems_open(library_dir):
                        report.add("NOTE", report.in_window)
                    return report
            unfinished.look_at_files()
            disk = load_catalog(library_dir)
            last, note = load_last_sync(library_dir)
            if note:
                report.add("NOTE", note)
            if last is None:
                last = synced_from(disk)
            last = follow_ids(last, disk, report)
            target = disk.copy()
            forgotten = {chat_id: chat for chat_id, chat in last.chats.items() if chat_id not in target.chat_by_id}
            target.forgotten = Synced(last.tags, forgotten).catalog(target.tags).chat_by_id if forgotten else {}
            scope = edit(target, report)
            target.reindex()
            problems = target.problems()
            if problems:
                raise UsageError(problem_list("That isn't possible, so nothing was changed", problems))
            write = Write(command, follow_ids(last, target, report), target, scope.chats, scope.tags, scope.named, request=request)
            done = execute(tagstudio(), library_dir, write, report, unfinished, overwrite=overwrite, dry_run=dry_run)
        except (ChatlibError, OSError) as e:
            if unfinished.path.exists() and not isinstance(e, CheckStop):
                hint = "\nThis write isn't finished: the next command that writes finishes it first."
                if isinstance(e, TagStudioError):
                    hint += f" If that fails again and again: {unfinished.way_out()}"
                if isinstance(e, ChatlibError):
                    e.args = (f"{e}{hint}",)
                    raise
                raise ChatlibError(f"A file or folder can't be used: {e}{hint}") from e
            raise
    if done and dry_run:
        report.result = "nothing was changed (--dry-run)" if report.changed else "nothing to do"
    elif done:
        report.result = "done" if report.changed else "nothing to do"
        if report.in_window and tagstudio_seems_open(library_dir):
            report.add("NOTE", report.in_window)
    return report


STAND_IN = "Qt can't be loaded here, so chatlib uses its small stand-in for it (tested, no difference for your library)"


def refuse_files_as_folders(library_dir: Path) -> None:
    for name in (CHATS_DIR, CHATLIB_DIR):
        if (library_dir / name).is_file():
            raise CheckStop(f"{library_dir / name} is a file, not a folder: move or rename it. Nothing was changed.")


def run_sync(base_dir: Path = SCRIPT_DIR, **options: object) -> Report:
    """`chatlib.py sync`: make TagStudio and the .url files match chat.json and tags.json."""
    report = run_write("sync", lambda catalog, report: Scope(chats=None), base_dir, **options)
    if report.result == "nothing to do":
        report.result = f"nothing to do: TagStudio and {CHATS_DIR}/ match {CHATS_FILE} and {TAGS_FILE}"
    return report


# --------------------------------------------------------------------------- naming chats and tags on the command line (M5)

PLATFORMS = {  # by web address, without "www."
    "claude.ai": "Claude",
    "perplexity.ai": "Perplexity",
    "character.ai": "Character.AI",
    "chatgpt.com": "ChatGPT",
    "chat.openai.com": "ChatGPT",
    "gemini.google.com": "Gemini",
}
_LONG_ID = r"[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}"  # a UUID, as in https://claude.ai/chat/<id>


def platform_of(link: str) -> str | None:
    """The platform a link belongs to; None if chatlib doesn't know its web address."""
    return PLATFORMS.get((urlsplit(link).hostname or "").removeprefix("www."))


def id_in_link(link: str) -> str | None:
    """The part of a link that's different for every chat; None if no part surely is."""
    after_chat = re.search(rf"/chat/({_LONG_ID})", link)
    ids = [after_chat[1]] if after_chat else list(dict.fromkeys(re.findall(_LONG_ID, link)))
    if ids:
        return ids[0] if len(ids) == 1 else None
    end = urlsplit(link).path.rstrip("/").rsplit("/", 1)[-1]
    if platform_of(link) != "Character.AI":
        end = end.rsplit("-", 1)[-1]  # e.g. perplexity.ai/search/<the question's words>-<id>
    if not re.fullmatch(r"[A-Za-z0-9._-]{16,200}", end):
        return None
    # letters and digits, or small and capital letters, in one piece: no word looks like that
    mixed = re.search(r"[0-9]", end) and re.search(r"[A-Za-z]", end) or re.search(r"[a-z]", end) and re.search(r"[A-Z]", end)
    return end if mixed else None


def chat_from_link(link: str, chat_id: str | None = None, platform: str | None = None) -> tuple[str, str]:
    """(id, platform) of a chat from its link. Only what's certain: anything else must be given."""
    if not _is_url(link):
        raise UsageError(f"{link!r} isn't {WEB_LINK[1]}")
    platform = platform or platform_of(link)
    if not platform:
        raise UsageError(f"chatlib doesn't know the platform of {urlsplit(link).hostname}: add --platform <name>")
    chat_id = chat_id or id_in_link(link)
    if not chat_id:
        raise UsageError(
            f"The chat's id can't be read from {link}: add --id <id> (the part of the link that is different for"
            " every chat; at least its first 8 characters go into the file name)"
        )
    return chat_id, platform


def find_chat(catalog: Catalog, text: str) -> dict:
    """The one chat a text on the command line means: its id or how it starts, link, file name or title."""
    text = text.strip()
    name = file_key(text.replace("\\", "/").rsplit("/", 1)[-1])
    ids_in_link = {i.lower() for i in re.findall(_LONG_ID, text)} if _is_url(text) else set()
    tests: list[Callable[[dict], bool]] = [
        lambda c: c["id"] == text,
        lambda c: c["url"] == text,
        lambda c: c["id"].lower() in ids_in_link and id_in_link(c["url"]) in (None, c["id"]),  # its link may be another one now
        lambda c: bool(c["file"]) and file_key(c["file"].rsplit("/", 1)[-1]) == name,
        lambda c: len(text) >= 4 and c["id"].lower().startswith(text.lower()),
        lambda c: tag_key(c["title"]) == tag_key(text),
    ]
    for test in tests:
        found = [c for c in catalog.chats if test(c)]
        if len(found) == 1:
            return found[0]
        if found:
            which = "\n".join(f"- {c['id']}  {c['title']}" for c in found[:10])
            raise UsageError(f"{len(found)} chats fit {text!r}: use more of the id, or the link.\n{which}")
    titles = difflib.get_close_matches(text, [c["title"] for c in catalog.chats], n=3, cutoff=0.5)
    hint = "".join(f"\n- {c['id']}  {c['title']}" for c in catalog.chats if c["title"] in titles)
    raise UsageError(f"No chat in {CHATS_FILE} fits {text!r}." + (f" Did you mean:{hint}" if hint else ""))


class TagNames:
    """Finds tags by any of their names, as TagStudio's search compares them."""

    def __init__(self, catalog: Catalog) -> None:
        self.forms = {tag_key(form): form for form in catalog.tag_by_form}
        self.others: dict[str, dict[str, None]] = {}
        for form, tag in catalog.tag_by_form.items():
            for name in (tag["name"], tag["shorthand"], *tag["aliases"]):
                if name:
                    self.others.setdefault(tag_key(name), {})[form] = None

    def find(self, text: str) -> str:
        """The tag's name as it's shown (F3); a UsageError if none, or more than one, fits."""
        key = tag_key(text)
        if key in self.forms:
            return self.forms[key]
        fitting = list(self.others.get(key, ()))
        if len(fitting) == 1:
            return fitting[0]
        if fitting:
            raise UsageError(f"{len(fitting)} tags fit {text!r}: {', '.join(map(repr, fitting))}. Use one of these names")
        raise UsageError(f"There is no tag {text!r} in {TAGS_FILE}{suggest(text, self.forms.values())}. `newtag` makes one")

    def find_all(self, texts: Iterable[str]) -> list[str]:
        """The same for several, each once; one error names every text that doesn't fit."""
        found, problems = {}, []
        for text in texts:
            try:
                found[self.find(text)] = None
            except UsageError as e:
                problems.append(str(e))
        if problems:
            raise UsageError("\n".join(problems))
        return list(found)


def field_pairs(texts: Iterable[str]) -> dict[str, str]:
    """NAME=TEXT arguments as fields."""
    fields = {}
    for text in texts:
        name, equals, value = text.partition("=")
        if not equals or not name.strip() or not value.strip():
            raise UsageError(f"{text!r} must be NAME=TEXT, e.g. \"Language=C#\"")
        fields[name.strip()] = re.sub(r"\r\n?", "\n", value).strip()
    return fields


class FieldNames:
    """Field names as they're written already, on the same chat or on others: "language" becomes "Language"."""

    def __init__(self, catalog: Catalog) -> None:
        self.spellings: dict[str, Counter[str]] = {}
        for chat in catalog.chats:
            for used in chat["fields"]:
                self.spellings.setdefault(tag_key(used), Counter())[used] += 1

    def find(self, name: str, chat: dict | None = None) -> str:
        for used in chat["fields"] if chat else ():
            if tag_key(used) == tag_key(name):
                return used
        known = self.spellings.get(tag_key(name))
        return known.most_common(1)[0][0] if known else name


# --------------------------------------------------------------------------- the commands (M5)
#
# Each edit_... gives the change a command makes to chat.json and tags.json; run_write does the rest.


def new_chat(names: FieldNames, chat_id: str, platform: str, title: str, link: str, tags: list[str], fields: dict) -> dict:
    fields = {names.find(name): text for name, text in fields.items()}
    entry = {"id": chat_id, "platform": platform.strip(), "title": title.strip(), "url": link, "tags": tags, "fields": fields}
    return with_defaults(entry, CHAT_RULES, CHAT_DEFAULTS)


def refuse_foreign_id(old: dict | None, chat_id: str, url: str) -> None:
    """A chat in the list has this id, but another chat's link: its link was corrected by hand, and its id wasn't."""
    if old is not None and old["id"] == chat_id and old["url"] != url and id_in_link(old["url"]) not in (None, chat_id):
        raise UsageError(
            f"{old['title']} has this id, but another link: if its link is right, change its \"id\" in {CHATS_FILE} to"
            f" {id_in_link(old['url'])}, run `sync`, and then try again. Nothing was changed."
        )


def take_over(catalog: Catalog, entry: dict) -> bool:
    """A chat that was deleted from chat.json by hand and is added again: give the new entry its old tags
    and fields, too, from chatlib's record of the last write. True: there was something to give."""
    old = catalog.forgotten.get(entry["id"]) or next((c for c in catalog.forgotten.values() if c["url"] == entry["url"]), None)
    if old is None:
        return False
    before = list(entry["tags"]), dict(entry["fields"])
    entry["tags"] = list(dict.fromkeys([*old["tags"], *entry["tags"]]))
    entry["fields"] = {**old["fields"], **entry["fields"]}
    return before != (entry["tags"], entry["fields"])


def edit_add(
    link: str,
    title: str,
    *,
    chat_id: str | None = None,
    platform: str | None = None,
    tags: Iterable[str] = (),
    fields: Iterable[str] = (),
) -> Edit:
    """`add`: a new chat."""

    def edit(catalog: Catalog, report: Report) -> Scope:
        url = link.strip()
        found_id, found_platform = chat_from_link(url, chat_id, platform)
        names = TagNames(catalog).find_all(tags)
        entry = new_chat(FieldNames(catalog), found_id, found_platform, title, url, names, field_pairs(fields))
        old = catalog.chat_by_id.get(found_id) or next((c for c in catalog.chats if c["url"] == url), None)
        refuse_foreign_id(old, found_id, url)
        if old is None:
            if take_over(catalog, entry):
                text = f"was deleted from {CHATS_FILE} since the last write, so it gets its tags and fields back"
                report.add("NOTE", f"{entry['title']} {text}")
            catalog.chats.append(entry)
            return Scope([found_id])
        if {**entry, "tags": set(names), "file": None} != {**old, "tags": set(old["tags"]), "file": None}:
            more = ""
            if old["url"] == url and old["platform"] == "Character.AI":
                more = " On Character.AI a link stands for the character: one entry covers all your chats with it."
            raise UsageError(
                f"This chat is in {CHATS_FILE} already: {old['title']} ({old['id']}). To change it use `rename`, `tag`,"
                f" `untag` or `field`.{more} Nothing was changed."
            )
        return Scope([old["id"]])

    return edit


def edit_tag(chat: str, tags: Iterable[str]) -> Edit:
    """`tag`: put tags on a chat."""

    def edit(catalog: Catalog, report: Report) -> Scope:
        entry, names = find_chat(catalog, chat), TagNames(catalog).find_all(tags)
        entry["tags"] += [name for name in names if name not in entry["tags"]]
        return Scope([entry["id"]], named=[["tag", entry["id"], name] for name in names])

    return edit


def edit_untag(chat: str, tags: Iterable[str]) -> Edit:
    """`untag`: take tags off a chat."""

    def edit(catalog: Catalog, report: Report) -> Scope:
        entry, names = find_chat(catalog, chat), TagNames(catalog).find_all(tags)
        missing = [name for name in names if name not in entry["tags"]]
        if missing:
            report.add("NOTE", f"in {CHATS_FILE}, {entry['title']} doesn't have the tag {', '.join(map(repr, missing))}")
        entry["tags"] = [name for name in entry["tags"] if name not in names]
        return Scope([entry["id"]], named=[["tag", entry["id"], name] for name in names])

    return edit


def edit_rename(chat: str, title: str) -> Edit:
    """`rename`: give a chat another title; its file and its entry in TagStudio follow."""

    def edit(catalog: Catalog, report: Report) -> Scope:
        entry = find_chat(catalog, chat)
        entry["title"] = title.strip()
        return Scope([entry["id"]], named=[["title", entry["id"]]])

    return edit


def edit_field(chat: str, fields: Iterable[str] = (), remove: Iterable[str] = ()) -> Edit:
    """`field`: set or remove a chat's fields."""

    def edit(catalog: Catalog, report: Report) -> Scope:
        entry, names = find_chat(catalog, chat), FieldNames(catalog)
        new = field_pairs(fields)
        if not new and not list(remove):
            raise UsageError('Nothing to set or remove: give fields as "NAME=TEXT", or --remove NAME')
        named = []
        for name, text in new.items():
            used = names.find(name, entry)
            entry["fields"][used] = text
            named.append(["field", entry["id"], used])
        for name in remove:
            used = names.find(name.strip(), entry)
            if used in entry["fields"]:
                del entry["fields"][used]
            else:
                report.add("NOTE", f"{entry['title']} has no field {name!r} in {CHATS_FILE}")
        return Scope([entry["id"]], named=named)

    return edit


def edit_remove(chat: str) -> Edit:
    """`remove`: take a chat out of the list and delete its file and its entry in TagStudio (C3). The
    chat itself, on its own website, isn't touched."""

    def edit(catalog: Catalog, report: Report) -> Scope:
        entry = find_chat(catalog, chat)
        catalog.chats.remove(entry)
        return Scope([entry["id"]])

    return edit


def edit_newtag(
    name: str,
    *,
    shorthand: str | None = None,
    aliases: Iterable[str] = (),
    parents: Iterable[str] = (),
    disambiguation: str | None = None,
    category: bool = False,
) -> Edit:
    """`newtag`: a new tag, in tags.json and in TagStudio (C1)."""

    def edit(catalog: Catalog, report: Report) -> Scope:
        tag_name, names = name.strip(), TagNames(catalog)
        shown = re.fullmatch(r"(.+) \((.+)\)", tag_name)
        if shown and tag_key(shown[2]) in {*names.forms, *names.others} and tag_key(tag_name) not in names.forms:
            above = quote_word(names.find(shown[2]))
            raise UsageError(
                f"{tag_name!r} is how TagStudio would show a tag {shown[1]!r} under {names.find(shown[2])!r}. To make that one:"
                f" newtag {quote_word(shown[1])} --disambiguation {above}"
            )
        above = names.find_all([*parents, *([disambiguation] if disambiguation else [])])
        told_apart = names.find(disambiguation) if disambiguation else None
        namesakes = [form for form, t in catalog.tag_by_form.items() if tag_key(t["name"]) == tag_key(tag_name)]

        def make(told_apart: str | None) -> tuple[dict, str]:
            """The tag's entry in tags.json, and how it's shown."""
            entry = {
                "name": tag_name,
                "shorthand": (shorthand or "").strip() or None,
                "aliases": list(dict.fromkeys(a.strip() for a in aliases)),
                "parents": above,
                "disambiguation": told_apart,
                "category": category,
            }
            entry = with_defaults(entry, TAG_RULES, TAG_DEFAULTS)
            form = Catalog(tags=[*catalog.tags, entry]).forms[-1] or tag_name
            if told_apart is not None and tag_key(form) not in map(tag_key, entry["aliases"]):
                entry["aliases"].append(form)  # so that searching for the name as it's shown finds this tag only
            return entry, form

        def plain_sets(entry: dict) -> dict:
            return {k: set(v) if isinstance(v, list) else v for k, v in entry.items() if k != "ts_id"}

        # J1 asks for a disambiguation when the name is taken; with one parent, there's only one it can be
        only_parent = above[0] if namesakes and told_apart is None and len(above) == 1 else told_apart
        for choice in dict.fromkeys((told_apart, only_parent)):
            entry, form = make(choice)
            old = catalog.tag_by_form.get(names.forms.get(tag_key(form), ""))
            if old is not None and plain_sets(old) == plain_sets(entry):
                return Scope(tags=[names.forms[tag_key(form)]])  # the same command again, e.g. after a crash
        told_apart = only_parent
        if old is not None:
            raise UsageError(
                f"The tag {names.forms[tag_key(form)]!r} is in {TAGS_FILE} already. To change it, edit {TAGS_FILE} and"
                " run `sync`. Nothing was changed."
            )
        if namesakes and told_apart is None:
            raise UsageError(
                f"There is a tag {namesakes[0]!r} already: tags with the same name need a disambiguation, one of"
                " their parents. Add --disambiguation <parent>. Nothing was changed."
            )
        plain = [f for f in namesakes if catalog.tag_by_form[f]["disambiguation"] is None]
        if plain:
            raise UsageError(
                f"The tag {plain[0]!r} has no disambiguation yet, and with a second tag of that name it needs one: in"
                f" {TAGS_FILE}, give it one of its parents as \"disambiguation\", change its name in {CHATS_FILE} to match"
                " (e.g. \"Mods\" to \"Mods (VS)\"), run `sync`, and then try again. Nothing was changed."
            )
        for text in dict.fromkeys(filter(None, (tag_name if not namesakes else None, entry["shorthand"], *entry["aliases"]))):
            clash = [f for f in names.others.get(tag_key(text), ()) if f != form]
            if clash:
                report.add("NOTE", f"searching {text!r} in TagStudio will also find {', '.join(map(repr, clash))}")
        catalog.tags.append(entry)
        return Scope(tags=[form])

    return edit


# --------------------------------------------------------------------------- import (M5)

IMPORT_COLUMNS = {"url": "url", "link": "url", "title": "title", "name": "title", "id": "id", "platform": "platform",
                  "tags": "tags", "tag": "tags"}  # fmt: skip


def read_text_file(path: Path) -> str:
    """A text file as Excel, Notepad and others save it: UTF-8, UTF-16 with a mark, or Windows' own code."""
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def import_table(text: str) -> list[tuple[str, dict]]:
    """A table with a header line: url (or link), title, and if you like id, platform, tags (separated by
    ";"). Every other column becomes a field."""
    lines_before = 0
    if re.match(r"sep=.\r?\n", text):  # Excel's own first line
        text, lines_before = text.split("\n", 1)[1], 1
    header = text.split("\n", 1)[0]
    delimiter = max(",;\t", key=header.count)
    rows = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
    try:
        columns = [c.strip() for c in next(rows, [])]
        keys = [IMPORT_COLUMNS.get(c.lower()) for c in columns]
        missing = [key for key in ("url", "title") if key not in keys]
        if missing:
            raise UsageError(
                f"The table's first line must name the columns, among them url and title. Missing: {', '.join(missing)}."
                f" Found: {', '.join(columns) or 'nothing'}"
            )
        twice = [k for k in dict.fromkeys(filter(None, keys)) if keys.count(k) > 1]
        if twice:
            raise UsageError(f"The table has two columns for {', '.join(twice)}")
        entries = []
        for row in rows:
            where = f"line {rows.line_num + lines_before}"
            cells = [cell.strip() for cell in row]
            if not any(cells):
                continue
            if len(cells) > len(columns):
                raise UsageError(
                    f"{where} has more cells than the first line ({len(cells)} against {len(columns)}): a cell with a"
                    f" {delimiter!r} in it needs quotes around it"
                )
            entry: dict = {"fields": {}}
            for column, key, cell in zip(columns, keys, cells):
                if not cell:
                    continue
                if key == "tags":
                    entry["tags"] = [t.strip() for t in re.split(r"[;\n]", cell) if t.strip()]
                elif key:
                    entry[key] = cell
                elif not column:
                    raise UsageError(f"{where} has a cell in a column without a name: {shorten(cell, 40)!r}")
                else:
                    entry["fields"][column] = re.sub(r"\r\n?", "\n", cell)
            entries.append((where, entry))
    except csv.Error as e:
        raise UsageError(f"The table can't be read (line {rows.line_num + lines_before}): {e}") from None
    return entries


def import_json(text: str) -> list[tuple[str, dict]]:
    """A list like chat.json, or conversations.json from Claude's own data export."""
    try:
        data = json.loads(text, object_pairs_hook=_no_duplicate_keys)
    except DuplicateKeyError as e:
        raise UsageError(f"The file isn't valid JSON: key {str(e)!r} appears twice in one object") from None
    except json.JSONDecodeError as e:
        raise UsageError(f"The file isn't valid JSON (line {e.lineno}, column {e.colno}): {e.msg}") from None
    if isinstance(data, dict):
        data = data["chats"] if isinstance(data.get("chats"), list) else [data]
    if not isinstance(data, list) or not all(isinstance(e, dict) for e in data):
        raise UsageError("The file must hold a list of chats")
    entries = []
    for n, entry in enumerate(data, 1):
        if "uuid" in entry and "url" not in entry:  # Claude's export (not tested with a real one)
            chat_id = str(entry["uuid"])
            title = " ".join(str(entry.get("name") or "").split()) or f"[Untitled] {chat_id[:8]}"
            day = str(entry.get("created_at") or "")[:10]
            fields = {"Date": day} if _is_date(day) else {}
            entry = {"id": chat_id, "url": f"https://claude.ai/chat/{chat_id}", "title": title, "fields": fields}
        entries.append((f"chat {n}", {k: v for k, v in entry.items() if k != "file"}))
    return entries


def edit_import(path: Path) -> Edit:
    """`import`: many chats from a file, all or none. Chats that are in the list already stay as they are."""

    def edit(catalog: Catalog, report: Report) -> Scope:
        try:
            text = read_text_file(path)
        except OSError as e:
            raise UsageError(f"{path} can't be read: {e.strerror or e}") from None
        if path.suffix.lower() in (".xlsx", ".xlsm", ".xls", ".ods"):
            raise UsageError(f"{path.name} is a spreadsheet: save it as CSV (in Excel: File > Save As > CSV UTF-8), and import that file")
        if zipfile.is_zipfile(path):
            raise UsageError(f"{path.name} is a zip file: unzip it, and import the .json or .csv file in it")
        entries = import_json(text) if text.lstrip().startswith(("[", "{")) else import_table(text)
        tags, links = TagNames(catalog), {c["url"]: c["id"] for c in catalog.chats}
        problems, new, known, back, seen, field_names = [], [], 0, 0, {}, FieldNames(catalog)
        for where, raw in entries:
            try:
                unknown = [key for key in raw if key not in CHAT_RULES]
                if unknown:
                    raise UsageError(f"unknown key {', '.join(map(repr, unknown))}")
                if not isinstance(raw.get("url"), str) or not isinstance(raw.get("title"), str):
                    raise UsageError("a chat needs a url and a title")
                if not all(isinstance(raw.get(key) or "", str) for key in ("id", "platform")):
                    raise UsageError("id and platform must be texts")
                if not isinstance(raw.get("tags", []), list) or not isinstance(raw.get("fields", {}), dict):
                    raise UsageError("tags must be a list and fields an object")
                url = raw["url"].strip()
                try:
                    chat_id, platform = chat_from_link(url, raw.get("id"), raw.get("platform"))
                except UsageError as e:  # a file has columns, not options
                    text = str(e).replace("add --id <id>", 'fill in the column "id"')
                    raise UsageError(text.replace("add --platform <name>", 'fill in the column "platform"')) from None
                same_id, same_link = catalog.chat_by_id.get(chat_id), catalog.chat_by_id.get(links.get(url))
                refuse_foreign_id(same_id, chat_id, url)
                if same_id and same_link and same_id is not same_link:
                    raise UsageError(f"its id belongs to {same_id['title']}, but its link to {same_link['title']}")
                if same_id or same_link:
                    known += 1
                    continue
                if (first := seen.get(chat_id) or seen.get(url)) is not None:
                    raise UsageError(f"the same chat as {first}")
                seen[chat_id] = seen[url] = where
                names = tags.find_all(map(str, raw.get("tags", [])))
                entry = new_chat(field_names, chat_id, platform, raw["title"], url, names, raw.get("fields", {}))
                wrong = validate_chats({"format": FORMAT, "chats": [entry]}, catalog.tag_by_form)
                if wrong:
                    raise UsageError("\n".join(w.partition(": ")[2] for w in wrong))
                back += take_over(catalog, entry)
                new.append(entry)
            except UsageError as e:
                problems += [f"{where}: {line}" for line in str(e).splitlines()]
        if problems:
            raise UsageError(problem_list(f"Nothing was imported, because {path.name} has mistakes", problems))
        names = list(dict.fromkeys(name for _where, raw in entries for name in raw.get("fields", {})))
        if names and new:
            report.add("NOTE", f"columns that become fields: {', '.join(names[:12])}{', ...' if len(names) > 12 else ''}")
        if known:
            report.add("NOTE", f"{count(known, 'chat')} of {len(entries)} in the list already: left as they are")
        if back:
            text = f"deleted from {CHATS_FILE} since the last write: they get their tags and fields back"
            report.add("NOTE", f"{count(back, 'chat')} of {len(entries)} {text}")
        catalog.chats += new
        return Scope([c["id"] for c in new])

    return edit


# --------------------------------------------------------------------------- restore (M5)


def run_restore(
    base_dir: Path = SCRIPT_DIR,
    name: str | None = None,
    *,
    dev: bool = False,
    library: str | os.PathLike | None = None,
    without_edits: bool = False,
) -> Report:
    """`chatlib.py restore`: list the backups, or go back to one of them.

    Puts back the database, chat.json, tags.json and last-sync.json together. The .url files aren't in
    the backups: `sync` compares them afterwards. A restore that was cut off is simply run again.

    without_edits: a backup made just before a `sync` has the files with the edits by hand that this
    `sync` was run for. This puts back both files as they were before those edits, too.
    """
    report = Report()
    files = load_files(base_dir)
    library_dir = resolve_library(files, dev=dev, library=library, for_write=True)
    report.tool = lambda words: files.command(words + rerun_flags(dev, library_dir, library is not None))
    folder = library_dir / CHATLIB_DIR / BACKUPS_DIR
    backups = list_backups(library_dir)
    if name is None:
        if without_edits:
            raise UsageError("--without-edits needs the name of a backup: `restore` without a name lists them")
        for path in backups[:LINES_SHOWN]:
            report.add("-", f"{path.stem}  ({path.stat().st_size / 1000:.0f} KB)")
        if len(backups) > LINES_SHOWN:
            report.add("-", f"... and {len(backups) - LINES_SHOWN} older ones in {folder}")
        report.result = (
            f"{count(len(backups), 'backup')}, newest first; the time is UTC, and each one was made just before that"
            f" command wrote.\n  To go back to one: {report.tool('restore <name>')}"
            if backups
            else "no backups yet"
        )
        return report
    path = next((p for p in backups if name in (p.name, p.stem)), None)
    if path is None:
        raise UsageError(f"There is no backup {name!r} in {folder}: `restore` without a name lists them")
    if not check_first(report, base_dir, leave_out=("library",)):
        return report
    db_version = find_release(files.compat, files.settings["active"])["db_version"]
    with library_lock(library_dir, "restore"):
        with tempfile.TemporaryDirectory(dir=work_dir(library_dir), prefix="restore-", ignore_cleanup_errors=True) as tmp:
            new = Path(tmp)
            (new / TAGSTUDIO_DIR).mkdir()
            (new / CHATLIB_DIR).mkdir()
            try:
                with zipfile.ZipFile(path) as z:
                    missing = [m for m in IN_BACKUPS if m != LAST_SYNC_FILE and m not in z.namelist()]
                    if missing:
                        raise CheckStop(f"it has no {' and no '.join(missing)}, because that was missing when it was made")
                    for member, target in IN_BACKUPS.items():
                        if member in z.namelist() or member != LAST_SYNC_FILE:
                            (new / target).write_bytes(z.read(member))
                damage = database_damage(new / IN_BACKUPS[DB_NAME])
                if damage:
                    raise CheckStop(f"its database is damaged: {damage}")
                version = read_library_db_version(new)
                if version != db_version:
                    fitting = next((e["release_tag"] for e in files.compat["tested"] if e["db_version"] == version), None)
                    way = (
                        f" To go back to it: install TagStudio {fitting} again, run {report.tool('check --set-active ' + fitting)}"
                        " (it may still say STOPPED because of the newer database), and then this command again"
                        if fitting
                        else f" No release in {COMPAT_FILE} uses that version, so chatlib can't go back to it"
                    )
                    raise CheckStop(
                        f"it was made with another version of TagStudio (its database has version {version}, the release"
                        f" chatlib uses now has {db_version}).{way}"
                    )
                last = load_last_sync(new)[0]
                try:
                    catalog = load_catalog(new, advice=False)
                except CheckStop as e:
                    if last is None:
                        raise
                    if not without_edits:
                        way = report.tool(f"restore {path.stem} --without-edits")
                        raise CheckStop(
                            f"{CHATS_FILE} or {TAGS_FILE} had a mistake when this backup was made. To go back to it as it was"
                            f" before that edit: {way}\n{e}"
                        ) from None
                    catalog = last.catalog()
                edits = edits_since(last, catalog) if last is not None else ""
                if without_edits:
                    if last is None:
                        raise CheckStop("it has no record of the write before it, so --without-edits isn't possible")
                    before = last.catalog()
                    if before.problems():
                        raise CheckStop(problem_list("without the edits its files aren't valid", before.problems()))
                    for file, document in before.documents().items():
                        (new / file).write_bytes(catalog_text(document).encode("utf-8"))
            except (CheckStop, KeyError, zipfile.BadZipFile, OSError) as e:
                raise CheckStop(f"{path.name} can't be restored, so nothing was changed: {e}") from None
            until_now = backup_as_it_is(library_dir).stem
            report.add("MADE", f"a backup of how it was until now: {until_now}")
            swap_in(library_dir, new, until_now)
    report.changed = True
    report.add("DONE", f"database, {CHATS_FILE} and {TAGS_FILE} are back as they were before: {path.stem}")
    report.add(
        "NOTE",
        "What you did in TagStudio since then (favorites, your own tags and fields) is undone, too. To get everything back as it"
        f" was until now: {report.tool('restore ' + until_now)}",
    )
    if edits and without_edits:
        report.add("DONE", f"without the edits by hand that this backup had already ({edits})")
    elif edits:
        report.add(
            "NOTE",
            f"this backup's {CHATS_FILE} and {TAGS_FILE} have edits by hand that weren't in TagStudio yet ({edits}); `sync` brings"
            f" them in. To go back to before these edits, too: {report.tool(f'restore {path.stem} --without-edits')}",
        )
    report.result = f"restored. Now look at what differs in {CHATS_DIR}/ and TagStudio:\n  {report.tool('sync --dry-run')}"
    return report


# What is in a backup, and where it belongs in the library
IN_BACKUPS = {
    DB_NAME: f"{TAGSTUDIO_DIR}/{DB_NAME}",
    CHATS_FILE: CHATS_FILE,
    TAGS_FILE: TAGS_FILE,
    LAST_SYNC_FILE: f"{CHATLIB_DIR}/{LAST_SYNC_FILE}",
}


def edits_since(last: Synced, catalog: Catalog) -> str:
    """How many chats and tags differ from the last write, as in "2 chats and 1 tag"; "" if none does."""

    def as_sets(entry: dict) -> dict:
        plain = {k: v for k, v in entry.items() if k not in ("file", "ts_id")}
        return {k: frozenset(v) if isinstance(v, list) else v for k, v in plain.items()}

    def different(old: dict[str, dict], new: dict[str, dict]) -> int:
        return sum(key not in old or key not in new or as_sets(old[key]) != as_sets(new[key]) for key in old | new)

    before = last.catalog()
    chats, tags = different(before.chat_by_id, catalog.chat_by_id), different(before.tag_by_form, catalog.tag_by_form)
    return " and ".join(count(n, thing) for n, thing in ((chats, "chat"), (tags, "tag")) if n)


def backup_as_it_is(library_dir: Path) -> Path:
    """A backup before a restore. If the database is damaged or something is missing (the best reasons to
    restore), what is there is kept just as it is."""
    db = library_db_path(library_dir)
    complete = all(p.is_file() for p in (db, library_dir / CHATS_FILE, library_dir / TAGS_FILE))
    try:
        if not complete:
            raise ChatlibError("incomplete")
        return make_backup(library_dir, "restore")
    except LockedError:
        raise
    except (ChatlibError, OSError):
        target = new_backup_path(library_dir, "damaged" if complete else "incomplete")
        paths = [db, *(db.with_name(DB_NAME + end) for end in ("-wal", "-shm", "-journal"))]
        paths += [library_dir / CHATS_FILE, library_dir / TAGS_FILE, library_dir / CHATLIB_DIR / LAST_SYNC_FILE]
        made = work_dir(library_dir) / "backup.zip"  # moved into place when it's complete, like every backup
        zip_files(made, [p for p in paths if p.is_file()])
        os.replace(made, target)
        return target


def swap_in(library_dir: Path, new: Path, until_now: str) -> None:
    """Put the restored files in place. The database's helper files must go before the old database is
    replaced by the new one: SQLite would mix them with it. If the database can't be replaced, everything
    is as before; after that, running the same restore again finishes it. until_now: the backup made first."""
    db = library_db_path(library_dir)
    db.parent.mkdir(exist_ok=True)
    away: list[tuple[Path, Path]] = []  # (where it was, where it is)
    try:
        for end in ("", "-wal", "-shm", "-journal"):
            file = db.with_name(DB_NAME + end)
            checkpoint("move the old database away" if not end else "move a helper file away")
            if file.exists():
                use_file(lambda f=file, e=end: os.replace(f, new / f"old{e}"), file)  # Windows: fails while a program has it open
                away.append((file, new / f"old{end}"))
        checkpoint("put the database in place")
        use_file(lambda: os.replace(new / IN_BACKUPS[DB_NAME], db), db)
    except (LockedError, OSError) as e:
        for file, there in away:
            use_file(lambda f=file, t=there: os.replace(t, f), file)
        if away:
            raise ChatlibError(f"The database can't be replaced: {e}. Nothing was changed.") from None
        raise LockedError("TagStudio has this library open: close TagStudio, then try again. Nothing was changed.") from None
    try:
        for name in (CHATS_FILE, TAGS_FILE, IN_BACKUPS[LAST_SYNC_FILE]):
            checkpoint(f"put {name} in place")
            source, target = new / name, library_dir / name
            if source.exists():
                use_file(lambda s=source, t=target: write_file(t, s.read_bytes(), work_dir(library_dir)), target)
            else:
                use_file(lambda t=target: t.unlink(missing_ok=True), target)
        Unfinished(library_dir).remove()
    except (ChatlibError, OSError) as e:
        raise ChatlibError(
            f"{e}\nThe restore isn't finished: the database is back already, but not every file. Solve this, then run the same"
            f" command again. How it was before is in the backup {until_now}."
        ) from None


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


def files_to_make(library_dir: Path, report: Report) -> tuple[dict[str, dict], str]:
    """The content of chat.json and tags.json, if they're missing: as it was after the last write (or as a
    cut-off one was going to leave it), or empty in a new library; and which of these it is. Files that are
    there must be valid. Called before `init` makes anything."""
    empty = Catalog().documents()
    missing = [name for name in empty if not (library_dir / name).exists()]
    last = load_last_sync(library_dir)[0]
    cut_off = Unfinished(library_dir).load() if missing else None
    newest = way_back(library_dir)
    if missing and last is None and cut_off is None and newest:
        raise CheckStop(
            f"{' and '.join(missing)} missing in {library_dir}. An empty file would look as if you had deleted every chat, but"
            f" there are backups. To go back to the newest one: {report.tool('restore ' + newest)}\n"
            "Nothing was changed."
        )
    documents, how = empty, "empty"
    if cut_off is not None:
        documents, how = cut_off.target.documents(), "as the write that was cut off was going to leave it"
    elif missing and last is not None and (last.tags or last.chats):
        tags = None if TAGS_FILE in missing else load_catalog(library_dir, empty).tags
        documents, how = last.catalog(tags).documents(), "as it was after the last write"
    documents = {name: documents[name] for name in missing}
    load_catalog(library_dir, documents)
    return documents, how


def run_init(base_dir: Path = SCRIPT_DIR, *, dev: bool = False, library: str | os.PathLike | None = None) -> Report:
    """`chatlib.py init`: make what's missing in a library, never overwrite anything."""
    report = Report()
    made = make_missing_settings(base_dir)
    if made:
        report.add("MADE", made)
    files = load_files(base_dir)
    library_dir = resolve_library(files, dev=dev, library=library, for_write=True)
    report.tool = lambda words: files.command(words + rerun_flags(dev, library_dir, library is not None))
    check_init_folder(library_dir, make_parents=dev)
    refuse_files_as_folders(library_dir)
    has_library = library_db_path(library_dir).is_file()
    if not has_library and (library_dir / TAGSTUDIO_DIR).exists():
        own, newest = library_dir / TAGSTUDIO_DIR / "backups", way_back(library_dir)
        found = [f"TagStudio's own ones are in {own}"] if any(own.glob("*.sqlite")) else []
        found += [f"the newest of chatlib's goes back with {report.tool('restore ' + newest)}"] if newest else []
        where = f" ({'; '.join(found)})" if found else ""
        raise CheckStop(
            f"{library_dir / TAGSTUDIO_DIR} exists but has no database ({DB_NAME}). If you had one, put a backup back{where}."
            " For a new, empty library: rename that folder, then run init again. Nothing was changed."
        )
    leave_out = ("catalog",) if has_library else ("library", "catalog")
    if not check_first(report, base_dir, library=library_dir, leave_out=leave_out):
        return report
    documents, how = files_to_make(library_dir, report)

    def make_folder(name: str) -> None:
        if not (library_dir / name).is_dir():
            (library_dir / name).mkdir(exist_ok=True)  # another `init` may be making it, too
            report.add("MADE", f"{name}/")

    if not library_dir.exists():
        library_dir.mkdir(parents=True, exist_ok=True)
        report.add("MADE", f"folder {files.show(library_dir)}")
    if has_library:
        add_ts_ignore_line(library_dir, report)  # before .chatlib/ exists: see there
    make_folder(CHATLIB_DIR)
    with library_lock(library_dir, "init"):
        if not has_library and library_db_path(library_dir).is_file():  # made by another program since
            has_library = True
            if not check_first(report, base_dir, library=library_dir, leave_out=("catalog",)):
                return report
            add_ts_ignore_line(library_dir, report)
        if not has_library:
            active = find_release(files.compat, files.settings["active"])
            code = load_tagstudio(source_dir_of(files, active), active["app_version"], active["db_version"])
            make_tagstudio_library(code, library_dir)
            report.add("MADE", f"TagStudio library (database version {read_library_db_version(library_dir)})")
            add_ts_ignore_line(library_dir, report)
        make_folder(CHATS_DIR)
        for name, document in documents.items():
            if (library_dir / name).exists():
                continue
            write_file(library_dir / name, catalog_text(document).encode("utf-8"), work_dir(library_dir))
            report.add("MADE", f"{name} ({how})")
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
    if "fingerprint" in entry and source_fingerprint(source_dir) != entry["fingerprint"]:
        raise CheckStop(
            f"Source copy {where} isn't the code that was tested, although its version is the same (e.g. a copy of the"
            f" main branch, or a file was changed). Download the release's source again, or test this copy:"
            f" {files.command('test ' + entry['release_tag'])}"
        )
    return f"source {where}: version {version}, DB_VERSION {db}", []


# $ and ` are expanded inside "..." by PowerShell (and by Git Bash); PowerShell takes curly quotes for straight ones
_SHELL_SPECIAL = ("$", "`", "“", "”", "„")


def _literal(text: str) -> str:
    """Text in '...', which PowerShell takes as it is, if every ' in it (also a curly one) is doubled."""
    return "'" + re.sub("(['‘’‚‛])", r"\1\1", text) + "'"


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
        return _literal(text)
    # Windows: cmd still expands %NAME% inside "..." when NAME is a set variable (rare in paths).
    return f'"{text}"'


def quote_word(word: str) -> str:
    """A word of a printed command, quoted only if it needs it (same rules as quote_path)."""
    if re.fullmatch(r"[A-Za-z0-9_./:=%+-]+", word):
        return word
    # Windows: a program reads \" as a quote inside a word, so backslashes before the closing quote are doubled
    word = re.sub(r"(\\+)$", r"\1\1", word)
    if any(c in word for c in (*_SHELL_SPECIAL, '"')):
        # PowerShell: '...' is literal; a " inside gets lost in Windows PowerShell 5.1 unless it's \"
        return _literal(word.replace('"', '\\"'))
    return f'"{word}"'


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
            " chatlib never switches to an untested release."  # K2a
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
        f"2. {files.command('test ' + tag)}\n"
        f"   (makes its Python environment, tests chatlib with it and adds it to {COMPAT_FILE})\n"
        f"3. {files.command('check --set-active ' + tag + rerun)}"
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
                    f" (steps:\n{_new_release_steps(files, '<release tag>', rerun)})\nand install its app before step 3"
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
            + f"\nTo get it ready:\n1. its source copy as {s['source_root']}/{match['source_dir']}/\n"
            f"2. {files.command('test ' + match['release_tag'])}  (makes its Python environment)\n"
            f"3. {files.command('check --set-active ' + match['release_tag'] + rerun)}",
        )
        until = f"release {match['release_tag']} is ready on this computer"
    else:
        report.add(
            "NOTE",
            f"TagStudio {app_version} is not tested with chatlib yet. Before switching to it:\n"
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
                f"{header} Choose a library (--dev or --library) to see whether chatlib may keep using {tag}."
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
                f" {until}: probably safe, but untested. To confirm once for"
                f" TagStudio {app_version} + database {db}:\n"
                f"  {files.command('check --accept-fallback ' + app_version + rerun)}"
            )
        return
    if accept_fallback is not None:
        report.add("NOTE", "--accept-fallback can't be used: the library's database changed")
    if library_db > db:
        report.stop(
            f"Writes blocked. {header} The library's database is now version {library_db}, and old code must never"
            f" write a newer database.\nWays forward: make chatlib support TagStudio {app_version} (steps above).\n"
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
            f"2. {files.command('test ' + seen)}  (tests chatlib with it)\n"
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
            f"{SETTINGS_FILE} -> active is {files.settings['active']!r}, which isn't in {COMPAT_FILE} -> tested"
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
            f"library: none chosen ({SETTINGS_FILE} -> library_dir is empty); --library <folder> or --dev checks one",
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
            consequence = "TagStudio would index .chatlib/ (`init` adds the line)"
            if listed is None:
                report.add("WARN", f"the library has no readable .TagStudio/.ts_ignore: {consequence}")
            elif not listed:
                report.add("WARN", f".TagStudio/.ts_ignore has no .chatlib line: {consequence}")
            if "catalog" not in leave_out:
                check_catalog(report, library_dir)
                if (library_dir / CHATLIB_DIR / UNFINISHED_FILE).exists():
                    report.add("WARN", "the last write was cut off: the next command that writes finishes it first")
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


# --------------------------------------------------------------------------- test (M6)

# What TagStudio's core and chatlib need of the packages in TagStudio's own list. The rest is for
# pictures, video and sound.
CORE_PACKAGES = (
    "SQLAlchemy", "structlog", "humanfriendly", "ujson", "pydantic", "toml", "platformdirs", "wcmatch", "semver",
    "typing_extensions", "PySide6",
)  # fmt: skip
VENV_MARKER = "CHATLIB_VENV.txt"
VENV_LOG = "chatlib-install.log"
# Scripts that can run at the same time; those in one group run one after the other (p2_test2 needs p2_test's library)
P2_SCRIPTS = (("p2_test.py", "p2_test2.py"), ("p2_test3.py",), ("p2_test4.py",))


def source_copies(files: Files) -> dict[str, str]:
    """The TagStudio source copies on this computer: release tag (the folder's name) -> version.
    Folders that aren't named like a release, e.g. TagStudio-main, are left out."""
    root = files.path(files.settings["source_root"])
    found = {}
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        if version_key(folder.name) is not None and (folder / "pyproject.toml").is_file():
            with contextlib.suppress(CheckStop):
                found[folder.name] = read_source_versions(folder)[0]
    return found


def choose_release(files: Files, release: str | None) -> str:
    """The release to test: the one asked for, or the source copy that fits the installed app."""
    copies = source_copies(files)
    root = files.path(files.settings["source_root"])
    how = f'Get it from {RELEASES_PAGE}: the release\'s "Source code (zip)", unzipped as {root / "<release tag>"}'
    if release is not None:
        if release not in copies:
            there = f" There: {', '.join(copies)}." if copies else ""
            raise CheckStop(f"No source copy of TagStudio {release} in {root}.{there} {how}")
        return release
    app_version = find_app_version(files.path(files.settings["app_install_dir"]))
    fitting = [tag for tag, version in copies.items() if same_version(version, app_version)]
    if len(fitting) != 1:
        found = f"several source copies: {', '.join(fitting)}. Name one" if fitting else f"no source copy. {how}"
        raise CheckStop(f"TagStudio {app_version} is installed, and there is {found}")
    return fitting[0]


def python_fits(requires: str) -> bool:
    """Whether this Python meets a requires-python text such as ">=3.14,<3.15"."""
    here = tuple(sys.version_info[:3])
    for part in requires.split(","):
        m = re.fullmatch(r"\s*(>=|<=|<|>|==|~=)\s*(\d+(?:\.\d+)*)(\.\*)?\s*", part)
        if m is None:
            continue  # not understood: the tests will tell
        there = tuple(map(int, m[2].split(".")))
        cut = here[: len(there)]
        ok = {">=": here >= there, "<=": cut <= there, "<": here < there, ">": cut > there, "==": cut == there}
        ok["~="] = here >= there and here[: len(there) - 1] == there[:-1]
        if not ok[m[1]]:
            return False
    return True


def core_requirements(source_dir: Path) -> list[str]:
    """The packages chatlib needs, as TagStudio's own pyproject.toml asks for them."""
    project = tomllib.loads((source_dir / "pyproject.toml").read_text(encoding="utf-8-sig"))["project"]
    if not python_fits(project.get("requires-python", "")):
        raise CheckStop(
            f"This TagStudio release needs Python {project['requires-python']}, and this is {sys.version.split()[0]}"
        )

    def plain(name: str) -> str:
        return re.sub(r"[-_.]+", "-", name).lower()

    wanted = {plain(name) for name in CORE_PACKAGES}
    return [d for d in project.get("dependencies", []) if plain(re.split(r"[^A-Za-z0-9._-]", d.strip())[0]) in wanted]


def build_venv(venv_dir: Path, source_dir: Path, progress: Callable[[str], None]) -> None:
    """Make a release's own Python environment (Q3-b). Needs the internet, for the packages."""
    marker, requirements = venv_dir / VENV_MARKER, core_requirements(source_dir)
    if venv_dir.exists():
        if not marker.is_file():
            raise CheckStop(f"{venv_dir} exists but can't be used, and chatlib didn't make it: delete or repair it yourself")
        progress(f"removing the unfinished {venv_dir.name}")
        shutil.rmtree(venv_dir)
    venv_dir.mkdir(parents=True)
    marker.write_text("Made by `chatlib.py test`. Unfinished: a new test makes it again.\n", encoding="utf-8")
    python = str(venv_python(venv_dir))
    pip = [python, "-m", "pip", "install", "--disable-pip-version-check", "--no-input"]
    steps = [
        ("making a Python environment", [sys.executable, "-m", "venv", str(venv_dir)]),
        (f"installing {len(requirements)} packages (a few minutes)", [*pip, *requirements]),
        ("installing TagStudio's source copy", [*pip, "--no-deps", "-e", str(source_dir)]),
    ]
    with open(venv_dir / VENV_LOG, "w+", encoding="utf-8", errors="replace") as log:
        for text, command in steps:
            progress(text)
            log.write(f"\n> {' '.join(command)}\n")
            log.flush()
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False)
            if result.returncode != 0:
                log.seek(0)
                last = "\n".join(log.read().strip().splitlines()[-12:])
                raise ChatlibError(f"{text} failed. The whole log: {venv_dir / VENV_LOG}\n{last}")
    marker.write_text("Made by `chatlib.py test`. Complete.\n", encoding="utf-8")


@dataclass
class ScriptRun:
    """One P2 script's result."""

    name: str
    passed: int = 0
    total: int = 0
    qt: str = ""
    failures: list[str] = field(default_factory=list)


def run_p2_script(base_dir: Path, python: Path, name: str, stand_in: bool) -> ScriptRun:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "P2_FORCE_STANDIN": "1" if stand_in else "0"}
    command = [str(python), str(base_dir / "tests" / name)]
    result = subprocess.run(command, capture_output=True, env=env, cwd=base_dir, check=False)
    out = result.stdout.decode("utf-8", errors="replace").replace("\r\n", "\n")
    run = ScriptRun(name)
    if summary := re.search(r"(?m)^(\d+)/(\d+) passed$", out):
        run.passed, run.total = int(summary[1]), int(summary[2])
    if mode := re.search(r"(?m)^Qt mode: (.*)$", out):
        run.qt = "real" if mode[1].startswith("real") else "stand-in"
    run.failures = [line for line in out.splitlines() if line.startswith("[FAIL]")]
    if not summary or run.passed != run.total:
        errors = result.stderr.decode("utf-8", errors="replace").strip().splitlines()
        run.failures += errors[-6:] or ([] if run.failures else ["it ended without a result"])
    expected = "stand-in" if stand_in else "real"
    if run.qt and run.qt != expected:
        run.failures.append(f"it ran with {run.qt} Qt instead of {expected}: is PySide6 installed?")
    return run


def windows_name() -> str:
    """The system for compat.json, e.g. "Windows 11"."""
    if os.name == "nt":  # Windows: 11 still calls itself version 10; the build number tells them apart
        return "Windows 11" if sys.getwindowsversion().build >= 22000 else "Windows 10"
    return {"Darwin": "macOS"}.get(platform.system(), platform.system())


def run_test(
    base_dir: Path = SCRIPT_DIR,
    release: str | None = None,
    *,
    today: dt.date | None = None,
    progress: Callable[[str], None] = lambda text: None,
) -> Report:
    """`chatlib.py test`: may chatlib be used with a TagStudio release? (K3b, Q3-b)

    Makes the release's Python environment if it's missing, runs the P2 scripts in it twice (with
    real Qt and with the stand-in), and only if everything passes writes the release into compat.json.
    Works on scratch libraries only.
    """
    report = Report(result="nothing was recorded")
    files = load_files(base_dir)
    tag = choose_release(files, release)
    source_dir = files.path(files.settings["source_root"]) / tag
    version, db_version = read_source_versions(source_dir)
    app_version = normalize_version(version)
    if not same_version(tag, version):
        raise CheckStop(f"The folder {source_dir} holds TagStudio {version}: its name must be that release's tag")
    other = next((e for e in files.compat["tested"] if same_version(e["app_version"], version) and e["release_tag"] != tag), None)
    if other is not None:
        raise CheckStop(f"{COMPAT_FILE} lists TagStudio {version} already, as release {other['release_tag']}")
    entry = {
        "release_tag": tag, "app_version": app_version, "db_version": db_version, "source_dir": tag, "result": "ok",
        "runs": [], "fingerprint": source_fingerprint(source_dir),
    }  # fmt: skip
    report.add("OK", f"source copy {files.show(source_dir)}: TagStudio {version}, database version {db_version}")

    venv_dir = venv_dir_of(files, entry)
    try:
        text, warnings = verify_venv(files, entry)
        report.add("OK", text)
        for warning in warnings:
            report.add("WARN", warning)
    except CheckStop:
        build_venv(venv_dir, source_dir, progress)
        text, _ = verify_venv(files, entry)
        report.add("MADE", text)

    missing = [name for group in P2_SCRIPTS for name in group if not (base_dir / "tests" / name).is_file()]
    if missing:
        raise CheckStop(f"The test scripts are missing: {', '.join(missing)} (in {base_dir / 'tests'})")
    python, passed = venv_python(venv_dir), True
    for stand_in in (False, True):
        kind = "with the stand-in for Qt" if stand_in else "with real Qt"
        progress(f"testing {kind}")

        def run_group(group: tuple[str, ...], stand_in: bool = stand_in) -> list[ScriptRun]:
            return [run_p2_script(base_dir, python, name, stand_in) for name in group]

        with ThreadPoolExecutor(len(P2_SCRIPTS)) as pool:
            runs = [run for group in pool.map(run_group, P2_SCRIPTS) for run in group]
        good, total = sum(r.passed for r in runs), sum(r.total for r in runs)
        failures = [f"{r.name}: {line}" for r in runs for line in r.failures]
        if failures:
            passed = False
            report.stop(problem_list(f"{good}/{total} checks passed {kind}", failures), EXIT_ERROR)
        else:
            report.add("OK", f"{good}/{total} checks passed {kind}")
        entry["runs"].append(
            {
                "os": windows_name(),
                "date": (today or dt.date.today()).isoformat(),
                "qt": "stand-in" if stand_in else "real",
                "p2": f"{good}/{total}",
            }
        )
    if not passed:
        report.result = f"chatlib can't be used with TagStudio {version} yet: {COMPAT_FILE} is unchanged"
        return report
    record_tested(files, entry)
    report.changed = True
    report.add("DONE", f"{COMPAT_FILE}: release {tag} is tested")
    if files.settings["active"] == tag:
        report.result = f"chatlib works with TagStudio {version}, the release in use"
    else:
        report.result = f"chatlib works with TagStudio {version}. To use it:\n  {files.command('check --set-active ' + tag)}"
    return report


def record_tested(files: Files, entry: dict) -> None:
    """Add a release to compat.json, or replace its runs on this kind of computer. Newest first."""
    old = find_release(files.compat, entry["release_tag"])
    if old is not None:
        here = {(run["os"], run["qt"]) for run in entry["runs"]}
        entry["runs"] += [run for run in old["runs"] if (run["os"], run["qt"]) not in here]
        files.compat["tested"][files.compat["tested"].index(old)] = entry
    else:
        files.compat["tested"].insert(0, entry)
        files.compat["tested"].sort(key=lambda e: version_key(e["app_version"]) or ((0,), (0, 0)), reverse=True)
    problems = validate_compat(files.compat)
    if problems:
        raise ChatlibError(problem_list(f"{COMPAT_FILE} would become invalid, so it's unchanged", problems))
    write_json(files.base_dir / COMPAT_FILE, files.compat)


# --------------------------------------------------------------------------- command line


class Parser(argparse.ArgumentParser):
    """A command's own parser: options can't be shortened, so "--dry" is no "--dry-run"; and a word like
    "-aB3cD5..." is a chat's id or a name, not an option (chatlib has no options with one dash but -h)."""

    def __init__(self, **options: object) -> None:
        super().__init__(allow_abbrev=False, **options)

    def error(self, message: str) -> None:
        if "unrecognized arguments" in message:
            message += ". A title, name or text with spaces needs quotes around it"
        super().error(message)

    def _parse_optional(self, arg_string: str) -> object:
        if re.match(r"-[^-].{3,}", arg_string):
            return None
        return super()._parse_optional(arg_string)


def build_parser() -> argparse.ArgumentParser:
    parser = Parser(
        prog="chatlib.py",
        description="Keep AI chats, their .url files and TagStudio's tags in step (docs/design.md).",
    )
    commands = parser.add_subparsers(
        dest="command",
        required=True,
        metavar="COMMAND",
        parser_class=Parser,
    )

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
            " once with --accept-fallback, which then warns on every run. Never imports TagStudio, never changes"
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
        help="switch settings.json -> active to this tested release, then check",
    )
    check.add_argument(
        "--accept-fallback",
        metavar="APP_VERSION",
        help="confirm once, for this installed TagStudio version only, that chatlib keeps using the active release"
        " while that version is untested or not ready, and the library's database is unchanged",
    )

    write_options = argparse.ArgumentParser(add_help=False, parents=[library_options])
    write_options.add_argument("--dry-run", action="store_true", help="show what would be done, change nothing")
    write_options.add_argument(
        "--overwrite",
        metavar="CODE",
        help="overwrite exactly the changes made outside chatlib that were shown with this code; `all` instead of a code"
        " overwrites them without showing them first (but never deletes chats that are missing in chat.json)",
    )

    def writes(name: str, text: str, more: str = "", example: str = "", words: str = "") -> argparse.ArgumentParser:
        """words: the usage line's own part, where argparse's would show an order that doesn't work."""
        common = "[--dry-run] [--overwrite CODE] [--library FOLDER | --dev]"
        return commands.add_parser(
            name,
            parents=[write_options],
            usage=f"chatlib.py {name} {words} {common}" if words else None,
            help=text,
            description=f"{text[0].upper()}{text[1:]}.{f' {more}' if more else ''}",
            epilog=f"example:  py -3.14 chatlib.py {name} {example}" if example else None,
            formatter_class=argparse.RawDescriptionHelpFormatter if example else argparse.HelpFormatter,
        )

    a_chat = "the chat: its id (or how it starts, at least 4 characters), link, file name or exact title"
    a_link = "https://claude.ai/chat/04444444-4444-4444-4444-444444444444"

    add = writes("add", "add a chat", example=f'{a_link} "[Vintage Story] KeyLock fork" --tag "Vintage Story" Code',
                 words="LINK TITLE [--tag TAG ...] [--field NAME=TEXT ...] [--id ID] [--platform NAME]")  # fmt: skip
    add.add_argument("link", metavar="LINK", help="the chat's web address")
    add.add_argument("title", metavar="TITLE", help='its title, e.g. "[Main topic] what it is about"')
    add.add_argument("--tag", metavar="TAG", nargs="+", action="extend", default=[], help="its tags")
    add.add_argument("--field", metavar="NAME=TEXT", nargs="+", action="extend", default=[], help='e.g. "Language=C#"')
    add.add_argument("--id", metavar="ID", help="its id, if chatlib can't read it from the link")
    add.add_argument("--platform", metavar="NAME", help="e.g. Claude, if chatlib doesn't know it from the link")

    many = writes(
        "import",
        "add many chats from a file, all or none",
        "The file: a table saved as CSV (columns url, title, and if you like id, platform, tags separated by \";\"; any"
        "\nother column becomes a field; link, name and tag work too), a list like chat.json, or conversations.json from Claude's data export."
        "\nChats that are in the list already stay as they are.",
        "chats.csv --dry-run",
    )
    many.add_argument("file", metavar="FILE", help="the file to read")

    for name, text in (("tag", "put tags on a chat"), ("untag", "take tags off a chat")):
        command = writes(name, text, example='04444444 "Mods (VS)" Code')
        command.add_argument("chat", metavar="CHAT", help=a_chat)
        command.add_argument("tags", metavar="TAG", nargs="+", help="tags from tags.json; short names and aliases work too")

    rename = writes("rename", "give a chat another title", "Its file and its entry in TagStudio follow, with tags and fields.",
                    '04444444 "[Vintage Story] KeyLock fork and speed"')  # fmt: skip
    rename.add_argument("chat", metavar="CHAT", help=a_chat)
    rename.add_argument("title", metavar="TITLE", help="the new title")

    fields = writes("field", "set or remove a chat's fields", example='04444444 "Language=C#" "Date=2026-12-08" --remove Note',
                    words="CHAT [NAME=TEXT ...] [--remove NAME ...]")  # fmt: skip
    fields.add_argument("chat", metavar="CHAT", help=a_chat)
    fields.add_argument("fields", metavar="NAME=TEXT", nargs="*", help="fields to set")
    fields.add_argument("--remove", metavar="NAME", nargs="+", action="extend", default=[], help="fields to remove")

    remove = writes("remove", "take a chat out of the list, with its file and its entry in TagStudio",
                    "The chat itself, on its website, isn't touched.", "04444444")  # fmt: skip
    remove.add_argument("chat", metavar="CHAT", help=a_chat)

    newtag = writes("newtag", "make a tag", example='Mods --parent "Vintage Story" --alias Modding',
                    words="NAME [--shorthand SHORT] [--alias NAME ...] [--parent TAG ...] [--disambiguation TAG] [--category]")  # fmt: skip
    newtag.add_argument("name", metavar="NAME", help="the tag's name")
    newtag.add_argument("--shorthand", metavar="SHORT", help='its shortened name, e.g. "VS"')
    newtag.add_argument("--alias", metavar="NAME", nargs="+", action="extend", default=[], help="other names for searching")
    newtag.add_argument("--parent", metavar="TAG", nargs="+", action="extend", default=[], help="tags it belongs under")
    newtag.add_argument("--disambiguation", metavar="TAG", help="the parent shown in brackets, when several tags share the name")
    newtag.add_argument("--category", action="store_true", help="show it as a category in TagStudio")

    writes(
        "sync",
        "make TagStudio and the .url files match chat.json and tags.json",
        "Run it after you edited those files by hand. Changes made in TagStudio's window are never overwritten without"
        " asking: the command then stops (exit 4) and shows both sides.",
    )
    restore = commands.add_parser(
        "restore",
        parents=[library_options],
        help="list the backups, or go back to one",
        description=(
            "Without a name: list the backups chatlib made before each write. With a name: put back the database,"
            " chat.json and tags.json from that backup. The present state is backed up first, so it can be undone."
            " TagStudio must be closed."
        ),
    )
    restore.add_argument("name", metavar="NAME", nargs="?", help="the backup's name, as the list shows it")
    restore.add_argument(
        "--without-edits",
        action="store_true",
        help="also undo the edits by hand that chat.json and tags.json had when the backup was made (for a `sync` you regret)",
    )
    test = commands.add_parser(
        "test",
        help="test chatlib with a TagStudio release, and set up its Python environment",
        description=(
            "For the first setup, and before you update TagStudio: makes the release's own Python environment if it's"
            " missing (needs the internet), tests chatlib with the release on scratch libraries and, only if everything"
            " passes, adds it to compat.json. Your library isn't touched."
        ),
    )
    test.add_argument("release", metavar="RELEASE", nargs="?", help="its tag, e.g. v9.7.0-pr1 (default: the installed one)")
    commands.add_parser(
        "init",
        parents=[library_options],
        help="make a library, or what's missing in one: chats/, chat.json, tags.json, .chatlib/",
        description=(
            "Make a library, or what's missing in one: the TagStudio library itself in an empty or new folder, chats/,"
            " chat.json and tags.json (empty, or as they were after the last write if they got lost), .chatlib/ (chatlib's"
            " lock and backups) and its line in TagStudio's ignore list; and settings.json if that's missing. Never"
            " overwrites anything, so it's safe to run again."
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
            # Windows: output that goes to another program (or a file) would get an old code page, which can't
            # hold every title and path. Odd characters never crash the output.
            stream.reconfigure(errors="backslashreplace", **({} if stream.isatty() else {"encoding": "utf-8"}))
    argv = sys.argv[1:] if argv is None else argv
    args = build_parser().parse_args(argv)  # a bad command line exits with 2 (S5)
    try:
        if args.command not in ("check", "test"):  # needs TagStudio's code, so the active release's own Python (Q3-b)
            if args.command == "init" and (made := make_missing_settings(SCRIPT_DIR)):
                print(f"  MADE  {made}", flush=True)
            code = rerun_in_venv(SCRIPT_DIR, argv)
            if code is not None:
                return code
        report = run_command(args, argv)
    except ChatlibError as e:
        print(f"chatlib.py: {e}", file=sys.stderr)
        return e.exit_code
    except OSError as e:
        print(f"chatlib.py {args.command}: a file or folder can't be used: {e}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print(f"chatlib.py {args.command}: interrupted. If it was writing, the next command finishes that first.", file=sys.stderr)
        return EXIT_ERROR
    except Exception as e:  # noqa: BLE001  (a mistake in chatlib: say it readably, and where)
        place = traceback.extract_tb(e.__traceback__)[-1]
        print(
            f"chatlib.py {args.command}: an error chatlib didn't expect: {type(e).__name__}: {e} ({Path(place.filename).name},"
            f" line {place.lineno}, {place.name}).\nIf it was writing, the next command finishes that first; `restore` goes back"
            " to a backup from before it.",
            file=sys.stderr,
        )
        return EXIT_ERROR
    print(f"chatlib.py {args.command}, {dt.date.today().isoformat()}")
    print(report.render())
    return report.exit_code


def run_command(args: argparse.Namespace, argv: list[str]) -> Report:
    """Run one command from the command line; its report is printed by main()."""
    if args.command == "test":
        return run_test(SCRIPT_DIR, args.release, progress=lambda text: print(f"  ...   {text}", flush=True))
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
    if args.command == "init":
        return run_init(SCRIPT_DIR, **which)
    if args.command == "restore":
        return run_restore(SCRIPT_DIR, args.name, **which, without_edits=args.without_edits)
    words = own_words(argv)
    start = f"py -3.14 {quote_path(SCRIPT_DIR / 'chatlib.py')}"  # Windows: the launcher's name; elsewhere python3.14
    options = {
        **which,
        "overwrite": args.overwrite,
        "dry_run": args.dry_run,
        "again": lambda option: " ".join([start, *map(quote_word, words), option]),
    }
    if args.command == "sync":
        return run_sync(SCRIPT_DIR, **options)
    if args.command == "import":
        return run_write("import", edit_import(Path(args.file).absolute()), SCRIPT_DIR, **options)
    edits: dict[str, Callable[[], Edit]] = {
        "add": lambda: edit_add(
            args.link, args.title, chat_id=args.id, platform=args.platform, tags=args.tag, fields=args.field
        ),
        "tag": lambda: edit_tag(args.chat, args.tags),
        "untag": lambda: edit_untag(args.chat, args.tags),
        "rename": lambda: edit_rename(args.chat, args.title),
        "field": lambda: edit_field(args.chat, args.fields, args.remove),
        "remove": lambda: edit_remove(args.chat),
        "newtag": lambda: edit_newtag(
            args.name,
            shorthand=args.shorthand,
            aliases=args.alias,
            parents=args.parent,
            disambiguation=args.disambiguation,
            category=args.category,
        ),
    }
    return run_write(args.command, edits[args.command](), SCRIPT_DIR, request=" ".join(map(quote_word, words)), **options)


def own_words(argv: list[str]) -> list[str]:
    """The command line without --overwrite and --dry-run: what the command is, not how it's run."""
    words, skip = [], False
    for word in argv:
        if skip or word.startswith("--overwrite="):
            skip = False
        elif word == "--overwrite":
            skip = True
        elif word != "--dry-run":
            words.append(word)
    return words


if __name__ == "__main__":
    sys.exit(main())
