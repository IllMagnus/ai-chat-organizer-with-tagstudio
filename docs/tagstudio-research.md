# TagStudio research notes (P1 + P2)

Chat ID: 2026-12-12 16:46. Last updated 2026-12-23 (§9–§11).
Researched against **TagStudio v9.7.0 Pre-Release 1** (git tag `v9.7.0-pr1`, released 10 Dec 2026), the user's installed version. Sources: the repo cloned at that tag (`docs/`, `src/tagstudio/core/`), the GitHub releases page, the user's install folder, and two test scripts (`p2_test.py`, `p2_test2.py`).
Read together with `../AI-NOTES.md` (hub: state, next steps) and `design.md` (decisions). Test scripts are in `../tests/`. This file holds the technical facts. It's also raw material for the TagStudio guide, but it isn't that guide.

## 1. Versions and database

- **Installed app:** `C:\Users\damor\AppData\Local\Programs\TagStudio\`. It's a PyInstaller build: `TagStudio.exe` + `_internal\` (bundled Python 3.14 (`python314.dll`), PySide6/Qt, the `tagstudio` package). The installed version can be read from the folder name **`_internal\tagstudio-9.7.0rc1.dist-info`** (and its `METADATA`). `external scripts\` in the install folder is unrelated: ignore it.
- **Version spelling:** the source's `pyproject.toml` says `9.7.0-rc1`, while the installed dist-info says `9.7.0rc1`. They're the same version: Python normalises `-rc1` to `rc1` (PEP 440). Compare normalised versions, for example with `packaging.version.Version`, or by removing `-`. GitHub calls this release `v9.7.0-pr1`.
- Python **3.14** required (`>=3.14,<3.15`).
- Database: `<library>\.TagStudio\ts_library.sqlite`. `DB_VERSION = 502` (in `src/tagstudio/core/library/alchemy/constants.py`), stored in the `versions` table (keys `CURRENT` and `INITIAL`).
- Version scheme (since >= 100): **major = DB_VERSION // 100** (5 here). A program refuses a library whose major is higher than its own. A higher minor still loads (see section 8 for what that means).
- **Opening a library auto-migrates it** to the program's DB version, after saving a backup to `.TagStudio\backups\ts_library_backup_<UTC date>.sqlite`.
- 9.7.0-pr1 database changes: WAL journal mode (falls back to a rollback journal), 32 KB pages, new entry indexes, foreign keys enforced, orphaned data removed.
- Pre-release warning: the settings system changed and per-library settings were reset.
- Recent schema history: 9.5.4 swapped the IDs in `tag_parents` and moved the DB version into `versions`; 9.6.0 removed hard-coded field types (breaking) and dropped columns.

## 2. Tags (model in `core/library/alchemy/models.py`)

| Property | Notes |
| --- | --- |
| `name` | Full name. **Not unique** (tested: a second "Vintage Story" is accepted); no character limits. |
| `shorthand` | Called "Shortened name" in the UI since 9.7 (still `shorthand` in code). Searchable like an alias. Used in disambiguation. |
| `aliases` | Any number; searchable. Separate table `tag_aliases`. |
| `parent_tags` | Any number (table `tag_parents`: parent_id, child_id). A search for a parent also finds entries tagged with any descendant, at any depth. |
| `disambiguation_id` | The id of **one** parent (a column on the tag). In the UI it's a checkbox next to each parent, and only one can be ticked. Display becomes `Name (parent's shortened name, or its full name if it has none)`. The text can't be typed separately, and the stored name doesn't change. |
| `color_namespace` + `color_slug` | A colour from a palette (namespaces are now called "palettes" in the UI). Custom palettes are allowed. |
| `is_category` | Groups the tag's children under a heading in the Inspector. A child with several category parents shows under each one. |
| `category_exclusions` | Per tag: don't show it under a given category (since 9.6.4). |
| `is_hidden` | Entries with this tag are left out of searches by default (there's a checkbox to show them). |
| `icon` | Column exists, feature not yet available. |

- Built-in tags: **Favorite** and **Archived** (hidden), both children of **Meta Tags** (a category). Tag ids for user tags start at 1000.
- Tags have **no fields and no description** (a tag description is planned for 9.7.x).
- Planned: **component tags** ("has" relationships, beta 9.8.x), **tag overrides** (9.8.x), **tag merging** (9.7.x).

**Disambiguation example:** `Mods` with parent `Vintage Story` (shortened name `VS`), ticked, shows as **Mods (VS)**. `Mods` with parent `Minecraft`, ticked, shows as **Mods (Minecraft)**. Searching `Mods` finds both, while `"Vintage Story" Mods` finds only the VS one (tested).

## 3. Fields (entries only)

- Types: **Text** (with a Multiline option) and **Datetime**. Numeric fields are planned for 9.7.x.
- **Field templates** (Edit → Manage Field Templates) set the name and type. Adding a field copies the template, and later template edits don't change existing fields. Defaults: Title, Author, Artist, URL, Description, Notes, Comments, Date.
- Any field name works from code, e.g. `TextField(name="Language", value="C#")` (tested). Several fields with the same name are allowed on one entry.

## 4. Search syntax

- Tags are the default search (`tag:` is optional). It matches names, shortened names and aliases, and includes descendants.
- Spaces: `"Vintage Story"` or `Vintage_Story`. Unquoted spaces are read as separate terms.
- Operators: `AND` (implicit), `OR`, `NOT` (a search can start with NOT), parentheses. Case doesn't matter.
- `field: text`, and `field: text[name="field name"]`: **new in 9.7.** Case-insensitive substring match. Dates use the format `YYYY-MM-DD`, and a prefix works (`2026-12`).
- `path:`: substring or glob match. Smartcase: an all-lowercase term ignores case, any capital makes it case-sensitive. `path: "[Vintage Story]"` works despite the brackets (tested).
- `filetype: url`, `mediatype: …`, `special: untagged`, `special: empty`, `tag_id:` (internal; exact tag).

## 5. Files on disk

- **Entry paths** are stored relative to the library folder, with `/` separators and Unicode NFD, so Windows behaves the same as Linux.
- **Automatic relinking (new in 9.7):** at refresh, a renamed or moved file is relinked when its modified time + file size match exactly one unlinked entry. When the match is ambiguous it fails, and the entry stays unlinked. There's no manual relinking yet. For our `.url` files it's fragile (section 8, P2-6).
- **Ignore list:** `<library>\.TagStudio\.ts_ignore` (gitignore-style patterns). It's only used when scanning for *new* files. A new library gets a copy of `_internal\tagstudio\resources\templates\ts_ignore_template.txt`, which ignores `*.aae`, `*.json` and `*.xmp`. **The user has emptied `.ts_ignore` in all libraries**, so every file is indexed, including `chat.json` and `tags.json` (allowed by decision); `chatlib.py`, `compat.json` and `settings.json` live in the script folder, not in the library. `init` (M2) adds one line, `.chatlib`, so chatlib's lock file and backups aren't indexed; `check` warns until that line is there.
- **Library settings:** `<library>\.TagStudio\settings.toml`. `sync_on_open = true`, so TagStudio refreshes when it opens a library.
- Planned: **URL entries / bookmarks** (9.8.x, low priority), multiple root folders and a data folder kept separate from the content (9.7.x), **core library + CLI** under the MIT licence (9.9.0).

## 6. Attribute-value idea

Not supported directly. Options at this version:
- **A. Field:** a Text field `Age` = `42`, found with `field: 42[name=age]`. Exact, but fields have no hierarchy.
- **B. Value tag under an attribute tag:** a tag `42` with parent `Years old` and disambiguation on, shown as `42 (Years old)`. Names aren't unique, so other `42` tags can exist under other parents. Catch: a search for `42` matches every tag named 42. An exact match needs `tag_id:` or a unique alias/shortened name (for example `age-42`).
- **C. Wait for component tags** (9.8.x beta), which are meant for this.

## 7. Decisions taken from this research (2026-12-14)

- **II1. Renaming:** `chatlib.py rename` (rename the file, then `update_entry_path`) is **approved**. TagStudio's auto-relink exists, but it isn't reliable for our files (P2-6).
- **II2. A3:** **approved**. The script calls TagStudio's own functions (section 8) and contains no database logic of its own (one exception since M3: the file name column, design.md §4).
- **II3. Version safety:** **approved**. Offline source copy per version, `compat.json`, `check` requires an exact match (the one exception: a fallback the user confirmed once, Q2), an optional online check with the user choosing whether to update, and a fallback to the last working version. Design in section 9.
- **II4. GUI open while the script writes:** no detection. After any write, the script just **reminds the user to refresh** TagStudio. *Replaced 2026-12-23:* chatlib says to **reopen the library**, and only if TagStudio has it open (§11).
- **II5. Disambiguation:** `tags.json` gets an entry naming the one parent that's ticked, for generic names that repeat under different topics (Mods, Launcher, Saves). Since 2026-12-15 required for repeated names (J1, design.md §5).
- **II6. For the future:** native URL entries (9.8) could replace the `.url` files, and the official CLI (9.9) could replace A3.
- **D1. Qt import: "both".** Install PySide6 with the script's packages (the normal path). At startup the script tries the real Qt import, and if Qt is missing or broken it registers the stand-in helper and says so (P2-1).
- **D2.** How `tags.json` identifies tags that share a name: **settled 2026-12-15** (F2): readable name + disambiguation plus TagStudio's `ts_id` (design.md §5).
- **D3.** Section 9 is the agreed **base** for `check` / `compat.json`.

## 8. P2 results (2026-12-14): TagStudio's own code on a scratch library

Test scripts `p2_test.py` (36 checks) and `p2_test2.py` (8 checks). Run with Python 3.14.6 and the TagStudio source at `v9.7.0-pr1`, in Claude's Linux cloud workspace, with the stand-in helper (Qt not installed there). Scratch library `p2-scratch-library\chats\*.url` with the 5 test chats. **44/44 checks passed.**

**Windows re-run (2026-12-15):** Windows 11, Python 3.14.10, PySide6 6.11.2, same source installed editable in `.venv\`. **44/44 with real Qt, and 44/44 with the stand-in** (forced by `P2_FORCE_STANDIN=1`; `-X importtime` confirmed no PySide6 module is loaded then). Output matches the Linux run, including the expected "IntegrityError" log line in check 2b.

**Re-run in the per-release venv (2026-12-17, M1):** `.venvs\v9.7.0-pr1\` (same Python, PySide6 6.11.2, SQLAlchemy 2.0.59, pytest 9.0.3). **44/44 with real Qt and 44/44 with the stand-in**; `-X importtime` again showed no PySide6 module in the stand-in run.

**What works (A3 confirmed)**

| Job | TagStudio call | Result |
| --- | --- | --- |
| Create / open the library | `Library().open_library(dir)` | New library at DB version 502 |
| Add a chat's `.url` file | `add_entries([Entry(path=rel_path, fields=[], date_created, date_modified, file_size, date_added)])` | Works with `[ ]` in names. Adding the same path twice is refused: it returns `[]` and logs "IntegrityError" (expected). |
| Create a tag | `add_tag(Tag(name, shorthand=..., disambiguation_id=parent_id), parent_ids={...}, aliases=[TagAlias("...")])` | Displays `Mods (VS)` / `Mods (Minecraft)` |
| Find a tag | `get_tag_ids_by_name(name)` | Matches name, shortened name and aliases; ignores case; spaces = underscores. Returns **all** tags with that name. (`get_tag_by_name` returns only one, matching name or alias exactly.) |
| Tag / untag a chat | `add_tags_to_entries(entry_ids, tag_ids)` / `remove_tags_from_entries(...)` | Re-adding is a harmless no-op (returns 0) |
| Add a field | `add_field_to_entries(entry_id, TextField(name="Language", value="C#"))` | Any field name works |
| Rename a chat's file | rename on disk, then `update_entry_path(entry_id, new_rel_path)` | Tags and fields kept. Returns False if the new path already exists. |
| Look up an entry | `get_entry_full(entry_id)`, `get_entry_full_by_path(rel_path)`, `get_entry_id_from_path(rel_path)` (-1 if none) | Works |
| Display name | `tag_display_name(tag)` | Includes the disambiguation text |
| Back up | `Library.save_library_backup_to_disk(library_dir)` | `.TagStudio\backups\ts_library_backup_<UTC time>.sqlite` |
| Search (testing) | `search_library(BrowsingState.from_search_query(q), page_size=None).ids` | All 14 test searches correct, e.g. `"Vintage Story"` (finds the RiftLauncher child), `VS`, `Rift`, `"Vintage Story" Mods`, `Code NOT RiftLauncher`, `field: c#[name=language]`, `special: untagged`, `path: "[Vintage Story]"`, `filetype: url` |
| Close | `lib.close()` | — |

`chatlib.py` as built reads all tags with `search_tags("")` and `get_cached_tag`, works out the shown names itself and makes its own backups (design.md §4); `p2_test3.py` tests the calls it added.

Entry stats come from `tagstudio.core.utils.stat`: `get_date_created`, `get_date_modified`, `get_file_size` (pass an `os.stat_result`).

**Things to know (each affects the design)**

- **P2-1. One Qt import.** The chain is `alchemy/library.py` → `alchemy/migrations.py` → `i18n/translations.py` → `qt/helpers/mnemonics.py` → `PySide6.QtGui`/`QtWidgets`, only for `remove_mnemonic_marker(label)`, which strips `&` from menu labels. Decision D1 "both": real Qt first, and the stand-in module registered in `sys.modules["tagstudio.qt.helpers.mnemonics"]` as a fallback (the code is in both test scripts). Both paths tested on Windows (2026-12-15). With PySide6 installed, set `P2_FORCE_STANDIN=1` to force the stand-in.
- **P2-2. Import order.** `tagstudio.core.library.alchemy.library` must be imported **before** `...alchemy.constants`, or SQLAlchemy fails with "expression 'Entry' failed to locate a name".
- **P2-3. Installing.** The source has to be installed as a package (`pip install --no-deps -e <source dir>`), because TagStudio reads its own version from package metadata (otherwise: `PackageNotFoundError: tagstudio`). Dependencies the core needs: SQLAlchemy, structlog, humanfriendly, ujson, pydantic, toml, platformdirs, wcmatch, semver, typing_extensions, plus PySide6 for the Qt path. None of the media packages. Steps in section 10.
- **P2-4. Tag names aren't unique.** `add_tag` creates duplicates without complaint, so `chatlib.py` must look tags up before creating them. Generic names like "Mods" return several tags, so the script needs the parent (or a stored TagStudio tag id) to pick the right one. Settled by D2/F2 (design.md §5).
- **P2-5. TagStudio's own refresh keeps what the script added**, if the library is opened after the write: no duplicates, nothing unlinked. For a window that was open meanwhile, see §11. Extra files in the library root (`chat.json`, `chatlib.py`, `.md`) get indexed too, since `.ts_ignore` is empty.
- **P2-6. Auto-relink is fragile for us.** A single plain rename followed by a refresh was relinked, with its tags kept. But **every `.url` file is exactly 85 bytes** (all claude.ai chat links are the same length), so the match relies on the modified time alone. Two chats renamed with identical size and time were **not** relinked: they stayed unlinked (test T2b). That's why decision II1 holds.
- **P2-7. Paths:** see section 5.

**DB version on open (basis for `check`)**

| Library DB version vs code (502) | What `open_library` does (tested) |
| --- | --- |
| Older (501) | **Migrates the library up** and saves a backup first |
| Same (502) | Opens |
| Newer minor (503) | **Opens anyway, with older code**: no warning |
| Newer major (602) | Refuses: "This library was saved using a newer version of TagStudio…" |

So TagStudio's own guard isn't enough for us: `check` must require an **exact** match, and must run **before** anything imports TagStudio or calls `open_library`.

## 9. Agreed base: `check` and `compat.json` (II3, D3 + user's fallback note)

The files are defined in [design.md §5, "File formats"](design.md#file-formats-format-1-approved-2026-12-15): `compat.json` holds the tested releases (tracked in the repo), `settings.json` holds this computer's setup (library, dev library, install folder, source root, venv root, active release; tracked, plus `settings.example.json`), and `state.json` (git-ignored) holds the last release lookup and the fallback confirmation. `tested` keeps every version tested, newest first, so falling back to the last working one is possible.

`chatlib.py check` (standard library only; doesn't import TagStudio, so it can't migrate anything):
1. **App version:** from the `_internal\tagstudio-<version>.dist-info` folder name in the install folder.
2. **Source copy:** the version in `pyproject.toml` and `DB_VERSION` in `src\tagstudio\core\library\alchemy\constants.py` (read as text). Compare versions normalised (`9.7.0-rc1` = `9.7.0rc1`).
3. **Library:** `versions.CURRENT` from `.TagStudio\ts_library.sqlite`, read with plain `sqlite3`, **read-only**. Tested on 2026-12-17 (M1, SQLite 3.50.4) on copies of a library made by TagStudio. TagStudio keeps this database in WAL mode, and a plain read-only open (`file:<path>?mode=ro`) of a closed library **creates `-wal` and `-shm` files and leaves them behind**. But when WAL fails (e.g. on a network share), TagStudio switches the library to a rollback journal, and a crash mid-write then leaves uncommitted pages in the main file (M1 review, 2026-12-18). So `chatlib.py check` reads the database header (bytes 18–19 = 2 means WAL) and uses:
   - WAL mode and no `-wal` or `-journal` file (TagStudio closed): `?mode=ro&immutable=1`. Every committed change is in the main file, and nothing is created or locked.
   - anything else: `?mode=ro`. With a `-wal` file (TagStudio open, or it crashed) this also reads committed changes still waiting in the WAL, such as a fresh migration, which `immutable` would miss (tested: it read 502 where the WAL held 503); SQLite may then create or update the `-shm` index, nothing else. In rollback mode it respects TagStudio's locks, creates no files, and stops on a hot journal (a cut-off write) instead of reading uncommitted data (tested): open the library once in TagStudio, which rolls it back.

   The path in the URI is quoted, because a `#` in a folder name cut it short (tested). A network path `\\server\share\...` becomes `file:////server/share/...` (tested on `\\127.0.0.1\C$`); `\\?\` and `\\.\` paths stop. If TagStudio opens the library in the same few milliseconds as the read, a stale version could still be read.
4. **Rules:**
   - App = source and library = source DB → **OK**.
   - Library DB > source DB → **stop**: TagStudio was updated, so a new source copy and a re-test are needed.
   - Library DB < source DB → **stop**: the source is newer and would upgrade the library.
   - App ≠ source but DB equal → **ask** the user (probably safe, but untested).
5. **Online (optional):** look up the latest TagStudio release on GitHub, including pre-releases (the user runs a pre-release). If it's newer than the app, tell the user and let them choose: update now (get that release's "Source code (zip)" as `tagstudio-src\<tag>\`, run `chatlib.py test <tag>`, which builds its venv, passes all P2 scripts there and adds the release to `compat.json` → `tested`, install the new app, then `check --set-active <tag>`) or keep using the offline copy. A newer release seen earlier is noted on every run, also when GitHub can't be reached (N4).
6. **Offline:** skip step 5 and say so.
7. **Failed re-test (user's note; designed 2026-12-17 as Q2, design.md §4):** library DB version unchanged → fall back to the last working version after a one-time confirmation; DB version changed → writes blocked until the script is fixed.
8. After a write while TagStudio has the library open: tell the user to reopen it there (II4, changed 2026-12-23: a refresh isn't enough, §11).
9. `check` runs before every write command (and on its own via `chatlib.py check`). Every write command also makes a backup first (design.md §5: `.chatlib\backups\`).

## 10. Setting up on Windows (for `chatlib.py`)

`py -3.14 chatlib.py test` does all of it since M6 (README "Setup"): it makes the release's own venv, `.venvs\<release>\` (Q3-b, design.md §4), with the core packages of P2-3 at the versions the source's `pyproject.toml` asks for, installs the source copy editable (`pip install --no-deps -e`), and tests everything. TagStudio's bundled Python can't be used for scripts, so a normal **Python 3.14** install is needed (`py -3.14 --version`). The current venv was built by hand on 2026-12-17 (Python 3.14.10); one built by `test` from nothing gave the same results on 2026-12-23. For chatlib's own tests, `requirements.txt` adds pytest and two more tools.

A new release gets its own venv with its own source installed, so switching only changes `active` in `settings.json`.

**Re-test before a TagStudio update:** `py -3.14 chatlib.py test <release>`. It runs `tests\p2_test.py` to `p2_test4.py` in that release's venv, with real Qt and with the stand-in (`P2_FORCE_STANDIN=1`), and adds the version to `compat.json` → `tested` only if every check passes (design.md §5, K3b). The scripts build their own scratch libraries in `tests\scratch\p2\`, never touch a real library, and only delete folders carrying their `P2_SCRATCH_LIBRARY.txt` marker. They can also be run one by one with the venv's Python.

## 11. More facts, tested for M3 and M4 (2026-12-23)

Found in v9.7.0-pr1's code and on scratch libraries while writing the TagStudio layer. The full list (146 facts with file and line) is in [../experiment/tagstudio-facts.md](../experiment/tagstudio-facts.md); `p2_test3.py` checks the ones chatlib depends on.

- **An open window doesn't see chatlib's changes until the library is reopened.** Tag names, aliases and parents are read once, when a library is opened. The list of known files is also kept: after another program adds or renames a file's entry, the window's sync (Ctrl+R) tries to add it again, and TagStudio then refuses the whole batch of up to 1,000 new files, without a message. Nothing is deleted. New searches do see new entries, their tags and fields. Selecting a chat reads its tags and fields again (`inspector.py`; seen in the app by the user, 2026-12-24), so after changing only those, chatlib says to select the chat again.
- **Saving an *Edit tag* window** that was open meanwhile writes back all aliases and parents it loaded earlier, so it can undo chatlib's.
- **`update_tag`** reports neither success nor failure. Aliases must be passed with the tag's own `TagAlias` objects: a new object for a name the tag has already makes TagStudio drop that alias. Passing `parent_ids` without the disambiguating parent clears the disambiguation. `None` leaves parents, aliases or exclusions alone.
- **Parent loops** are accepted (only a tag's own id is refused); searching any tag in the loop then finds the chats of all of them.
- **`add_entries`** stores an entry with its tags and fields in one step. One path that exists already refuses the whole call.
- **`update_entry_path`** returns False also when the entry has that path already, and leaves the `filename` and `suffix` columns at the old name.
- **Automatic relinking** (at every sync, also when a library is opened) matches a missing entry with a new file by modified time + size, or by file name alone in another folder. Equal times can give a chat's tags to another chat's file.
- **Fields:** a removed field's number is used again, so fields must be changed in place, never removed and added. The window's editor turns no-break spaces into spaces and `\r\n` into `\n`.
- **Waiting:** TagStudio's connections wait up to 60 s for another writer, but functions that read before they write fail at once with "database is locked".
- **Ignore list:** a pattern with spaces in front, or on the first line after a byte order mark, doesn't work. Adding a pattern doesn't remove files that are in the library already.
- **Search:** tag words match whole names, shorthands or aliases. A same-named tag can be picked with `tag_id:<number>` or a unique alias: with the alias `Mods (VS)`, searching `"Mods (VS)"` finds only that tag. Upper/lower case doesn't matter for tags in any alphabet, but in `field:` searches only for A–Z.
- **Opening files:** double-clicking uses `cmd`, which replaces `%NAME%` in file names.

## 12. Building a separate portable TagStudio (2026-12-27)

Done once with v9.7.0-pr1 on Windows, to try a bug fix in the window before a release had it. chatlib doesn't need it. The build was deleted afterwards; `dev-builds\` is git-ignored for the next one.

- **Source:** work on a copy, e.g. `dev-builds\<name>\source\`, never in `tagstudio-src\`: a change there makes `check` stop (fingerprint, X12).
- **Packages:** chatlib's venv has only TagStudio's core packages. The app needs the rest of `dependencies` in its `pyproject.toml` too (28 packages, 109 MB), plus PyInstaller (`~=6.21`). Install them with `pip install --target` into folders in `dev-builds\` (here `tools-app\` and `tools-build\`), so the venv stays as it is.
- **Build**, from the `source\` folder, with the copy's `src\`, `tools-build\` and `tools-app\` in `PYTHONPATH` (full paths, separated by `;`). It takes about 3 minutes and makes `TagStudio.exe` (219 MB) next to `source\`:
  `<venv python> -m PyInstaller --noconfirm --distpath ../ --workpath ../../work scripts/tagstudio.spec -- --portable`
- **Start** it with its own settings, so the installed app's settings and recent libraries stay untouched:
  `TagStudio.exe --settings-file <folder>\app_settings.toml --state-file <folder>\app_state.json`
- **Libraries:** open only test libraries with it; a newer version upgrades a library's database when it opens it (§1).
- **TagStudio's own tests:** `pytest`, `pytest-qt`, `pytest-mock`, `syrupy` and `pytest-xdist` in one more folder (`tools-test\`), then `python -m pytest tests -n 8` with `QT_QPA_PLATFORM=offscreen`. `pyproject.toml` sets `pythonpath = ["src"]`, which wins over `PYTHONPATH`: to run them against other source, add `-o pythonpath=<that src>`. Four symlink tests fail on Windows without administrator rights or Developer Mode (WinError 1314).
