# AI-NOTES: chat organization with TagStudio

Hub file: read first each session. Details: [docs/design.md](docs/design.md) (full decisions, alternatives, file specs, history), [docs/tagstudio-research.md](docs/tagstudio-research.md) (TagStudio facts, P2 results, `check` design, Windows setup), [experiment/report.md](experiment/report.md) (every choice Claude made alone from M2 to 1.0, with reasons; the user comments on it by label). Using chatlib: [README.md](README.md). Code reference: `tests/p2_test*.py`. Project rules for Claude: [CLAUDE.md](CLAUDE.md) (`start context\` read-only, etc.); workflow + global rules copy: [docs/working-with-claude.md](docs/working-with-claude.md).

## Goal
Organize all AI chats (Claude, Perplexity, Character.AI, others; hundreds to thousands) with tags in **TagStudio** instead of folders. One `.url` file per chat in a TagStudio library; a script adds and tags them.

## Locations
- App: `C:\Users\damor\AppData\Local\Programs\TagStudio\` (v9.7.0-pr1 = app `9.7.0rc1`, DB 502, Python 3.14)
- Real library: `C:\Users\damor\Desktop\Desktop Archive\AI Chats\`. **Don't touch until the user agrees (TS4)**: even a read-only `check` there is go-live step G. Stand-in with made-up data since the experiment: `experiment\AI Chats\` (`settings.json` → `library_dir`).
- Project: `C:\Users\damor\Desktop\Desktop Archive\IT\claude\TagStudio\` (this folder). Offline source: `tagstudio-src\v9.7.0-pr1\` (ignore `TagStudio-main\`). Venvs: `.venvs\<release>\`, one per release (Q3-b); now `.venvs\v9.7.0-pr1\` (old `.venv\` deleted). VS Code (`TagStudio.code-workspace`, `.vscode\`, both git-ignored) uses that venv and runs pytest in its Testing panel; reselect the interpreter whenever `active` changes.

## Key decisions (why: docs/design.md §4)
- Titles `[Main topic] session subtopics`; no tags in titles.
- Tags live in `tags.json` (registry, master), `chat.json` (each chat's tags) and TagStudio, in TagStudio's format (names, aliases, shortened names, parents).
- `.url` files named `title__<8-char id>.url` (B1; more characters only if another chat has that exact name), title cut at 120 characters.
- Write to TagStudio through its own Python code (A3), never raw SQL. Calls: research §8.
- Rename = rename file + `update_entry_path` (II1), then correct the entry's file name column, which TagStudio forgets. Every `.url` file gets its own modified time, so TagStudio can't mix up renamed files.
- Version safety: `chatlib.py check` + `compat.json` + offline source per release; exact match or stop (one exception: Q2's fallback, confirmed once per app version, warns every run); no TagStudio import in `check` (II3, research §9).
- `check` details from building M1, N1–N8, approved 2026-12-17 (design §4), e.g. a missing library stops `check`; `--set-active` only to the installed app's tested release.
- `check` reads a library's DB version read-only: `immutable` only for a closed WAL library (header says WAL, no `-wal`/`-journal` file), else `mode=ro`, which stops on a hot journal (rollback-journal libraries, e.g. on network shares); M1 proof: a plain read-only open leaves `-wal`/`-shm` files (research §9).
- Files (format 1 approved 2026-12-15, design §5 "File formats"): `chat.json`, `tags.json` in the library; `compat.json` (tested releases, tracked) and `settings.json` (this computer's paths, tracked; plus `settings.example.json`) next to `chatlib.py`; `active` release kept in `settings.json`, after a TagStudio update `check` stops and offers to switch it (`--set-active`), only to a tested release (K1, K2a); `chatlib.py test` runs the four P2 scripts twice (real Qt, stand-in) and adds the release to `tested` only if all pass (K3b); `--library` overrides for one run; no env vars (G3). `file` key + search by short id and by link, anywhere in the library; missing → made again, several → stop (G1).
- Every write: `check`, lock, finish a cut-off write, compare, ask if needed, back up, write, compare again. A write that has started runs to its end; what the user changes meanwhile (in TagStudio, a file, `chat.json`) is left as it is, and the next `sync` asks. If TagStudio has the library open, chatlib says to **reopen it there**: a sync (Ctrl+R) doesn't show new tags (tested; replaces II4's "refresh").
- Qt "both": PySide6 if it works, else stand-in helper (D1).
- Disambiguation: one parent; required (script-enforced) when tags share a name, e.g. `Mods (VS)` / `Mods (Minecraft)`; not needed for unique names (II5, J1 2026-12-15).
- Tags (2026-12-15): `tags.json` is the master (F1); each entry has a readable `name` + parents and TagStudio's tag id `ts_id`, re-found by name + parent if ids break (F2); chats name ambiguous tags by display form, e.g. `"Mods (VS)"` (F3); all JSON files start with `"format": 1` (F4). Tags for values you filter by (platform, language, topic); fields for free or one-off values (date, notes) (H1).
- W1 as built (2026-12-23): `.chatlib\last-sync.json` keeps what chatlib last wrote, so edits in `tags.json` / `chat.json` go through with `sync`, and only changes made in TagStudio or Explorer are asked about: keep (the report prints the command, or what to write in `tags.json`) / overwrite with the printed code (`--overwrite 3f9c`, valid until the next write) / do nothing. `init` makes lost lists again from it. Tags and fields that only exist in TagStudio are never touched.
- Separate skills `rename-chat` and `tag-chat`. `chat.json` starts empty; chats add themselves, or many at once with `import`.
- `.ts_ignore` empty in the user's own libraries: json/script files get indexed (fine). Libraries made by `init` keep TagStudio's default list (hides `*.json`).
- Notes: this file is the hub; history = git commits (since 2026-12-14). design.md starts with an index (§0), updated whenever a heading changes (R7).
- Repo: one **public** GitHub repo as a show-off (https://github.com/IllMagnus/ai-chat-organizer-with-tagstudio), GPL-3.0 (TagStudio's licence; we import its code). Must work and make sense on its own (README). No private repo.
- Stand-in test run: env var `P2_FORCE_STANDIN=1` in the P2 test scripts makes them skip Qt (2026-12-15).
- Commits (CLAUDE.md TS6): only on explicit words; Conventional Commits, first line ≤72 chars; no attribution trailer. Rules once kept in Claude memory now live in CLAUDE.md TS6 and global I1, I6, I7 (2026-12-18); label style in global I4 (2026-12-21).
- Labels (2026-12-18): the early project decisions I1–I6 (research §7) are now II1–II6, so they don't clash with the global rules I1–I7. Project rules P1–P6 (CLAUDE.md) are now TS1–TS6 (2026-12-21), so P1/P2 mean only the research and test phases; older commits use the old labels.
- Public repo hygiene: made-up chat ids (`04444444-…` to `44444444-…` in docs and tests, other made-up ones in `experiment\AI Chats\`; real titles kept); real data (library files, `start context\`) never committed; own paths in `settings.json` are fine (TS3). Skills go in `skills/` to show the whole workflow. User reviews every commit; personal git email in commits accepted.
- `chatlib.py` extra commands: `newtag` (C1; `edittag`/`deltag` later: until then edit `tags.json`, then `sync`), `field` (C2), `remove` (C3), `import` and `restore` (2026-12-23). Never removes tags it doesn't manage (C4). Own tests with pytest + pytest-xdist (C7).
- Development and tests only on fake libraries in this folder (R1–R4, R6, 2026-12-17): `dev-libraries\dev-1\` (git-ignored; flag `--dev`; the `dev-` prefix because TagStudio's Open Recent menu shows only the folder's own name), pytest's and the P2 scripts' `tests\scratch\` (marker-file rule), or any folder with `--library <folder>`. Relative paths in `settings.json` count from `chatlib.py`'s folder.
- `.chatlib\` in each library root: lock, `last-sync.json`, `unfinished.json` while writing, and backups: one zip per write (database, both JSON files, last sync), never deleted until L4 is settled (C5i); `restore` goes back to one (`--without-edits`: also before the hand edits a `sync` was run for). Never put files back by hand. `init` adds `.chatlib` to `.ts_ignore`; `check` warns if it's missing.
- `state.json` next to `chatlib.py`, git-ignored: this computer's state (e.g. `last_check`), so the tracked `settings.json` changes only with real settings (C6-a, 2026-12-17).
- One venv per TagStudio release, `.venvs\<release>\` (Q3-b, R5): `chatlib.py test` builds it from that release's own `pyproject.toml`, runs the four P2 scripts in it (real Qt and stand-in) and records the release with a fingerprint of its source (X12) in `compat.json`; switching or falling back = changing `active`. `requirements.txt` lists only the tools for chatlib's own tests.
- Failed re-test of a new release (Q2, 2026-12-17): library DB version unchanged → `check` offers to keep the last working release (also before testing), confirmed once per app + DB version in `state.json`, warning on every run; DB version changed → writes blocked until the script is fixed; the manual way back is printed, never done automatically.
- Build (S1–S6, 2026-12-17): one file `chatlib.py`; `check` stdlib only; one shared routine for all writes, `--dry-run`; fixed exit codes; Windows file-name rules marked in code (design §5).

## Current state (2026-12-24)
- P1 research, P2 tests, M1 (`check`, reviewed): done and committed up to be00fa3 (pushed up to e3d3dba).
- **Experiment finished on 2026-12-24, waiting for the user.** Claude built M2–M7 (chatlib 1.0) alone, without asking or committing, on made-up data: `init`, `add`, `import`, `tag`, `untag`, `rename`, `field`, `remove`, `newtag`, `sync`, `restore`, `check`, `test`. It met every item of the finish line that Claude can check (A1–A10 in [experiment/RULES.md](experiment/RULES.md)). **Nothing of it is reviewed by the user or committed yet.** Start with the top of [experiment/report.md](experiment/report.md): results, what to look at first, what only the user can answer; below it every choice and mistake. What became of each review finding: [experiment/reviews/m4-status.md](experiment/reviews/m4-status.md). For the next session: [experiment/STATE.md](experiment/STATE.md). Plain copies after each step: `experiment\snapshots\`.
- Tests: `.venvs\v9.7.0-pr1\Scripts\python -m pytest` (about 1.5 minutes, all processor cores); `py -3.14 chatlib.py test`; speed: `experiment\bench\speed.py`; many random edits: `experiment\tools\random_many.py`.
- Windows env: Python 3.14.10, PySide6 6.11.2, TagStudio 9.7.0rc1 source installed editable.

## Open questions
- The user's comments on the report (labels EE…, EEM…): what to keep, change or undo. Two are about their own texts: EE64 (working-with-claude.md) and EE91 (AI notice in the README).
- Rules from the experiment to settle with the user (they'd go into CLAUDE.md): extend a test that is there before adding one that checks nearly the same; before a long run, say how long it will take, and make it shorter first if that's possible.
- First real tag set (old list: design.md §9; the experiment's tags are made up).
- `import` of Claude's own data export was never tried with a real file.

## Next steps
1. The user does the 5-minute check in TagStudio (A11, steps in [experiment/report.md](experiment/report.md)) and comments on the report by label. Then adapt, decide together what to commit or ignore (TS6; the user wants that later, not during the experiment), and what the experiment changes in how we work.
2. Go-live (step G), each part after user OK: read-only `check --library` on the real library, set `library_dir`, `init` there; delete the go-live check in `tests\test_chatlib.py` (`test_repo_files_are_valid`).
3. Skills. First check the old `tag-chats` skill, "Chat tags legend" doc and Claude memory "chat-tags": do they exist, status, purpose (only so they don't clash; they don't shape the new design). Then make `rename-chat`, `tag-chat` and `memory-update` (the chat reviews its own content and proposes thoughtful updates to the Claude memories); write `tag-conventions.md`; retire or replace the old ones.
4. TagStudio guide/cheatsheet from research (incl. attribute-value idea); the README has a short search table.
5. Rename and tag existing chats, one by one, or `import` a list first.
6. Later: TagStudio Claude Project (postponed: Projects bugged).

## Later (after 1.0)
- L1. Edit tags in TagStudio's window too: `sync` reads tag changes (F1) and chat tagging (F1a) back into `tags.json` / `chat.json`; user OKs each change. The last-sync copy for it exists since M4, and the report already prints the command that keeps each change. Also bring in tags chatlib doesn't manage yet (Favorite, Archived, TagStudio-only tags; C4).
- L2. Public release anyone can download and install: `AI Chats\` works without this repo (`chatlib.py` + `compat.json` + `settings.json` in a downloaded tools folder with the Python env and TagStudio source; paths in `settings.json`).
- L3. Tag colour, icon, hidden flag, category exclusions in `tags.json` (H3). Until then they're set in TagStudio's window and the script ignores them.
- L4. Backups (C5, open question): how many to keep, where. For now one zip per write (0.75 MB with 4,000 chats), never deleted; `check` says when they pass 1 GB.
