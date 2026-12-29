# Chat organization with TagStudio: design

Full design: decisions with reasons, rejected alternatives, file specs. Copied from `start context\tagstudio-context.md` (2026-12-14), the original snapshot. That folder stays local, not in the public repo: it holds the real chat ids.
Read together with:
- `../AI-NOTES.md`: the hub: current state, open questions, next steps. Start there.
- `tagstudio-research.md`: technical facts about TagStudio, P2 test results, the agreed `check` / `compat.json` base, Windows setup steps
- `../tests/p2_test.py` to `../tests/p2_test4.py`: working examples of every TagStudio call the script needs; also the re-test for TagStudio updates

Where older material (including `start context\`, the "Chat tags legend" doc and the old `tag-chats` skill) disagrees with `AI-NOTES.md` or this file, those win.

## 0. Index

<!-- Keep this list in step with the headings below (R7). Anchors follow GitHub's rules: lowercase, punctuation removed, spaces become "-". -->

- [1. Goal](#1-goal)
- [2. How it will work](#2-how-it-will-work)
- [3. Locations](#3-locations-users-windows-11-computer)
- [4. Decisions (and why)](#4-decisions-and-why)
  - [Alternatives considered and rejected](#alternatives-considered-and-rejected)
- [5. Files, scripts and skills](#5-files-scripts-and-skills)
  - [Details: what each one contains and how it's used](#details-what-each-one-contains-and-how-its-used)
  - [File formats](#file-formats-format-1-approved-2026-12-15)
  - [Build plan](#build-plan-approved-2026-12-17)
- [6. Limits, risks and safety](#6-limits-risks-and-safety)
- [7. TagStudio: summary](#7-tagstudio-summary-details-in-tagstudio-researchmd)
  - [Attribute-value tags](#attribute-value-tags-users-idea-from-a-youtube-video-about-tagstudio)
- [8. Open questions](#8-open-questions)
- [9. Reference data](#9-reference-data)
  - [Old title tags](#old-title-tags-starting-point-for-the-new-tag-set)
  - [Example chats](#example-chats-for-testing)
- [10. History](#10-history)
  - [Ideas for later](#ideas-for-later)

## 1. Goal

Organize all AI chats (Claude, Perplexity, Character.AI, others), scaling to hundreds or thousands, with tags instead of folders, using **TagStudio**. Later the same system may cover other things too.

## 2. How it will work

```
AI Chats/                     ← TagStudio library (opened in TagStudio)
├─ .TagStudio/                ← TagStudio's database, backups, settings, .ts_ignore (made by TagStudio)
├─ .chatlib/                  ← chatlib's lock file, backups and last sync (listed in .ts_ignore)
├─ chat.json                  ← master list of chats
├─ tags.json                  ← tag registry
├─ tag-conventions.md         ← human rules for picking tags and titles
└─ chats/
   ├─ [Vintage Story] KeyLock fork cleanup__04444444.url
   └─ ...

Script folder (this repo in 1.0; a release download later, L2)
├─ chatlib.py                 ← the script
├─ compat.json                ← tested TagStudio versions (tracked, shipped)
├─ settings.json              ← this computer's settings (tracked; plus settings.example.json)
├─ state.json                 ← this computer's state: last check, fallback (git-ignored)
├─ .venvs/<release>/          ← one Python environment per TagStudio release (git-ignored)
├─ tagstudio-src/<release>/   ← offline TagStudio source per release (git-ignored)
└─ dev-libraries/dev-<n>/     ← fake libraries for development; --dev uses dev-1 (git-ignored)
```

1. In a chat, the user asks Claude to **rename** it (`rename-chat` skill) and to **add/tag** it (`tag-chat` skill).
2. The `tag-chat` skill (or the user) runs `chatlib.py`, which adds the chat to `chat.json`, creates its `.url` file and tags it in TagStudio.
3. If TagStudio has the library open, the user reopens it there, or only selects the chat again (the script says which; a refresh isn't enough), then browses and searches chats. Double-clicking a `.url` opens the chat.

Claude runs the script on the user's Windows 11 computer when the chat is linked to it (Claude desktop app with the folder added, or Claude Code). Otherwise Claude gives the command and the user runs it. Both are fine.

## 3. Locations (user's Windows 11 computer)

| What | Path |
| --- | --- |
| Installed TagStudio app | `C:\Users\damor\AppData\Local\Programs\TagStudio\` (version: `_internal\tagstudio-9.7.0rc1.dist-info`) |
| Library with the chats | `C:\Users\damor\Desktop\Desktop Archive\AI Chats\` |
| Project folder (these notes, scripts in progress) | `C:\Users\damor\Desktop\Desktop Archive\IT\claude\TagStudio\` |
| Offline TagStudio source copies | `...\IT\claude\TagStudio\tagstudio-src\<release tag>\`. Current: `tagstudio-src\v9.7.0-pr1\` (made by the user from the release's "Source code (zip)"). **Ignore `tagstudio-src\TagStudio-main\`** (main branch, not the installed release). |
| Python environments for the script | One per TagStudio release: `...\IT\claude\TagStudio\.venvs\<release>\` (Q3-b), built by `chatlib.py test` (M6). Current: `.venvs\v9.7.0-pr1\` (Python 3.14.10, built by hand in M1 on 2026-12-17; research §10). The old shared `.venv\` is deleted. |
| Fake libraries for development | `...\IT\claude\TagStudio\dev-libraries\dev-1\` (used by `--dev`), `dev-2\`, … (git-ignored; R1, R6). The `dev-` prefix matters: TagStudio's Open Recent menu shows only a library folder's own name. Throwaway test libraries: `tests\scratch\` (R4). |
| Script settings | `settings.json` next to `chatlib.py` holds the paths above and the active release (G3, K1); `compat.json` beside it lists tested releases; `state.json` (git-ignored) holds this computer's state (C6-a). |

Ignore `external scripts\` in the TagStudio install folder: it's unrelated.

## 4. Decisions (and why)

| Area | Decision | Why |
| --- | --- | --- |
| Chat titles | `[Main topic] session subtopics`, e.g. `[Vintage Story] KeyLock fork cleanup`. No tags in titles. | Brackets make the main topic stand out, a search for `[Vintage Story]` matches only the main topic, and topic names can contain dashes. |
| Where tags live | `tags.json` (tag registry, the master, F1), `chat.json` (which tags each chat has) and TagStudio; not in titles | `tags.json` is the one place tags are defined; titles stay readable. |
| Tag format | TagStudio's: natural names (`Vintage Story`), aliases, shortened names (`VS`), parent tags, disambiguation | Use TagStudio fully; the old CamelCase `[VintageStory]` style is dropped. |
| Writing tags to TagStudio | **A3**: through TagStudio's own Python code, not raw SQL. **Confirmed by P2 tests** (44/44). Calls listed in research §8. | Follows TagStudio's own rules; the script contains no database logic of its own, except for the file name column (M3, below). |
| `.url` file names | **B1**: title + short id | Readable and unique. |
| Renaming a chat's file | `chatlib.py rename`: rename the file, then `update_entry_path` (tags and fields kept; tested) | TagStudio 9.7 can auto-relink renamed files, but every claude.ai `.url` file is 85 bytes, so the match relies on the modified time only and fails when two match (tested). |
| File type | `.url` | Double-click opens the chat in the browser. Notes go in `chat.json` or TagStudio fields. |
| Script and data files in the library | Allowed, and indexed: the user emptied `.ts_ignore` in all libraries | TagStudio indexing `chat.json`, `tags.json` and `tag-conventions.md` is fine; `chatlib.py`, `compat.json` and `settings.json` live in the script folder (G3), and the script only creates `.url` files in `chats/`. |
| `chat.json` entries | Required: `id`, `url`, `platform`, `title`, `tags`. Anything else in a free-form `fields` object. | Needs vary a lot per entry. TagStudio text fields can mirror them (`field:` search works). |
| Filling `chat.json` | Start empty. Each chat adds itself, with its link and info, when the user asks inside it; `import` (M5) adds many at once from a table or an export. | Works for one chat and for hundreds. |
| Disambiguation | In `tags.json`, `disambiguation` names **one** parent (TagStudio allows only one; the UI shows it as a tick). **Required when tags share a name** (Mods, Launcher, Saves), enforced by the script; not needed for unique names (J1). | Display becomes e.g. `Mods (VS)`, using the parent's shortened name, so repeated tags can't be confused when picking them, and chats can name them uniquely (F3). |
| Skills | Separate `rename-chat` and `tag-chat` | Different jobs; often one without the other. Both can run on one request. |
| Version safety | `chatlib.py check` + `compat.json` + an **offline source copy per TagStudio release**. `check` reads the app, source and library versions without importing TagStudio and requires an **exact** match. When online, it also looks for newer releases and the user chooses whether to update. If a new version fails its re-test: a fallback is offered when the library's database version is unchanged, writes are blocked when it changed (Q2, row below). After a TagStudio update, `check` offers to switch `active` (`settings.json`) to the new release, only once `chatlib.py test` has passed and recorded it (K2a, K3b). Design: research §9 (agreed base) and §5 here. | Opening a library with different TagStudio code silently upgrades it (older DB) or writes to it with older code (newer minor DB): tested. Offline copy keeps it working without internet. |
| Qt dependency (D1) | **Both**: install PySide6 with the script's packages; at startup try real Qt, and if it's missing or broken use a small stand-in helper and say so. | TagStudio's core imports Qt once, for a helper that strips `&` from menu labels. Real Qt = TagStudio's code unchanged; the stand-in = works without Qt. |
| TagStudio open while the script writes | The script writes anyway. After each write it **reminds the user** to refresh TagStudio (changed 2026-12-23, see "While TagStudio is open" below: to reopen the library, and only if it's open). | User's choice; simple. |
| Where the work happens | Research/tests (P1, P2) done in the Claude app; **writing `chatlib.py` in Claude Code** on the user's computer | Claude Code works directly in the Windows folders and runs Python there. |
| Claude Projects | One **TagStudio** Project for this work (memory: shared). Postponed: Projects currently bugged. | Holds `AI-NOTES.md`, this file and instructions. Not used for sorting chats. |
| Chat list mirror in Claude | None | Would go out of date. A sync from the user's future Oracle Cloud server is an idea for later. |
| Old legend doc | Retire, or cut down to `tag-conventions.md` | Its tag table would duplicate `tags.json`. |
| Duplicate sticker chat | Not archived | User's choice. |
| For the future | Watch TagStudio's native URL entries (9.8) and official CLI (9.9) | Could replace the `.url` files and A3. |
| Development and tests (R1–R4, R6, 2026-12-17) | Only on fake libraries in the project folder: `dev-libraries\dev-1\` (picked with `--dev`; more as `dev-2\`, … via `--library`) and pytest's `tests\scratch\` (marker-file rule, like P2). `library_dir` doesn't point to the real library until go-live (step G), so a command without `--dev` or `--library` can't reach the real library. | The real library is touched only after `check` exists and the user agrees (TS4); a forgotten flag must not reach it. |
| chatlib's files inside a library (S4, C5, 2026-12-17) | A `.chatlib\` folder in the library root: lock file and backups. `init` adds `.chatlib` to `.ts_ignore`; `check` warns if the line is missing. | Clearly ours; survives deleting or rebuilding `.TagStudio\` (exactly when backups matter); independent of TagStudio's folder layout (a separate data folder is planned for 9.7.x). |
| Backups until AI-NOTES L4 is settled (C5i, 2026-12-17) | Before each write: the database (SQLite's backup method, as TagStudio's own backup uses), `chat.json`, `tags.json` and `last-sync.json` into one zip (see "Backups (M3)" below). Nothing is deleted. | How many to keep, what to include and where is an open question for after 1.0. |
| This computer's state (C6-a, 2026-12-17) | `state.json` next to `chatlib.py`, git-ignored: `last_check` and the fallback confirmation (Q2). | `settings.json` is tracked; writing `last_check` there would change it on nearly every run. |
| Python environments (Q3-b, R5, 2026-12-17) | One venv per TagStudio release, `.venvs\<release>\`. `chatlib.py test` builds it from that release's own package pins. `chatlib.py` starts under any Python 3.14 and restarts itself in the active release's venv for TagStudio work. | Releases never share packages; switching or falling back only changes `active`, reinstalls nothing and works offline. |
| Failed re-test of a new release (Q2, 2026-12-17) | Library database version unchanged → `check` offers to keep using the last working release, also before the new one is tested (Q2-when); confirmed once per app + database version (`state.json`), then a warning on every run (Q2-a). Database version changed → writes blocked until the script is fixed; `check` prints the manual way back (old app + TagStudio's pre-upgrade backup) but never does it (Q2-b). Both end when the new release passes `test` and becomes `active`. | Old code must never write a newer database. A same-database fallback is "probably safe, but untested" (research §9), so it's an explicit opt-in. |
| Tags chatlib doesn't manage (C4, 2026-12-17) | Favorite, Archived and any tag not in `tags.json` are never removed from chats, only noted; W1 covers `tags.json` tags only. Bringing one in: `newtag` with the same name takes it over; automatically after 1.0 (AI-NOTES L1). | Otherwise every Favorite set in TagStudio would stop the next write. |
| Extra commands (C1–C3, 2026-12-17) | `newtag` (C1; `edittag` / `deltag` later), `field` (C2), `remove` (C3) | Commands are safer than editing `tags.json` and `chat.json` by hand, which also works (then `sync`). `remove` also resets test data. |
| Script structure (S1–S6, 2026-12-17) | One file; `check` standard library only; one shared routine for all writes with `--dry-run`; fixed write order; exit codes; Windows file-name rules marked in the code. Details in §5. | Simple to run and to test; the same logic behind every command. |
| chatlib's own tests (C7, 2026-12-17) | pytest | Standard and readable on GitHub; the P2 scripts stay as they are. |
| `check` details found while building M1 (N1–N8, approved 2026-12-17) | **N1** A missing library folder or database stops `check` (M3's `init` will need to accept "no library yet"). **N2** A tested release whose source copy or venv is missing isn't offered as a switch: the missing steps are listed, and Q2 applies meanwhile. **N3** `--set-active` only switches to a release whose app version is the installed one. **N4** `last_check.date` is the last lookup *attempt*: at most one a day, also when GitHub isn't reached (`--online` looks again); a newer release already seen is noted on every run, also offline. **N5** Unknown keys in chatlib's JSON files stop `check`; a UTF-8 BOM is accepted. **N6** TagStudio installed in the venv but not editable: a warning only. **N7** Without a library, `check` stops while the app differs from `active`, even with a fallback recorded (it can only be confirmed against a library). **N8** `compat.json` keeps the 3 planned runs; the 2026-12-17 re-runs are recorded in research §8 only. | A stop is safer than a wrong OK; these fill gaps the design left open. |
| Names, links and file names (M2, 2026-12-23) | Names and titles are one clean line (no spaces around them, no control characters); accented letters are stored in one form (NFC). Tag names are compared as TagStudio's search does: upper/lower case and `_` against a space don't matter. Tags that share a name must *all* have a disambiguation. Parent loops, TagStudio's built-in tag names (Favorite, Archived, Meta Tags), links that aren't `http(s)://`, and a `file` outside `chats/` are refused. | TagStudio can't tell such names apart, a `.url` file opens whatever it holds, and chatlib deletes files by the `file` key. |
| While TagStudio is open (M3, 2026-12-23) | chatlib still writes, but then says to *reopen the library* in TagStudio (replaces II4's "refresh"), or only to select the chat again if nothing but a chat's tags or fields changed (2026-12-24, found by the user). It recognises an open library by the database's `-wal` file; when TagStudio is closed it says nothing. | Tested: a sync (Ctrl+R) doesn't show new tags, and after chatlib added files it silently skips other new files until the library is reopened (research §11). |
| Cut-off writes (M3–M4, 2026-12-23) | Before a write, `.chatlib/unfinished.json` records it; the next command that writes finishes it first. Once a write has started, it runs to its end and asks nothing more: what was changed in TagStudio meanwhile is left as it is, and the next `sync` asks about it. `chat.json` or `tags.json` edited meanwhile, or after the crash: the edited version stays. | Otherwise a half-done write would look like an edit made in TagStudio (W1). A question always means that nothing was changed yet. |
| Three-way comparison (M4, 2026-12-23) | `.chatlib/last-sync.json` keeps what chatlib last wrote into TagStudio. A write compares it with the files and with TagStudio: only the files changed → applied without asking; TagStudio changed → W1. Brings the "last-sync copy" of AI-NOTES L1 forward. | Without it chatlib couldn't tell an edit in `tags.json` from one in TagStudio, and every hand edit would need `--overwrite`, which would also wipe out real edits. Missing or broken: everything that differs is asked about. |
| W1 in practice (M4, 2026-12-23) | `sync` asks about every change made outside chatlib; other commands only about what they'd overwrite themselves, and mention the rest. "Overwrite" needs the code the report prints (`--overwrite 3f9c`), which stands for exactly the changes shown and works only until the next write. `--overwrite all` (2026-12-27, wanted by the user) needs no code and lists afterwards what it overwrote; it never deletes chats that are missing in `chat.json`. Right before its first change chatlib looks whether TagStudio saved anything since (SQLite's `data_version`), and if so compares again. A file or an entry that is missing alone is made again without asking. Also asked about: a chat whose file *and* entry are gone, a `.url` file with another link, or renamed or moved outside chatlib (found by its link, wherever it is in the library), a chat deleted from `chat.json` by hand. | An option used out of habit can't overwrite an edit nobody saw (like X2). After restoring an old backup, `sync` can't delete newer chats by itself. |
| Tags deleted from `tags.json` (M4, 2026-12-23) | Stay in TagStudio; chatlib only takes them off the chats whose `chat.json` entry lost them. | Deleting a tag in TagStudio can't be undone and may touch files chatlib doesn't know (C4). |
| Rebuilt libraries (M4, 2026-12-23) | Which TagStudio tag is which: number and name together; then the name alone (F2); the number alone only if most numbers are still there and most of these fit their names. If it isn't clear, the question gives both explanations and never recommends overwriting. | In a rebuilt library the numbers start again at 1000 and may belong to the user's own tags. |
| Lost or deleted lists (M4, 2026-12-24) | `init` makes a lost `chat.json` or `tags.json` again as it was after the last write (from `last-sync.json`); if only backups are left, it points to `restore`. A chat deleted from `chat.json` by hand gets its tags and fields back when it's added again. | An empty list would look as if every chat had been deleted. |
| Backups (M3, 2026-12-23) | One zip per write, `.chatlib/backups/<UTC time>_<command>.zip` (database, `chat.json`, `tags.json`), instead of a folder; the database copy is tested for damage first. Still never deleted; `check` notes when they pass 1 GB. A backup made just before a `sync` has the files with the edits by hand already; `restore --without-edits` undoes these, too. | Five times smaller: 0.75 MB instead of 3.9 MB with 4,000 chats. |
| File dates (M3, 2026-12-23) | Every `.url` file gets its own modified time. | TagStudio recognises renamed files by size and time only, and could otherwise hand one chat's tags to another chat's file (tested). |
| File name column (M3, 2026-12-23) | After a rename chatlib also sets the entry's `filename` and `suffix`, through TagStudio's `Entry` class. | TagStudio forgets them, so sorting by file name would use the old name for good. The only write that isn't one of TagStudio's own functions (A3). |
| Same short id (M2, 2026-12-23) | The file name gets 12, 16, … characters of the id instead of 8 only if another chat's file has that name already. When `file` is wrong, the link inside the `.url` file decides between several files with the same short id (refines G1). | Other platforms may have ids that start alike. |

### Alternatives considered and rejected

| Choice | Rejected options | Why rejected |
| --- | --- | --- |
| Organizing chats | Claude Projects as folders | A chat fits in only one Project, Projects can't be nested, and Project memory is separate by default. |
| Tags | Tags in chat titles (`[VintageStory][Code] KeyLock fork`), CamelCase names, `[VS]` | Replaced by TagStudio tags. `[VS]` clashed with Visual Studio / VS Code. |
| Attribute-value in titles | `[Game:VintageStory]` style | Too much in titles. Attribute-value may live in `chat.json` fields / TagStudio instead. |
| Writing tags | **A1** manual tagging in TagStudio | Too slow at hundreds/thousands; tags would live in two places. |
| Writing tags | **A2** writing TagStudio's SQLite database directly | Breaks whenever the schema changes; A3 follows TagStudio's own code instead. |
| `.url` names | **B2** id only (`04444444.url`) | Unreadable in TagStudio's grid, which shows file names. |
| `.url` names | **B3** title + id, never renamed | Names go out of date; the script can rename safely instead. |
| Renaming | Relying on TagStudio's auto-relink | Fragile for same-size `.url` files (tested). |
| File type | `.md` notes per chat | Open in an editor, not the browser. |
| Filling `chat.json` | Only by bulk import (claude.ai data export, browser export of the sidebar) | Chats can add themselves one by one. Built in M5 as an addition, as `import`. |
| Chat list | Mirror in a Claude artifact/doc | Would go out of date. |
| Version safety | A separate skill | A `check` command in the script is simpler and always runs. |
| Version safety | Detecting changes by the database file's modified time | Doesn't show a format change; the version number stored in the database does, and can be read offline. |
| Version safety | Trusting TagStudio's own version guard | It accepts newer-minor libraries and silently migrates older ones (tested). |
| Source copy | TagStudio's main branch (`TagStudio-main`) | Must match the installed release exactly. |
| Qt dependency | Only Qt, or only the stand-in | "Both" keeps TagStudio's code unchanged when possible and still runs without Qt. |
| GUI while writing | Refusing to write while TagStudio is open | User's choice: a reminder is enough. |
| Title format | `Main topic - subtopics` | Brackets stand out more and search more exactly. |
| Lock and backups | Inside `.TagStudio\` | Lost when `.TagStudio\` is deleted to rebuild a library; tied to TagStudio's own folder layout. |
| `last_check` | In `settings.json`, written every run (C6-c) or only on a new release (C6-b) | The tracked file would change constantly, or there'd be no date for the once-a-day online lookup. |
| Python environments | One shared `.venv\` with the new source swapped in for `test` (Q3-a); pointing Python at the source folder without installing it | Shared packages: a fallback would run old code on new packages. TagStudio reads its own version from install metadata (P2-3). |
| Failed re-test | No fallback at all (Q2-c) | Blocks all writes even when the database is unchanged. |
| Folder layout | Big rearrangement, e.g. all local folders under one `local\` | Would change paths across most docs for little gain. |

## 5. Files, scripts and skills

| Name | Type | Purpose | Status |
| --- | --- | --- | --- |
| `AI-NOTES.md` | file | Hub: goal, decisions (short), state, open questions, next steps | Active |
| `docs/design.md` (this file) | file | Full decisions, alternatives, file specs, history | Active |
| `docs/tagstudio-research.md` | file | TagStudio facts, P2 results, `check` base, Windows setup | Active (raw material for the TagStudio guide) |
| `tests/p2_test.py` to `tests/p2_test4.py` | scripts | Examples of every TagStudio call; re-test after TagStudio updates. Build their own scratch libraries in `tests/scratch/p2/`, never touch a real one. | 36 + 8 on Windows (real Qt and stand-in) and Linux (stand-in); `p2_test3.py` (the calls chatlib added in M3) 21 and `p2_test4.py` (chatlib itself) 15 on Windows, both ways: 80 in all |
| `tests/test_*.py`, `tests/helpers.py`, `tests/conftest.py`, `pytest.ini` | tests | `chatlib.py`'s own pytest tests (C7): fake app, source copy, venv and library in `tests/scratch/<test file>/` (marker-file rule), GitHub faked. `test_chatlib.py`: `check`; `test_catalog.py`: chat.json, tags.json, file names, `init`; `test_tagstudio.py`: the layer that calls TagStudio's real code, on scratch libraries; `test_safety.py`: lock, backups, `.url` files, starting again in the venv; `test_sync.py`, `test_conflicts.py`: the write routine and W1; `test_files.py`: files renamed, moved or mixed up; `test_tag_numbers.py`: which tag is which; `test_meanwhile.py`: edits made while chatlib works; `test_crash.py`: a process killed before every step of a write; `test_random.py`: random edits on both sides and in Explorer against a small independent model; `test_commands.py`: every command as it's typed; `test_release.py`: the `test` command. pytest-xdist spreads them over several processes. `pytest.ini` collects only `test_*.py`, so the P2 scripts stay standalone; `conftest.py` locks `tests/scratch/`, so two runs can't clash. | All pass; the number is in [../experiment/report.md](../experiment/report.md) |
| `tagstudio-src\<tag>\` | folder | Offline TagStudio source per release (local; not in the repo, see README) | `v9.7.0-pr1` present |
| `chat.json` | file | Master list: one entry per chat | Format 1; made by `init` (M2) |
| `tags.json` | file | Tag registry: names, aliases, shortened names, parents, disambiguation, categories; kept in step with TagStudio | Format 1; made by `init` (M2) |
| `tag-conventions.md` | file | Human rules: how to pick tags, title format. No tag list. | To write |
| `compat.json` | file | Tested TagStudio releases (app, DB, source dir, result, runs); no personal paths, tracked in the repo | Created (M1): v9.7.0-pr1, 3 runs |
| `settings.json` | file | This computer's setup: library folder (the experiment's stand-in until go-live), fake library, TagStudio install, source root, venv root, active release. Tracked, plus `settings.example.json` (G3) | Created (M1), both |
| `state.json` | file | This computer's state: last release lookup, fallback confirmation (C6-a). Git-ignored | Layout set in M1 ("File formats" below); written by `check` |
| `chats/*.url` | generated | One shortcut per chat | Made by script |
| `.TagStudio/` | generated | TagStudio's database, backups, settings, `.ts_ignore` (emptied by the user in his own libraries; `init` adds `.chatlib`; libraries made by `init` keep TagStudio's default list) | Made by TagStudio |
| `.chatlib/` | generated | chatlib's lock file and backups, in each library; listed in `.ts_ignore` | Made by `init` (M2) |
| `chatlib.py` | script | Commands: `init`, `add`, `import`, `tag`, `untag`, `rename`, `field`, `remove`, `newtag`, `sync`, `restore`, `check`, `test` | All commands (M1–M7) |
| `.venvs/<release>/` | folder | One Python environment per TagStudio release (Q3-b); git-ignored | `v9.7.0-pr1` built (M1, 2026-12-17); `.venv/` deleted |
| `dev-libraries/` | folder | Fake libraries for development and manual tests: `dev-1/` (used by `--dev`), `dev-2/`, … (R1, R6); git-ignored | `dev-1/` made in M3 |
| `rename-chat` | skill | Retitles the current chat as `[Main topic] session subtopics` | To make; kept in the repo (`skills/`) to show the whole workflow |
| `tag-chat` | skill | Runs `check`, then adds/tags the current chat via `chatlib.py` | To make (replaces `tag-chats`); kept in the repo (`skills/`) |
| `tag-chats` | skill (old) | Title-tag version, proposed 2026-12-11 (local Claude setup, not in the repo) | Outdated; review/replace. Delete `chat-tags` too if it was saved. |
| "Chat tags legend" doc | Claude doc | Private Claude doc (not public) | Outdated; retire or cut to conventions |
| TagStudio guide | file | How to use TagStudio to its full potential | To write (from `tagstudio-research.md`) |
| Claude memory "chat-tags" | memory | Short pointer to this system (local Claude setup, not in the repo) | Update when decisions are final |

Library files (`chat.json`, `tags.json`, `tag-conventions.md`, `chats/`, `.TagStudio/`, `.chatlib/`) live in the user's library folder, not in this repo. The repo will ship only examples of them. `compat.json`, `settings.json` and `state.json` live next to `chatlib.py` (G3, C6-a).

Possible later: bundle the skills into one plugin.

### Details: what each one contains and how it's used

**`chat.json`: master list of chats**
- Contents: one entry per chat (format: "File formats" below). Required: `id`, `platform`, `title`, `url`, `tags`. Optional: a free-form `fields` object (language, date, notes, anything useful).
- Written by: `chatlib.py`. May be edited by hand, too: every command checks it first, and `sync` carries the edits over.
- Used by: `sync` to create `.url` files and apply tags; searches outside TagStudio.
- Starts as an empty list (`chatlib.py init`).

**`tags.json`: tag registry**
- Contents: one entry per tag, mirroring TagStudio's tag model: `name`, `shorthand` (UI: "shortened name"), `aliases`, `parents`, `disambiguation` (one parent or none), `category` (later maybe color, hidden).
- Used by: `chatlib.py` to create missing tags in TagStudio with the right parents and aliases, and to reject unknown tags (typos). New tags are added with `newtag` (C1), only after the user agrees.
- **D2 (settled, F2, 2026-12-15):** TagStudio tag names aren't unique (two `Mods` tags can exist), so each entry stores both the readable `name` + disambiguating parent and TagStudio's tag id `ts_id`. The script uses `ts_id`; if ids no longer match (library rebuilt), it re-finds tags by name + parent and rewrites the ids.
- **Master (F1, 2026-12-15):** `tags.json`. In 1.0, tag edits made in TagStudio's window are not read back, but every command that writes first compares TagStudio with `last-sync.json` and our files (F1b), so nothing is overwritten silently. `check` doesn't look at tags: it can say OK while `sync` would stop. **W1 (2026-12-15), two levels:**
  - A write that would overwrite a difference (tag renamed, aliases/parents changed or tag deleted in TagStudio; chat tagged/untagged there) **stops before writing**, shows both sides, and offers: **keep TagStudio's** (the report prints the command, or what to write in `tags.json`), **overwrite** (recommended only if the user doesn't know the change, and never for renamed tags or deleted chats), or do nothing.
  - Harmless differences (a tag that exists only in TagStudio) print a short note and the write goes on.
  - Tags chatlib doesn't manage (TagStudio's Favorite and Archived, any tag not in `tags.json`) are never removed from chats, only noted: W1 covers `tags.json` tags only (C4, 2026-12-17).
  - The script runs non-interactively when Claude starts it, so "stop" = exit code 4 with a report; the choice is passed on the re-run with `--overwrite <code>`. Reading them back: later (AI-NOTES L1).

**`tag-conventions.md`: rules for humans and Claude**
- Contents: how to choose tags (broadest first, how many, when to add a new tag, checking a new name doesn't clash, when to use disambiguation), the title format, examples.
- No tag list: that lives in `tags.json`, so the two can't disagree.
- Read by: both skills before suggesting titles or tags.

**`compat.json`: version safety**
- Contents: list of tested releases (release tag, app version, DB version, source folder name, result, test runs). No paths of this computer, so it is tracked in the repo and shipped with a release. Format: "File formats" below; `check` logic in research §9.
- Used by: `chatlib.py check`. Written by `chatlib.py test` (K3b, M6): a release is added only after all P2 test scripts pass with it. Two tested releases can't share one app version, and every run must be `N/N` with N > 0 (M1 review X3, X8).

**`settings.json`: this computer's setup (G3, 2026-12-15)**
- Contents: library folder, fake library for development, TagStudio install folder, source root, venv root, active release; `library_dir` and `dev_library_dir` may be `null`. Relative paths count from `chatlib.py`'s folder. Edited by hand; chatlib writes it only through `check --set-active`, and `init` if it's missing. Next to `chatlib.py`, tracked in the repo together with `settings.example.json` (a template with placeholder paths for other users, L2). `last_check` lives in `state.json` (C6-a).
- `--library <folder>` overrides the library for one run; `--dev` uses the fake library instead (R2). No environment variables.

**`state.json`: this computer's state (C6-a, 2026-12-17)**
- Contents: `last_check` (date, whether GitHub could be reached, newest release seen) and the fallback confirmation (Q2-a). Layout: "File formats" below.
- Next to `chatlib.py`, git-ignored, written by `check`. Keeps the tracked `settings.json` from changing on every run.

**`.chatlib/`: chatlib's folder in each library (2026-12-17)**
- Lock file (one write at a time, S4; an operating-system lock, so a crash frees it) and `backups/<UTC time>_<command>.zip`: the database (SQLite's backup method, as TagStudio's own backup uses), `chat.json`, `tags.json` and `last-sync.json`, made before each write. Nothing is deleted until AI-NOTES L4 is settled (C5i). Also `last-sync.json`, `unfinished.json` while a write is running, `differences.txt` (the full list, when a question has more than 30 differences) and `tmp/` for temp files, emptied by every command. Everything else in the folder is left alone.
- `init` adds `.chatlib` to `.TagStudio/.ts_ignore`, because TagStudio by itself skips only `.TagStudio/` and a few system folders; `check` warns if the line is missing. TagStudio's database upgrades never empty `.ts_ignore` (checked in its source).

**`chats/*.url`: one shortcut per chat**
- Contents: a standard Windows internet shortcut: `[InternetShortcut]` + `URL=<chat url>`, CRLF line endings.
- Name: title + `__` + first 8 characters of the id, e.g. `[Vintage Story] KeyLock fork cleanup__04444444.url`. Characters Windows doesn't allow in file names (`\ / : * ? " < > |`) are replaced with `_`, and the title part is capped at about 120 characters (S6). Brackets are fine (tested).
- Made, renamed and removed by the commands that write (`add`, `import`, `rename`, `remove`, `sync`), directly in `chats/`. Files the user puts into folders below `chats/` stay his; only a chat's own file that was moved there is asked about.

**`chatlib.py`: the command-line script (Python 3.14, Windows 10 or 11; tested on 11)**
- `init`: create `chats/`, `chat.json` and `tags.json` (empty, or as they were after the last write if they got lost), and `.chatlib/` with its `.ts_ignore` line in the library if missing (never overwrites anything), and `settings.json` if missing. The line is added before `.chatlib/` exists, because TagStudio keeps files it has indexed once. Refuses a folder that holds other files and is neither a TagStudio library nor a chatlib folder. TagStudio's own ignore list (`*.json` and a few more) stays as it is. If the folder has no TagStudio library yet, create one through TagStudio's own code (used for the dev libraries).
- `add LINK TITLE [--tag …] [--field NAME=TEXT …]`: add a chat. The id and the platform come from the link when they're certain (a UUID, or a random-looking end of at least 16 characters; a known web address), otherwise `--id` / `--platform`. The same chat again does nothing; with other details it stops.
- `import FILE`: many chats, all or none: a CSV table (columns `url`, `title`, optional `id`, `platform`, `tags` separated by `;`; `link`, `name` and `tag` are read as `url`, `title` and `tags`; every other column becomes a field; Excel's encodings and separators are recognised), a list like `chat.json`, or `conversations.json` from Claude's data export (built after public descriptions, never tried with a real one). Chats in the list already stay as they are.
- `tag` / `untag CHAT TAG…`: change a chat's tags in `chat.json` and TagStudio. Tags may be named by their shortened name or an alias if only one fits.
- `rename CHAT TITLE`: change a chat's title, rename its `.url` file and update the TagStudio entry so tags are kept.
- `field CHAT NAME=TEXT… [--remove NAME…]`: set or remove a chat's fields (C2).
- `remove CHAT`: take a chat out of `chat.json`, delete its `.url` file and its TagStudio entry; stops (W1) if the entry has tags or fields added in TagStudio (C3). Also resets test data.
- `newtag NAME […]`: add a tag to `tags.json` (name, shorthand, aliases, parents, disambiguation, category) and create it in TagStudio (C1). A tag with a disambiguation also gets the name as it's shown as an alias (`Mods (VS)`), because TagStudio's search doesn't know the shown name; `sync` notes tags that lack it. If TagStudio already has a tag of that name, `newtag` takes it over and asks if its other properties differ. `edittag` / `deltag` later; until then: edit `tags.json` by hand, then `sync`.
- `restore [BACKUP] [--without-edits]`: list the backups, or put back the database, `chat.json`, `tags.json` and `last-sync.json` from one (added in M5); with the option, both files as they were before the edits by hand they had already. Checks the backup first, backs up the present state, needs TagStudio closed. `sync` then compares the `.url` files.
- CHAT is an id, its first characters (4 or more), the link, the file name or the exact title; more than one match stops. Every command that changes chats or tags has `--dry-run` and `--overwrite CODE` (or `all`); `init`, `restore`, `check` and `test` don't.
- `sync`: make TagStudio and the `.url` files match `chat.json` and `tags.json` (create, rename, retag; remove only after asking). Also how tags are edited by hand in 1.0: change `tags.json` (and the tag's name in `chat.json`), then `sync`.
- `check`: compare app, source and library versions (research §9); stop on mismatch. After a TagStudio update it offers to switch `active` (K2a, below). Plain Python, standard library only: no AI needed; a skill only runs it and passes on its report. Also confirms `.venvs/<active>/` has the active source installed (pip's install record), warns if `.ts_ignore` lacks `.chatlib`, handles a failed re-test (Q2), and looks online for new releases at most once a day.
  - Order (M1): chatlib's files valid → app version (dist-info folder name) → [`--set-active`] → `active` is tested → its source copy (version, `DB_VERSION`, fingerprint) → its venv (`direct_url.json` points at that source) → library database version, read-only (research §9: `immutable` only for a closed WAL library; SQLite may update the `-shm` index while a `-wal` exists) → `.chatlib` in `.ts_ignore` (warning only) → `chat.json` and `tags.json` are valid (M2) → a cut-off write (warning), backups over 1 GB (note) → rules (research §9, K2a, Q2) → GitHub release lookup (5 s timeout). It reports every line as OK / WARN / NOTE / SKIP / STOP; any STOP means exit 3. `state.json` is written only when something in it changed. A missing library stops it (N1); a venv whose TagStudio isn't editable only warns (N6); without a library it stops while the app differs from `active` (N7).
  - Flags (M1): `--dev` or `--library <folder>` (one or neither; without either, the library part is skipped while `library_dir` is empty), `--offline` (no lookup) or `--online` (look again even if done today), `--set-active <release>` (K2a), `--accept-fallback <app version>` (Q2; refused unless it names the installed app, so an update between two runs can't slip through, X2). Printed commands carry `chatlib.py`'s full path and `/` separators (X4), with paths in `"..."`, or in `'...'` when they hold `$` or a backtick, which PowerShell would expand inside `"..."` (tested through real PowerShell, 2026-12-21); a failed save of `settings.json` or `state.json` becomes a STOP or WARN line, never a crash (X7).
- `test [RELEASE]` (K3b, 2026-12-15; Q3-b, 2026-12-17; built in M6): the first setup, and the test before a TagStudio update. Takes the source copy that fits the installed app if no release is named. Builds `.venvs/<release>/` if missing (the 11 core packages at the versions that release's own `pyproject.toml` asks for, the source installed editable; a marker file tells its own unfinished environments, which it makes again, from hand-made ones, which it never deletes), then runs the four `p2_test*.py` scripts twice in it (real Qt, then stand-in), and only if everything passes adds or updates that release in `compat.json` → `tested` (with `runs`; runs on other systems stay). Any failure: writes nothing, shows the failures. `p2_test.py` to `p2_test3.py` test TagStudio's functions and stay standalone; `p2_test4.py` runs chatlib itself through a chat's whole life. After an update: `check` stops → get the source copy → `test` → `check --set-active` (K2a).
- Every write command (S4, as built in M4): `check` → lock → finish a cut-off write → compare; ask if needed (exit 4) → disk space, backup; compare again if TagStudio saved something meanwhile → `unfinished.json` → `.url` files → TagStudio, through its own Python code (A3) → compare again with a freshly opened library: nothing may be left to do → JSON files (temp file, then swapped in) → `last-sync.json` → remove `unfinished.json` → unlock → reminder to reopen the library if TagStudio has it open. A write is stored as data (last sync, target, chats concerned, changes agreed to, tags made so far, where moved files were), so finishing a cut-off one is simply running the same write again.
- Structure (S1–S3, S5, 2026-12-17): one file; its functions are importable, so tests call them directly, and the command line is a thin layer on top. `check` uses only the standard library; TagStudio is loaded only after `check` passes, in the active release's venv (`chatlib.py` starts under any Python 3.14 and restarts itself there). One shared routine does all TagStudio work: it compares the JSON files with TagStudio (by `ts_id`) and with the files on disk, lists the actions and W1 conflicts, then applies them. `sync` runs it on everything, the other commands on one chat; `--dry-run` prints the actions without writing. Exit codes: 0 OK, 1 error, 2 bad command, 3 `check` stopped, 4 W1 conflict, 5 locked.
- File names (S6): characters Windows forbids become `_`, and the title part is capped at about 120 characters; the code marks these rules with a `# Windows:` comment. Since 2026-12-21 that marker goes on all code that only works, or was only tested, on Windows, and `# PowerShell:` on printed commands that PowerShell could misread; nothing so far needs Windows 11 rather than 10.
- Starting point: the import block (Qt "both"), import order and calls in `p2_test.py`.

**`rename-chat` skill**
- Trigger: "rename this chat" and similar.
- Does: reads `tag-conventions.md`, suggests `[Main topic] session subtopics` from what the chat covered, renames it with the conversation-rename tool after the user approves.
- If the chat is already in `chat.json`, also runs `chatlib.py rename` so the file and entry follow.

**`tag-chat` skill**
- Trigger: "tag this chat", "add this chat to the list" and similar.
- Does: reads `tag-conventions.md` and `tags.json`, suggests tags (and fields), waits for the user's OK, then runs `chatlib.py check` and `add` / `tag` on the user's computer (or gives the command).
- New tag needed: suggests it, checks for clashes, adds it to `tags.json` only after the user agrees.

**TagStudio guide**
- Contents: how to use TagStudio fully: tags, parent tags, aliases, shortened names, categories, hidden tags, disambiguation, fields, search syntax, attribute-value tricks. Source: `tagstudio-research.md`.

### File formats (format 1, approved 2026-12-15)

Common to all of them (`state.json` too): UTF-8, 2-space indent. `chatlib.py` writes them through a uniquely named temp file in the same folder, then swaps it in, so a crash can't leave half a file (inside a library the temp file is in `.chatlib/tmp/`, which TagStudio doesn't scan). `settings.json`, `chat.json` and `tags.json` may also be edited by hand; `sync` then brings TagStudio in line. A key repeated in one object stops `check` (X8). In `chat.json` and `tags.json`, keys marked "no" or "set by script" below may be missing; chatlib always writes them all, in the layout shown here (one line per tag). Each starts with `"format": 1` (F4): the layout version of *our* file, independent of TagStudio's DB version. A newer layout = higher number; `chatlib.py` converts (after a backup) or stops with a clear message.

**Tag references (F3).** Everywhere a tag is named (`chat.json` → `tags`, `tags.json` → `parents`, `disambiguation`), its **display form** is used, the way TagStudio shows it: `name`, or `name (X)` when the tag has a disambiguating parent, where X is that parent's shorthand, or its name if it has none (checked in `tag_cache.py`). Display forms must be unique in `tags.json`; the script refuses a file where two tags show the same. **J1 (2026-12-15):** so tags that share a name (two `Mods`) must each have a `disambiguation` (`Mods (VS)`, `Mods (Minecraft)`), and the script enforces it. Unique names don't need one.

`chat.json`:

```json
{
  "format": 1,
  "chats": [
    {
      "id": "04444444-4444-4444-4444-444444444444",
      "platform": "Claude",
      "title": "[Vintage Story] KeyLock fork cleanup",
      "url": "https://claude.ai/chat/04444444-4444-4444-4444-444444444444",
      "file": "chats/[Vintage Story] KeyLock fork cleanup__04444444.url",
      "tags": ["Vintage Story", "Code", "Mods (VS)"],
      "fields": { "Language": "C#", "Date": "2026-12-08" }
    }
  ]
}
```

| Key | Req. | Meaning |
| --- | --- | --- |
| `id` | yes | The platform's chat id; unique in the file. First 8 characters go into the file name. |
| `platform` | yes | `Claude`, `Perplexity`, `Character.AI`, … |
| `title` | yes | `[Main topic] session subtopics` |
| `url` | yes | Link opened by the `.url` file |
| `file` | set by script | Current path of the `.url` file, relative to the library, `/` separators. Lets `sync` / `rename` find the old file after a title change. If the file isn't there, the script looks for the chat's short id in the names and for its link inside the files. One match: used, and a file renamed or moved by the user is asked about. None: the file is made again, or asked about if the TagStudio entry is gone too. Several: stop (G1). A wrong value here does no harm: chatlib goes by where it put the file itself. |
| `tags` | yes (may be `[]`) | Display forms; each must exist in `tags.json` |
| `fields` | no | Free-form `"Name": "text"` pairs; written to TagStudio as text fields (searchable with `field:`) |

`tags.json`:

```json
{
  "format": 1,
  "tags": [
    { "name": "Vintage Story", "shorthand": "VS", "aliases": [], "parents": [], "disambiguation": null, "category": true, "ts_id": 1000 },
    { "name": "RiftLauncher", "shorthand": null, "aliases": ["Rift"], "parents": ["Vintage Story"], "disambiguation": null, "category": false, "ts_id": 1003 },
    { "name": "Mods", "shorthand": null, "aliases": ["Mods (VS)"], "parents": ["Vintage Story"], "disambiguation": "Vintage Story", "category": false, "ts_id": 1004 },
    { "name": "Code", "shorthand": null, "aliases": [], "parents": [], "disambiguation": null, "category": false, "ts_id": 1005 }
  ]
}
```

The third tag's display form is `Mods (VS)`.

| Key | Req. | Meaning (TagStudio name) |
| --- | --- | --- |
| `name` | yes | Tag name (`name`) |
| `shorthand` | no | Shortened name (`shorthand`) |
| `aliases` | no | Other names search also matches (`aliases`) |
| `parents` | no | Parent tags, by display form (`parent_tags`) |
| `disambiguation` | no | One of `parents`, shown in brackets (`disambiguation_id`) |
| `category` | no | Shown as a category in TagStudio's preview panel (`is_category`) |
| `ts_id` | set by script | TagStudio's tag id (F2). `null` until the script creates the tag. If it no longer matches, the script re-finds the tag by name + disambiguation and rewrites it. |

Not in format 1: colour, icon, hidden, category exclusions. Planned after 1.0 (AI-NOTES L3, H3); until then they're set in TagStudio's window and the script ignores them (no F1b warning).

`compat.json`:

```json
{
  "format": 1,
  "tested": [
    {
      "release_tag": "v9.7.0-pr1",
      "app_version": "9.7.0rc1",
      "db_version": 502,
      "source_dir": "v9.7.0-pr1",
      "result": "ok",
      "runs": [
        { "os": "Windows 11", "date": "2026-12-24", "qt": "real", "p2": "80/80" },
        { "os": "Windows 11", "date": "2026-12-24", "qt": "stand-in", "p2": "80/80" },
        { "os": "Linux", "date": "2026-12-14", "qt": "stand-in", "p2": "44/44" }
      ],
      "fingerprint": "a1a23617318067a2b909751f57b757da"
    }
  ]
}
```

- Next to `chatlib.py`, tracked in the repo: no paths of this computer (G3).
- `runs`: the last test on each kind of system, with real Qt and with the stand-in; `p2` counts the checks of all P2 scripts (44 until M3, 80 since M6).
- `fingerprint` (X12, M6; may be missing): SHA-256, shortened, of the source files chatlib loads. `check` stops if the source copy isn't that code any more, e.g. a copy of the main branch with the same version number.
- `tested`: newest release first; a release is added only after the tests pass with it. Allows falling back to the last working one. `source_dir` is a folder name under `settings.json` → `source_root`.

`settings.json` (tracked; the repo also ships `settings.example.json` with placeholder paths):

```json
{
  "format": 1,
  "library_dir": null,
  "dev_library_dir": "dev-libraries/dev-1",
  "app_install_dir": "C:/Users/damor/AppData/Local/Programs/TagStudio",
  "source_root": "tagstudio-src",
  "venv_root": ".venvs",
  "active": "v9.7.0-pr1"
}
```

- Next to `chatlib.py`. Paths use `/` (Python accepts them on Windows; no `\\` escaping in JSON). Relative paths count from `chatlib.py`'s folder (R2). Every key is required (`null` where allowed); an unknown key stops `check` (most likely a typo); a UTF-8 BOM is accepted (N5).
- `venv_root` (added in M1): the folder with one venv per release, `<venv_root>/<release tag>/` (Q3-b).
- `library_dir`: since the experiment the stand-in library `experiment/AI Chats`; from go-live (step G) `C:/Users/damor/Desktop/Desktop Archive/AI Chats`. While it's `null`, write commands without `--dev` or `--library` refuse to run (R3).
- `dev_library_dir`: the fake library picked with `--dev` (R1, R2, R6). Other dev libraries (`dev-libraries/dev-2`, …) are reached with `--library`. Their names keep the `dev-` prefix because TagStudio's Open Recent menu shows only the folder's own name.
- `active`: release tag in use; must be in `compat.json` → `tested` (K1, 2026-12-15). **K2a (2026-12-15):** if the installed app differs from `active`, `check` stops and looks the new version up in `tested`:
  - Tested (and its source copy and venv ready): offers the switch; a re-run with `--set-active <release>` writes the new `active`, then the normal checks run again. `--set-active` refuses a release that isn't in `tested`, isn't the installed app's version, or lacks its source copy or venv (N3).
  - Not tested: lists the steps (get the source copy, run the P2 tests, add the release to `tested`), then offers the switch. Never switches to an untested version. A tested release whose source copy or venv is missing on this computer gets the missing steps instead, and Q2 applies meanwhile (N2).
  - Until the new version is tested, or if its test fails: Q2 (§4). Same library DB version → keep using `active` after a one-time confirmation (stored in `state.json`), with a warning on every run; DB version changed → writes blocked, manual way back printed.
  - The library DB version is still checked on its own rule (research §9).
- `last_check` lives in `state.json` (C6-a), so this tracked file changes only with real settings.
- `--library <folder>` overrides `library_dir` for one run (a relative folder counts from the current folder); `--dev` uses `dev_library_dir` instead. Not both.

`state.json` (git-ignored; written only by `check`, and only when something in it changed; layout set in M1):

```json
{
  "format": 1,
  "last_check": { "date": "2026-12-17", "online": true, "latest_release_seen": "v9.7.0-pr1" },
  "fallback": null
}
```

| Key | Meaning |
| --- | --- |
| `last_check` | The last GitHub release lookup, or `null` before the first one: `date` (local date it was tried; at most one lookup a day, `--online` looks again; N4), `online` (whether GitHub answered), `latest_release_seen` (newest release tag GitHub reported; kept when GitHub isn't reached). A newer release than the installed app is noted on every run, also offline. |
| `fallback` | `null`, or the user's one-time Q2 confirmation (`--accept-fallback <app version>`, refused unless it names the installed app): `app_version` (the untested app), `db_version` (the library database version), `release` (the release chatlib keeps using) and `date`. It applies only while the app, the library database version and `active` still match; it is removed when the installed app is the active release again or `--set-active` switches. |

A broken `state.json` stops `check` with a hint that it can be deleted: it holds nothing that can't be asked again.

Two more files, in each library's `.chatlib/` (M4). Nobody edits them; both start with `"format": 1`:

- `last-sync.json`: what chatlib last wrote into TagStudio, in TagStudio's own tag numbers: `tags` (`id`, `name`, `shorthand`, `aliases`, `parents`, `disambiguation`, `category`) and `chats` (`id`, `platform`, `title`, `url`, `file`, `tags`, `fields`). What was left different on purpose keeps its old values here, so `sync` goes on asking. If it's missing or broken, `chat.json` and `tags.json` take its place, so chatlib asks more often. It's in every backup.
- `unfinished.json`: only while a write is running. The whole write as data: `command`, `request` (the command line), `started`, `backup`, `before` (hashes of `chat.json` and `tags.json`, to notice later edits), `chats` and `tags` concerned, `named` (what exactly the command named), `approved` (changes the user agreed to overwrite), `made` (numbers of the tags made so far), `was_at` (where files were before this write moved them), `last` (the last sync) and `target` (both files as they should become).

### Build plan (approved 2026-12-17)

Each milestone starts with a short detailed plan for the user's OK and ends in one commit the user reviews. From M2 on this is replaced by an experiment (2026-12-23): Claude builds the rest alone, without asking or committing, on made-up data; rules in [../experiment/RULES.md](../experiment/RULES.md), every choice and its reasons in [../experiment/report.md](../experiment/report.md). Everything runs on `dev-libraries/` and `tests/scratch/` only.

| Step | Contents |
| --- | --- |
| M1 | Command skeleton; `settings.json`, `settings.example.json`, `state.json`, `compat.json`; `check`. `.venvs/v9.7.0-pr1/` built by hand first (replaces `.venv/`). **Done 2026-12-17**: 85 pytest tests pass; P2 44/44 with real Qt and with the stand-in in the new venv. Review fixes 2026-12-21 ([m1-review.md](m1-review.md)): 165 tests pass. |
| M2 | Loading, checking and saving `chat.json` / `tags.json` (display forms, J1, …); `init`, including `.chatlib/` and its `.ts_ignore` line. **Done 2026-12-23.** |
| M3 | TagStudio layer: Qt "both" import, restart into the active venv, lock, backups, `.url` files; `init` creating a TagStudio library when the folder has none (`dev-libraries/dev-1/`); P2 tests extended with the calls chatlib adds, their scratch folders moved to `tests/scratch/`. **Done 2026-12-23.** |
| M4 | Shared routine, W1, `sync`. **Done 2026-12-23.** |
| M5 | `add`, `import`, `tag`, `untag`, `rename`, `newtag`, `field`, `remove`, `restore`. **Done 2026-12-23.** |
| M6 | `test` building release venvs itself (Q3-b); Q2 (done in M1); `requirements.txt` now lists only the tools for chatlib's own tests. **Done 2026-12-23.** |
| M7 | README usage section, docs. **Done 2026-12-24**, with the core of M4 written anew after its reviews. |
| G | Go-live, each part with the user's OK (TS4): read-only `check` on the real library, set `library_dir`, `init` there. |

## 6. Limits, risks and safety

- **Back up before every write** (`.chatlib/backups/`: database, `chat.json`, `tags.json`; C5i). TagStudio is alpha (and the installed version is a pre-release).
- **Development and tests never use the real library**: only `dev-libraries/` and `tests/scratch/`; `library_dir` doesn't point to it until go-live (R1–R4, R6).
- **`check` before every write**, without importing TagStudio: exact match of app, source and library versions, or stop. The one exception (Q2): the library's database is unchanged and the user confirmed the fallback once for that app version; every run then warns.
- **Never open the real library with TagStudio code of another version**: it migrates the database (older) or writes with older code (newer minor). Tested.
- **Python 3.14** is required for the script (TagStudio's requirement). TagStudio's bundled Python can't be used for scripts.
- **Scripts can't rename chats on claude.ai** (no public way). Titles change only inside each chat, with the `rename-chat` skill (the user approves each rename).
- **Several sources of tags** (`chat.json`, `tags.json`, TagStudio, the old legend doc) can drift apart. Settled: `tags.json` / `chat.json` are the master (F1), and a write stops before overwriting a TagStudio edit (W1).
- **Tag names aren't unique in TagStudio**: the script looks tags up by `ts_id`, then by name + disambiguation (D2/F2), and requires a disambiguation on repeated names (J1).
- **Running on the user's computer** needs the chat linked through the Claude desktop app with the folder added, or Claude Code.
- **Test scripts** only delete their own scratch folders (marker file check), but should still be run from the project folder, not from the library.

## 7. TagStudio: summary (details in `tagstudio-research.md`)

- Open-source (GPL-3.0) file organizer built on tags. **Alpha.** Installed: **v9.7.0 Pre-Release 1** (app `9.7.0rc1`, DB version 502, Python 3.14).
- A folder opened as a **library** gets a `.TagStudio` folder with a SQLite database. Files aren't moved or copied. **Every entry is a file**, so each chat needs its own file.
- Tags: names (not unique), shortened names, aliases, multiple parents (searching a parent finds all descendants), one disambiguating parent, colours, category and hidden flags. No fields on tags.
- Fields on entries: Text and Datetime, from editable templates; searchable with `field:` (new in 9.7).
- Search: tags (default), `AND`/`OR`/`NOT`, parentheses, quotes, `field:`, `path:`, `filetype:`, `mediatype:`, `special: untagged`.
- Renamed or moved files can be **auto-relinked** at refresh (new in 9.7). It compares size and modified time, so it was unreliable for our same-size `.url` files until every file got its own time (M3).
- The database schema changes between releases; opening a library with newer code migrates it.
- No Claude skill, plugin or MCP server for TagStudio exists. Community tools: **tagstudier** (alpha CLI, can't add tags/fields), **tagstudio_db** (Rust library). Neither fits; we build our own.

### Attribute-value tags (user's idea, from a YouTube video about TagStudio)

Tag a thing, then tag the tag (photo → "years old" → tagged "42" and "adult"), and tags can carry default tags. Searching "years old" that has "42" finds only that photo, not every photo with "42" or "years old". TagStudio doesn't have this directly. Options now: fields, or value tags under an attribute tag; later: component tags (9.8). See research §6.

## 8. Open questions

- First tag set in TagStudio's format (old tags below are a starting point).
- Backups: how many to keep, what to include, where (after 1.0; AI-NOTES L4). Until then: C5i (§4).
- Which link forms other platforms have (`add` reads the usual ones; `--id` and `--platform` cover the rest).

## 9. Reference data

### Old title tags (starting point for the new tag set)

Vintage Story, RiftLauncher (child of Vintage Story), Minecraft, Cloud (VPS / Oracle Cloud), SaveEdit (game save editing), Lua, Code, CAI (Character.AI; implies roleplay, so Roleplay could be its parent), Roleplay, MediaTools (stickers, images, video, FFmpeg), Ireland, Personal.

### Example chats (for testing)

Test entries with real titles and made-up ids (also used in `p2_test.py`). The real ids are in the local `start context\` folder, not in the repo.

| Title | Id |
| --- | --- |
| KeyLock fork cleanup pass | 04444444-4444-4444-4444-444444444444 |
| RiftLauncher installation backup restore | 14444444-4444-4444-4444-444444444444 |
| Outbreak worldbuilding sheet review | 24444444-4444-4444-4444-444444444444 |
| Italian transcription and English translation | 34444444-4444-4444-4444-444444444444 |
| Organizing and labeling chats | 44444444-4444-4444-4444-444444444444 |

Chat URLs are `https://claude.ai/chat/<id>`.

## 10. History

From `start context\log.md`. Later history: git commits.

- **2026-12-11**: Chose tags over Claude Projects. Made the "Chat tags legend" doc and `tag-chats` skill (title tags). Looked at TagStudio.
- **2026-12-12**: Switched to a master list + TagStudio. Title tags dropped. Rewrote the context file as `tagstudio-context.md`.
- **2026-12-12 → 2026-12-14** (chat ID 2026-12-12 16:46, Claude app): P1 researched TagStudio v9.7.0-pr1 → `tagstudio-research.md`. P2 ran TagStudio's own core functions on a scratch library (44/44 in Claude's Linux workspace). Decided II1–II6 and D1–D3. User made the offline source copy `tagstudio-src\v9.7.0-pr1\` and emptied `.ts_ignore` in all libraries.
- **2026-12-14** (Claude Code): moved to `AI-NOTES.md` as hub + `docs/` + `tests/`, git repo meant to be public (GPL-3.0; README, requirements, made-up test ids). `start context\` kept read-only and local as the original snapshot.
- **2026-12-15** (Claude Code): Windows `.venv\` set up; P2 tests 44/44 on Windows with real Qt and with the stand-in. Decided F1–F4, W1, H1, J1, G1, G3, K1, K2a, K3b; file formats approved (format 1, §5).
- **2026-12-17** (Claude Code, session 3): `chatlib.py` plan approved: extra commands (C1–C3), unmanaged tags (C4), pytest (C7); fake libraries for development (R1–R4, R6); `.chatlib/` folder and interim backups (S4, C5, C5i); `state.json` (C6-a); one venv per release (Q3-b, R5); failed re-test handling (Q2); structure S1–S6; build plan M1–M7 + go-live G (§5); index at the top (§0, R7).
- **2026-12-17** (Claude Code, session 4): M1 built: `.venvs\v9.7.0-pr1\` (P2 44/44 with real Qt and with the stand-in; `.venv\` deleted), `settings.json` with `venv_root`, `settings.example.json`, `compat.json`, the `state.json` layout, `chatlib.py check` and its pytest suite. Found: a plain read-only SQLite open leaves `-wal` / `-shm` files in a closed library, so `check` opens it as immutable then (research §9).
- **2026-12-18 → 2026-12-21** (Claude Code, sessions 5–6): multi-agent review of M1 ([m1-review.md](m1-review.md)); fixes X1–X8, X10, X11 applied (rollback-journal and network-path reads, `--accept-fallback <app version>`, safe writes, stricter input, PowerShell-safe quoting, `# Windows:` / `# PowerShell:` marks, 165 tests); X9 rejected, X12 deferred to M6.

- **2026-12-23** (Claude Code, session 7): experiment: Claude built M2–M7 alone (rules, every choice, mistakes: [../experiment/](../experiment/RULES.md)): `chat.json` / `tags.json`, the TagStudio layer, the three-way comparison with `last-sync.json`, all commands plus `import` and `restore`, `test`, X12. Found on the way: TagStudio's window needs the library reopened, not refreshed (changes II4); 146 facts about TagStudio (research §11).
- **2026-12-24** (Claude Code, session 8): experiment, second part: the write routine written anew after two reviews (files recognised by their link anywhere in the library, tags by number and name together, edits made meanwhile are never overwritten, a cut-off write always gets finished), lost lists made again, `restore --without-edits`; reviewed again; documents corrected after a review of their own.

### Ideas for later

- **After 1.0 (planned, AI-NOTES L1–L4):** edit tags and tag chats in TagStudio's window too, with `sync` reading the changes back (F1, F1a), including tags chatlib doesn't manage yet (C4); a public release anyone can download and install, where the library works without this repo (L2); tag colour, icon and hidden flag in `tags.json` (L3); backups (L4).
- Sync the list from a personal Oracle Cloud (OCI) server.
- Extend the system beyond chats to other things.
- Bundle the skills into one plugin if they grow.
- Replace `.url` files with TagStudio's native URL entries (planned 9.8) and A3 with its official CLI (planned 9.9).
