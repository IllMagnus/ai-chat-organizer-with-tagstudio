# Chat organization with TagStudio: design

Full design: decisions with reasons, rejected alternatives, file specs. Copied from `start context\tagstudio-context.md` (2026-12-14), the original snapshot. That folder stays local, not in the public repo: it holds the real chat ids.
Read together with:
- `../AI-NOTES.md`: the hub: current state, open questions, next steps. Start there.
- `tagstudio-research.md`: technical facts about TagStudio, P2 test results, the agreed `check` / `compat.json` base, Windows setup steps
- `../tests/p2_test.py`, `../tests/p2_test2.py`: working examples of every TagStudio call the script needs; also the re-test for TagStudio updates

Where older material (including `start context\`, the "Chat tags legend" doc and the old `tag-chats` skill) disagrees with `AI-NOTES.md` or this file, those win.

## 1. Goal

Organize all AI chats (Claude, Perplexity, Character.AI, others), scaling to hundreds or thousands, with tags instead of folders, using **TagStudio**. Later the same system may cover other things too.

## 2. How it will work

```
AI Chats/                     ← TagStudio library (opened in TagStudio)
├─ .TagStudio/                ← TagStudio's database, backups, settings, .ts_ignore (made by TagStudio)
├─ chat.json                  ← master list of chats
├─ tags.json                  ← tag registry
├─ compat.json                ← tested TagStudio versions (see research §9)
├─ tag-conventions.md         ← human rules for picking tags and titles
├─ chatlib.py                 ← the script
└─ chats/
   ├─ [Vintage Story] KeyLock fork cleanup__04444444.url
   └─ ...
```

1. In a chat, the user asks Claude to **rename** it (`rename-chat` skill) and to **add/tag** it (`tag-chat` skill).
2. The `tag-chat` skill runs `chatlib.py`, which adds the chat to `chat.json`, creates its `.url` file and tags it in TagStudio.
3. The user refreshes TagStudio (the script reminds them), then browses and searches chats there. Double-clicking a `.url` opens the chat.

Claude runs the script on the user's Windows 11 computer when the chat is linked to it (Claude desktop app with the folder added, or Claude Code). Otherwise Claude gives the command and the user runs it. Both are fine.

## 3. Locations (user's Windows 11 computer)

| What | Path |
| --- | --- |
| Installed TagStudio app | `C:\Users\damor\AppData\Local\Programs\TagStudio\` (version: `_internal\tagstudio-9.7.0rc1.dist-info`) |
| Library with the chats | `C:\Users\damor\Desktop\Desktop Archive\AI Chats\` |
| Project folder (these notes, scripts in progress) | `C:\Users\damor\Desktop\Desktop Archive\IT\claude\TagStudio\` |
| Offline TagStudio source copies | `...\IT\claude\TagStudio\tagstudio-src\<release tag>\`. Current: `tagstudio-src\v9.7.0-pr1\` (made by the user from the release's "Source code (zip)"). **Ignore `tagstudio-src\TagStudio-main\`** (main branch, not the installed release). |
| Python environment for the script | Proposed: `...\IT\claude\TagStudio\.venv\` (Python 3.14). Not created yet; see research §10. |

Ignore `external scripts\` in the TagStudio install folder: it's unrelated.

## 4. Decisions (and why)

| Area | Decision | Why |
| --- | --- | --- |
| Chat titles | `[Main topic] session subtopics`, e.g. `[Vintage Story] KeyLock fork cleanup`. No tags in titles. | Brackets make the main topic stand out, a search for `[Vintage Story]` matches only the main topic, and topic names can contain dashes. |
| Where tags live | `chat.json` + TagStudio only | One place for tags; titles stay readable. |
| Tag format | TagStudio's: natural names (`Vintage Story`), aliases, shortened names (`VS`), parent tags, disambiguation | Use TagStudio fully; the old CamelCase `[VintageStory]` style is dropped. |
| Writing tags to TagStudio | **A3**: through TagStudio's own Python code, not raw SQL. **Confirmed by P2 tests** (44/44). Calls listed in research §8. | Follows TagStudio's own rules; the script contains no database logic of its own. |
| `.url` file names | **B1**: title + short id | Readable and unique. |
| Renaming a chat's file | `chatlib.py rename`: rename the file, then `update_entry_path` (tags and fields kept; tested) | TagStudio 9.7 can auto-relink renamed files, but every claude.ai `.url` file is 85 bytes, so the match relies on the modified time only and fails when two match (tested). |
| File type | `.url` | Double-click opens the chat in the browser. Notes go in `chat.json` or TagStudio fields. |
| Script and data files in the library | Allowed, and indexed: the user emptied `.ts_ignore` in all libraries | TagStudio indexing `chat.json`, `tags.json`, `compat.json` and scripts is fine; `chatlib.py` itself only creates `.url` files in `chats/`. |
| `chat.json` entries | Required: `id`, `url`, `platform`, `title`, `tags`. Anything else in a free-form `fields` object. | Needs vary a lot per entry. TagStudio text fields can mirror them (`field:` search works). |
| Filling `chat.json` | Start empty. Each chat adds itself, with its link and info, when the user asks inside it. | No bulk import needed. Other platforms decided later. |
| Disambiguation | In `tags.json`, an optional entry naming **one** parent (TagStudio allows only one; the UI shows it as a tick). Use only for generic names that repeat under different topics (Mods, Launcher, Saves). | Display becomes e.g. `Mods (VS)`, using the parent's shortened name. |
| Skills | Separate `rename-chat` and `tag-chat` | Different jobs; often one without the other. Both can run on one request. |
| Version safety | `chatlib.py check` + `compat.json` + an **offline source copy per TagStudio release**. `check` reads the app, source and library versions without importing TagStudio and requires an **exact** match. When online, it also looks for newer releases and the user chooses whether to update. If a new version fails its re-test, the user is asked whether to fall back to the last working one. Design: research §9 (agreed base). | Opening a library with different TagStudio code silently upgrades it (older DB) or writes to it with older code (newer minor DB): tested. Offline copy keeps it working without internet. |
| Qt dependency (D1) | **Both**: install PySide6 with the script's packages; at startup try real Qt, and if it's missing or broken use a small stand-in helper and say so. | TagStudio's core imports Qt once, for a helper that strips `&` from menu labels. Real Qt = TagStudio's code unchanged; the stand-in = works without Qt. |
| TagStudio open while the script writes | No detection. After each write the script **reminds the user to refresh** TagStudio. | User's choice; simple. Refresh after script writes is safe (tested). |
| Where the work happens | Research/tests (P1, P2) done in the Claude app; **writing `chatlib.py` in Claude Code** on the user's computer | Claude Code works directly in the Windows folders and runs Python there. |
| Claude Projects | One **TagStudio** Project for this work (memory: shared). Postponed: Projects currently bugged. | Holds `AI-NOTES.md`, this file and instructions. Not used for sorting chats. |
| Chat list mirror in Claude | None | Would go out of date. A sync from the user's future Oracle Cloud server is an idea for later. |
| Old legend doc | Retire, or cut down to `tag-conventions.md` | Its tag table would duplicate `tags.json`. |
| Duplicate sticker chat | Not archived | User's choice. |
| For the future | Watch TagStudio's native URL entries (9.8) and official CLI (9.9) | Could replace the `.url` files and A3. |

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
| Filling `chat.json` | Bulk import (claude.ai data export, browser export of the sidebar) | Not needed: chats add themselves one by one. Kept as a fallback, e.g. for other platforms. |
| Chat list | Mirror in a Claude artifact/doc | Would go out of date. |
| Version safety | A separate skill | A `check` command in the script is simpler and always runs. |
| Version safety | Detecting changes by the database file's modified time | Doesn't show a format change; the version number stored in the database does, and can be read offline. |
| Version safety | Trusting TagStudio's own version guard | It accepts newer-minor libraries and silently migrates older ones (tested). |
| Source copy | TagStudio's main branch (`TagStudio-main`) | Must match the installed release exactly. |
| Qt dependency | Only Qt, or only the stand-in | "Both" keeps TagStudio's code unchanged when possible and still runs without Qt. |
| GUI while writing | Detecting whether TagStudio is open | User's choice: a refresh reminder is enough. |
| Title format | `Main topic - subtopics` | Brackets stand out more and search more exactly. |

## 5. Files, scripts and skills

| Name | Type | Purpose | Status |
| --- | --- | --- | --- |
| `AI-NOTES.md` | file | Hub: goal, decisions (short), state, open questions, next steps | Active |
| `docs/design.md` (this file) | file | Full decisions, alternatives, file specs, history | Active |
| `docs/tagstudio-research.md` | file | TagStudio facts, P2 results, `check` base, Windows setup | Active (raw material for the TagStudio guide) |
| `tests/p2_test.py`, `tests/p2_test2.py` | scripts | Examples of every TagStudio call; re-test after TagStudio updates. Build their own scratch libraries, never touch a real one. | 44/44 in Claude's Linux workspace; not yet run on Windows |
| `tagstudio-src\<tag>\` | folder | Offline TagStudio source per release (local; not in the repo, see README) | `v9.7.0-pr1` present |
| `chat.json` | file | Master list: one entry per chat | To create (empty) |
| `tags.json` | file | Tag registry: names, aliases, shortened names, parents, disambiguation, categories; kept in step with TagStudio | To define (open: D2) |
| `tag-conventions.md` | file | Human rules: how to pick tags, title format. No tag list. | To write |
| `compat.json` | file | Tested TagStudio versions (app, DB, source dir, result) | Base agreed (research §9); exact format to define |
| `chats/*.url` | generated | One shortcut per chat | Made by script |
| `.TagStudio/` | generated | TagStudio's database, backups, settings, `.ts_ignore` (empty) | Made by TagStudio |
| `chatlib.py` | script | Commands: `init`, `add`, `tag`, `untag`, `rename`, `sync`, `check` | To write (in Claude Code) |
| `rename-chat` | skill | Retitles the current chat as `[Main topic] session subtopics` | To make; kept in the repo (`skills/`) to show the whole workflow |
| `tag-chat` | skill | Runs `check`, then adds/tags the current chat via `chatlib.py` | To make (replaces `tag-chats`); kept in the repo (`skills/`) |
| `tag-chats` | skill (old) | Title-tag version, proposed 2026-12-11 (local Claude setup, not in the repo) | Outdated; review/replace. Delete `chat-tags` too if it was saved. |
| "Chat tags legend" doc | Claude doc | Private Claude doc (not public) | Outdated; retire or cut to conventions |
| TagStudio guide | file | How to use TagStudio to its full potential | To write (from `tagstudio-research.md`) |
| Claude memory "chat-tags" | memory | Short pointer to this system (local Claude setup, not in the repo) | Update when decisions are final |

Library files (`chat.json`, `tags.json`, `compat.json`, `tag-conventions.md`, `chats/`, `.TagStudio/`) live in the user's library folder, not in this repo. The repo will ship only examples of them.

Possible later: bundle the skills into one plugin.

### Details: what each one contains and how it's used

**`chat.json`: master list of chats**
- Contents: a list of entries, one per chat. Required: `id`, `platform`, `title`, `url`, `tags`. Optional: a free-form `fields` object (language, date, notes, anything useful).
- Written by: `chatlib.py` only (via the `tag-chat` skill), not edited by hand, so it stays valid.
- Used by: `sync` to create `.url` files and apply tags; searches outside TagStudio.
- Starts as an empty list (`chatlib.py init`).

**`tags.json`: tag registry**
- Contents: one entry per tag, mirroring TagStudio's tag model: `name`, `shorthand` (UI: "shortened name"), `aliases`, `parents`, `disambiguation` (one parent or none), `category` (later maybe color, hidden).
- Used by: `chatlib.py` to create missing tags in TagStudio with the right parents and aliases, and to reject unknown tags (typos) unless the user agrees to add them.
- Must solve **D2**: TagStudio tag names aren't unique (two `Mods` tags can exist), so each entry needs a reliable link to its TagStudio tag: name + parent, or a stored TagStudio tag id.
- Open: whether this or TagStudio is the master for tags.

**`tag-conventions.md`: rules for humans and Claude**
- Contents: how to choose tags (broadest first, how many, when to add a new tag, checking a new name doesn't clash, when to use disambiguation), the title format, examples.
- No tag list: that lives in `tags.json`, so the two can't disagree.
- Read by: both skills before suggesting titles or tags.

**`compat.json`: version safety**
- Contents: install folder, library folder, source root, active release, list of tested releases (release tag, app version, DB version, source folder, date, result, notes), last check. Draft in research §9.
- Used by: `chatlib.py check`. A release is added only after `p2_test.py` / `p2_test2.py` (or the script's own tests) pass with it.

**`chats/*.url`: one shortcut per chat**
- Contents: a standard Windows internet shortcut: `[InternetShortcut]` + `URL=<chat url>`, CRLF line endings.
- Name: title + `__` + first 8 characters of the id, e.g. `[Vintage Story] KeyLock fork cleanup__04444444.url`. Characters Windows doesn't allow in file names (`\ / : * ? " < > |`) are replaced. Brackets are fine (tested).
- Made, renamed and removed by `sync` / `rename`; never edited by hand.

**`chatlib.py`: the command-line script (Python 3.14, Windows 11)**
- `init`: create an empty `chat.json` (and `tags.json`, `compat.json` if missing).
- `add`: add a chat entry (id, platform, title, url, tags, fields).
- `tag` / `untag`: change a chat's tags in `chat.json` and TagStudio.
- `rename`: change a chat's title, rename its `.url` file and update the TagStudio entry so tags are kept.
- `sync`: make TagStudio and the `.url` files match `chat.json` (create, rename, retag, remove).
- `check`: compare app, source and library versions (research §9); stop on mismatch.
- Every write command: runs `check`, backs up `.TagStudio/`, writes through TagStudio's own Python code (A3), then reminds the user to refresh TagStudio.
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

### Example entries (shape will change with needs)

`chat.json`:

```json
{
  "id": "04444444-4444-4444-4444-444444444444",
  "platform": "Claude",
  "title": "[Vintage Story] KeyLock fork cleanup",
  "url": "https://claude.ai/chat/04444444-4444-4444-4444-444444444444",
  "tags": ["Vintage Story", "Code"],
  "fields": { "language": "C#", "date": "2026-12-08", "notes": "" }
}
```

`tags.json` (mirrors TagStudio's tag model; D2 still open):

```json
{ "name": "RiftLauncher", "shorthand": null, "aliases": ["Rift"], "parents": ["Vintage Story"], "disambiguation": null, "category": false }
{ "name": "Mods", "shorthand": null, "aliases": [], "parents": ["Vintage Story"], "disambiguation": "Vintage Story", "category": false }
```

## 6. Limits, risks and safety

- **Back up `.TagStudio/` before every write.** TagStudio is alpha (and the installed version is a pre-release).
- **`check` before every write**, without importing TagStudio: exact match of app, source and library versions, or stop.
- **Never open the real library with TagStudio code of another version**: it migrates the database (older) or writes with older code (newer minor). Tested.
- **Python 3.14** is required for the script (TagStudio's requirement). TagStudio's bundled Python can't be used for scripts.
- **Scripts can't rename chats on claude.ai** (no public way). Titles change only inside each chat, with the `rename-chat` skill (the user approves each rename).
- **Several sources of tags** (`chat.json`, `tags.json`, TagStudio, the old legend doc) can drift apart. To decide which one is the master.
- **Tag names aren't unique in TagStudio**: the script must look tags up before creating them (D2).
- **Running on the user's computer** needs the chat linked through the Claude desktop app with the folder added, or Claude Code.
- **Test scripts** only delete their own scratch folders (marker file check), but should still be run from the project folder, not from the library.

## 7. TagStudio: summary (details in `tagstudio-research.md`)

- Open-source (GPL-3.0) file organizer built on tags. **Alpha.** Installed: **v9.7.0 Pre-Release 1** (app `9.7.0rc1`, DB version 502, Python 3.14).
- A folder opened as a **library** gets a `.TagStudio` folder with a SQLite database. Files aren't moved or copied. **Every entry is a file**, so each chat needs its own file.
- Tags: names (not unique), shortened names, aliases, multiple parents (searching a parent finds all descendants), one disambiguating parent, colours, category and hidden flags. No fields on tags.
- Fields on entries: Text and Datetime, from editable templates; searchable with `field:` (new in 9.7).
- Search: tags (default), `AND`/`OR`/`NOT`, parentheses, quotes, `field:`, `path:`, `filetype:`, `mediatype:`, `special: untagged`.
- Renamed or moved files can be **auto-relinked** at refresh (new in 9.7), but it's unreliable for our same-size `.url` files.
- The database schema changes between releases; opening a library with newer code migrates it.
- No Claude skill, plugin or MCP server for TagStudio exists. Community tools: **tagstudier** (alpha CLI, can't add tags/fields), **tagstudio_db** (Rust library). Neither fits; we build our own.

### Attribute-value tags (user's idea, from a YouTube video about TagStudio)

Tag a thing, then tag the tag (photo → "years old" → tagged "42" and "adult"), and tags can carry default tags. Searching "years old" that has "42" finds only that photo, not every photo with "42" or "years old". TagStudio doesn't have this directly. Options now: fields, or value tags under an attribute tag; later: component tags (9.8). See research §6.

## 8. Open questions

- **D2:** how `tags.json` identifies TagStudio tags that share a name (name + parent, or stored tag id).
- Exact formats of `chat.json`, `tags.json`, `compat.json`.
- Whether `tags.json` or TagStudio is the master for tags, and how they stay in step.
- First tag set in TagStudio's format (old tags below are a starting point).
- Is Python 3.14 installed on the user's computer? Where the script's environment goes (proposed: project folder `.venv`).
- Real-Qt import path (D1) and both test scripts: not yet run on Windows.
- How to add chats from other platforms (Character.AI etc.).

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
- **2026-12-12 → 2026-12-14** (chat ID 2026-12-12 16:46, Claude app): P1 researched TagStudio v9.7.0-pr1 → `tagstudio-research.md`. P2 ran TagStudio's own core functions on a scratch library (44/44 in Claude's Linux workspace). Decided I1–I6 and D1–D3. User made the offline source copy `tagstudio-src\v9.7.0-pr1\` and emptied `.ts_ignore` in all libraries.
- **2026-12-14** (Claude Code): moved to `AI-NOTES.md` as hub + `docs/` + `tests/`, git repo meant to be public (GPL-3.0; README, requirements, made-up test ids). `start context\` kept read-only and local as the original snapshot.

### Ideas for later

- Sync the list from a personal Oracle Cloud (OCI) server.
- Extend the system beyond chats to other things.
- Bundle the skills into one plugin if they grow.
- Replace `.url` files with TagStudio's native URL entries (planned 9.8) and A3 with its official CLI (planned 9.9).
