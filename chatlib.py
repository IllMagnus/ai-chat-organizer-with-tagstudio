"""chatlib.py: keep AI chats, their .url files and TagStudio's tags in step.

One file (S1): its functions can be imported, so tests call them directly, and the command
line is a thin layer on top. Design: docs/design.md (§4 decisions; §5 files, formats and build
plan). Version safety: docs/tagstudio-research.md §9.

Milestone M1: the command line skeleton and `check`. Later milestones add `init` (M2), the
TagStudio layer (M3), `sync` (M4), `add` / `tag` / `untag` / `rename` / `newtag` / `field` /
`remove` (M5) and `test` (M6).

`check` uses the standard library only and never imports TagStudio, so it can't migrate or
change a library. It runs under any Python 3.14:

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
import datetime as dt  # noqa: E402
import http.client  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import sqlite3  # noqa: E402
import tempfile  # noqa: E402
import time  # noqa: E402
import tomllib  # noqa: E402
import urllib.error  # noqa: E402
import urllib.request  # noqa: E402
from collections.abc import Callable  # noqa: E402
from dataclasses import dataclass, field  # noqa: E402
from pathlib import Path  # noqa: E402
from urllib.parse import quote  # noqa: E402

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
    """Write UTF-8 JSON with a 2-space indent and LF line ends (design §5 "File formats").

    The text goes to a temp file with a unique name in the same folder first, which then
    replaces the old file, so a crash can't leave half a file. On failure the temp file is
    removed and the OSError is raised for the caller to report.
    """
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with open(fd, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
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


def object_problems(obj: object, where: str, rules: dict[str, Rule]) -> list[str]:
    """Missing or unknown keys and wrong values in one JSON object."""
    if not isinstance(obj, dict):
        return [f"{where} must be an object ({{...}})"]
    problems = [f"{where}: unknown key {key!r}" for key in obj if key not in rules]
    for key, (test, what) in rules.items():
        if key not in obj:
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
    """Whether .TagStudio/.ts_ignore lists .chatlib; None if there's no readable .ts_ignore."""
    try:
        text = (library_dir / ".TagStudio" / ".ts_ignore").read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return None
    return any(line.strip() in _TS_IGNORE_CHATLIB for line in text.splitlines())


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


# --------------------------------------------------------------------------- check


@dataclass
class CheckReport:
    """What `check` found, line by line, and its exit code."""

    lines: list[tuple[str, str]] = field(default_factory=list)  # (OK / WARN / NOTE / SKIP / STOP, text)
    exit_code: int = EXIT_OK

    def add(self, status: str, text: str) -> None:
        self.lines.append((status, text))

    def stop(self, text: str) -> None:
        self.add("STOP", text)
        self.exit_code = EXIT_CHECK

    def render(self) -> str:
        out = []
        for status, text in self.lines:
            first, *rest = text.splitlines() or [""]
            out.append(f"  {status:<5} {first}")
            out.extend(f"        {line}" for line in rest)
        if self.exit_code == EXIT_OK:
            verdict = "OK, with warnings" if any(s == "WARN" for s, _ in self.lines) else "OK"
        else:
            verdict = f"STOPPED (exit {self.exit_code}): nothing may be written until the STOP lines are solved"
        out.append(f"Result: {verdict}")
        return "\n".join(out)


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
) -> CheckReport:
    """`chatlib.py check` (design §5, research §9). Standard library only: never imports TagStudio.

    accept_fallback: the app version given with --accept-fallback (X2), or None.

    Order: chatlib's files -> app version -> [--set-active] -> active release is tested ->
    its source copy -> its venv -> library database (read-only) -> .ts_ignore -> rules (research
    §9, K2a, Q2) -> GitHub release lookup. state.json is written only when something in it changed.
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
    library_dir = resolve_library(files, dev=dev, library=library)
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
            made_later = " (the dev library is made by `init`, M3)" if dev and not library_dir.exists() else ""
            report.stop(f"{e}{made_later}")
        if library_db is not None:
            listed = ts_ignore_has_chatlib(library_dir)
            consequence = "TagStudio would index .chatlib/ (`init` adds the line, M2)"
            if listed is None:
                report.add("WARN", f"the library has no readable .TagStudio/.ts_ignore: {consequence}")
            elif not listed:
                report.add("WARN", f".TagStudio/.ts_ignore has no .chatlib line: {consequence}")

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
        description="Keep AI chats, their .url files and TagStudio's tags in step (docs/design.md). M1: only `check`.",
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
    args = build_parser().parse_args(argv)  # a bad command line exits with 2 (S5)
    try:
        report = run_check(
            SCRIPT_DIR,
            dev=args.dev,
            library=args.library,
            offline=args.offline,
            online=args.online,
            set_active=args.set_active,
            accept_fallback=args.accept_fallback,
        )
    except ChatlibError as e:
        print(f"chatlib.py: {e}", file=sys.stderr)
        return e.exit_code
    print(f"chatlib.py check, {dt.date.today().isoformat()}")
    print(report.render())
    return report.exit_code


if __name__ == "__main__":
    sys.exit(main())
