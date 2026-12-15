# TagStudio research notes (P1 + P2)

Chat ID: 2026-12-12 16:46. Last updated 2026-12-14.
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
- **Ignore list:** `<library>\.TagStudio\.ts_ignore` (gitignore-style patterns). It's only used when scanning for *new* files. A new library gets a copy of `_internal\tagstudio\resources\templates\ts_ignore_template.txt`, which ignores `*.aae`, `*.json` and `*.xmp`. **The user has emptied `.ts_ignore` in all libraries**, so every file is indexed, including `chat.json`, `tags.json`, `compat.json` and `chatlib.py` (allowed by decision). No further action is needed.
- **Library settings:** `<library>\.TagStudio\settings.toml`. `sync_on_open = true`, so TagStudio refreshes when it opens a library.
- Planned: **URL entries / bookmarks** (9.8.x, low priority), multiple root folders and a data folder kept separate from the content (9.7.x), **core library + CLI** under the MIT licence (9.9.0).

## 6. Attribute-value idea

Not supported directly. Options at this version:
- **A. Field:** a Text field `Age` = `42`, found with `field: 42[name=age]`. Exact, but fields have no hierarchy.
- **B. Value tag under an attribute tag:** a tag `42` with parent `Years old` and disambiguation on, shown as `42 (Years old)`. Names aren't unique, so other `42` tags can exist under other parents. Catch: a search for `42` matches every tag named 42. An exact match needs `tag_id:` or a unique alias/shortened name (for example `age-42`).
- **C. Wait for component tags** (9.8.x beta), which are meant for this.

## 7. Decisions taken from this research (2026-12-14)

- **I1. Renaming:** `chatlib.py rename` (rename the file, then `update_entry_path`) is **approved**. TagStudio's auto-relink exists, but it isn't reliable for our files (P2-6).
- **I2. A3:** **approved**. The script calls TagStudio's own functions (section 8) and contains no database logic of its own.
- **I3. Version safety:** **approved**. Offline source copy per version, `compat.json`, `check` requires an exact match, an optional online check with the user choosing whether to update, and a fallback to the last working version. Design in section 9.
- **I4. GUI open while the script writes:** no detection. After any write, the script just **reminds the user to refresh** TagStudio.
- **I5. Disambiguation:** `tags.json` gets an optional entry naming the one parent that's ticked. Convention: only for generic names that repeat under different topics (Mods, Launcher, Saves).
- **I6. For the future:** native URL entries (9.8) could replace the `.url` files, and the official CLI (9.9) could replace A3.
- **D1. Qt import: "both".** Install PySide6 with the script's packages (the normal path). At startup the script tries the real Qt import, and if Qt is missing or broken it registers the stand-in helper and says so (P2-1).
- **D2.** How `tags.json` identifies tags that share a name: **todo** (P2-4).
- **D3.** Section 9 is the agreed **base** for `check` / `compat.json`.

## 8. P2 results (2026-12-14): TagStudio's own code on a scratch library

Test scripts `p2_test.py` (36 checks) and `p2_test2.py` (8 checks). Run with Python 3.14.6 and the TagStudio source at `v9.7.0-pr1`, in Claude's Linux cloud workspace, with the stand-in helper (Qt not installed there). Scratch library `p2-scratch-library\chats\*.url` with the 5 test chats. **44/44 checks passed.**

**Windows re-run (2026-12-15):** Windows 11, Python 3.14.10, PySide6 6.11.2, same source installed editable in `.venv\`. **44/44 with real Qt, and 44/44 with the stand-in** (forced by `P2_FORCE_STANDIN=1`; `-X importtime` confirmed no PySide6 module is loaded then). Output matches the Linux run, including the expected "IntegrityError" log line in check 2b.

**What works (A3 confirmed)**

| Job in `chatlib.py` | TagStudio call | Result |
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

Entry stats come from `tagstudio.core.utils.stat`: `get_date_created`, `get_date_modified`, `get_file_size` (pass an `os.stat_result`).

**Things to know (each affects the design)**

- **P2-1. One Qt import.** The chain is `alchemy/library.py` → `alchemy/migrations.py` → `i18n/translations.py` → `qt/helpers/mnemonics.py` → `PySide6.QtGui`/`QtWidgets`, only for `remove_mnemonic_marker(label)`, which strips `&` from menu labels. Decision D1 "both": real Qt first, and the stand-in module registered in `sys.modules["tagstudio.qt.helpers.mnemonics"]` as a fallback (the code is in both test scripts). Both paths tested on Windows (2026-12-15). With PySide6 installed, set `P2_FORCE_STANDIN=1` to force the stand-in.
- **P2-2. Import order.** `tagstudio.core.library.alchemy.library` must be imported **before** `...alchemy.constants`, or SQLAlchemy fails with "expression 'Entry' failed to locate a name".
- **P2-3. Installing.** The source has to be installed as a package (`pip install --no-deps -e <source dir>`), because TagStudio reads its own version from package metadata (otherwise: `PackageNotFoundError: tagstudio`). Dependencies the core needs: SQLAlchemy, structlog, humanfriendly, ujson, pydantic, toml, platformdirs, wcmatch, semver, typing_extensions, plus PySide6 for the Qt path. None of the media packages. Steps in section 10.
- **P2-4. Tag names aren't unique.** `add_tag` creates duplicates without complaint, so `chatlib.py` must look tags up before creating them. Generic names like "Mods" return several tags, so the script needs the parent (or a stored TagStudio tag id) to pick the right one. Open question D2.
- **P2-5. Refresh is safe.** After the script adds entries, TagStudio's own refresh keeps them: no duplicates, nothing unlinked. Extra files in the library root (`chat.json`, `chatlib.py`, `.md`) get indexed too, since `.ts_ignore` is empty.
- **P2-6. Auto-relink is fragile for us.** A single plain rename followed by a refresh was relinked, with its tags kept. But **every `.url` file is exactly 85 bytes** (all claude.ai chat links are the same length), so the match relies on the modified time alone. Two chats renamed with identical size and time were **not** relinked: they stayed unlinked (test T2b). That's why decision I1 holds.
- **P2-7. Paths:** see section 5.

**DB version on open (basis for `check`)**

| Library DB version vs code (502) | What `open_library` does (tested) |
| --- | --- |
| Older (501) | **Migrates the library up** and saves a backup first |
| Same (502) | Opens |
| Newer minor (503) | **Opens anyway, with older code**: no warning |
| Newer major (602) | Refuses: "This library was saved using a newer version of TagStudio…" |

So TagStudio's own guard isn't enough for us: `check` must require an **exact** match, and must run **before** anything imports TagStudio or calls `open_library`.

## 9. Agreed base: `check` and `compat.json` (I3, D3 + user's fallback note)

`compat.json` (in the library folder next to `chatlib.py`; exact format still to define):

```json
{
  "app_install_dir": "C:/Users/damor/AppData/Local/Programs/TagStudio",
  "library_dir": "C:/Users/damor/Desktop/Desktop Archive/AI Chats",
  "source_root": "C:/Users/damor/Desktop/Desktop Archive/IT/claude/TagStudio/tagstudio-src",
  "active": "v9.7.0-pr1",
  "tested": [
    {
      "release_tag": "v9.7.0-pr1",
      "app_version": "9.7.0rc1",
      "db_version": 502,
      "source_dir": "v9.7.0-pr1",
      "result": "ok",
      "runs": [
        { "os": "Windows 11", "date": "2026-12-15", "qt": "real",     "p2": "44/44" },
        { "os": "Windows 11", "date": "2026-12-15", "qt": "stand-in", "p2": "44/44" },
        { "os": "Linux",      "date": "2026-12-14", "qt": "stand-in", "p2": "44/44" }
      ]
    }
  ],
  "last_check": { "date": null, "online": null, "latest_release_seen": null }
}
```

`tested` keeps every version tested, newest first, so falling back to the last working one is possible.

`chatlib.py check` (standard library only; doesn't import TagStudio, so it can't migrate anything):
1. **App version:** from the `_internal\tagstudio-<version>.dist-info` folder name in the install folder.
2. **Source copy:** the version in `pyproject.toml` and `DB_VERSION` in `src\tagstudio\core\library\alchemy\constants.py` (read as text). Compare versions normalised (`9.7.0-rc1` = `9.7.0rc1`).
3. **Library:** `versions.CURRENT` from `.TagStudio\ts_library.sqlite`, opened **read-only** (`sqlite3.connect("file:<path>?mode=ro", uri=True)`; tested).
4. **Rules:**
   - App = source and library = source DB → **OK**.
   - Library DB > source DB → **stop**: TagStudio was updated, so a new source copy and a re-test are needed.
   - Library DB < source DB → **stop**: the source is newer and would upgrade the library.
   - App ≠ source but DB equal → **ask** the user (probably safe, but untested).
5. **Online (optional):** look up the latest TagStudio release on GitHub, including pre-releases (the user runs a pre-release). If it's newer than the app, tell the user and let them choose: update now (download that release's "Source code (zip)", unzip as `tagstudio-src\<tag>\`, reinstall it into the venv, re-test) or keep using the offline copy.
6. **Offline:** skip step 5 and say so.
7. **Todo (user's note):** if a re-test of a new version fails, ask whether to fall back to the last working version and fix the script later.
8. After any write: remind the user to refresh TagStudio (I4).
9. `check` runs before every write command (and on its own via `chatlib.py check`). Every write command also backs up `.TagStudio\` first.

## 10. Setting up on Windows (for `chatlib.py`)

Done and working on the user's computer (2026-12-15, Python 3.14.10). TagStudio's bundled Python can't be used for scripts, so a normal **Python 3.14** install is needed (`py -3.14 --version`).

```bat
cd "C:\Users\damor\Desktop\Desktop Archive\IT\claude\TagStudio"
py -3.14 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install --no-deps -e "tagstudio-src\v9.7.0-pr1"
```

Version pins (in `requirements.txt`) come from the source's `pyproject.toml`. When TagStudio updates, recheck them there. `-e` (editable) points at the source copy: to switch versions, run the second `pip install` again with the other folder.

**Re-test after a TagStudio update:** run `tests\p2_test.py`, then `tests\p2_test2.py`, with the new source installed. They build their own scratch libraries next to the scripts and never touch a real library. They only delete folders carrying their `P2_SCRATCH_LIBRARY.txt` marker. Every check should pass. Run them a second time with `P2_FORCE_STANDIN=1` (PowerShell: `$env:P2_FORCE_STANDIN='1'`) to test the stand-in too. Then add the version to `compat.json` → `tested`.
