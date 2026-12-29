# AI-NOTES: chat organization with TagStudio

Hub file: read first each session. Details: [docs/design.md](docs/design.md) (full decisions, alternatives, file specs, history), [docs/tagstudio-research.md](docs/tagstudio-research.md) (TagStudio facts, P2 results, `check` design, Windows setup). Code reference: [tests/p2_test.py](tests/p2_test.py), [tests/p2_test2.py](tests/p2_test2.py). Project rules for Claude: [CLAUDE.md](CLAUDE.md) (`start context\` read-only, etc.); workflow + global rules copy: [docs/working-with-claude.md](docs/working-with-claude.md).

## Goal
Organize all AI chats (Claude, Perplexity, Character.AI, others; hundreds to thousands) with tags in **TagStudio** instead of folders. One `.url` file per chat in a TagStudio library; a script adds and tags them.

## Locations
- App: `C:\Users\damor\AppData\Local\Programs\TagStudio\` (v9.7.0-pr1 = app `9.7.0rc1`, DB 502, Python 3.14)
- Library: `C:\Users\damor\Desktop\Desktop Archive\AI Chats\`. **Don't touch until the user agrees (TS4)**: `check` exists now (M1), but even its read-only run there is go-live step G.
- Project: `C:\Users\damor\Desktop\Desktop Archive\IT\claude\TagStudio\` (this folder). Offline source: `tagstudio-src\v9.7.0-pr1\` (ignore `TagStudio-main\`). Venvs: `.venvs\<release>\`, one per release (Q3-b); now `.venvs\v9.7.0-pr1\` (old `.venv\` deleted). VS Code (`TagStudio.code-workspace`, `.vscode\`, both git-ignored) uses that venv and runs pytest in its Testing panel; reselect the interpreter whenever `active` changes.

## Key decisions (why: docs/design.md §4)
- Titles `[Main topic] session subtopics`; no tags in titles.
- Tags live in `tags.json` (registry, master), `chat.json` (each chat's tags) and TagStudio, in TagStudio's format (names, aliases, shortened names, parents).
- `.url` files named `title__<8-char id>.url` (B1).
- Write to TagStudio through its own Python code (A3), never raw SQL. Calls: research §8.
- Rename = rename file + `update_entry_path` (II1); auto-relink unreliable (all `.url` files are 85 bytes).
- Version safety: `chatlib.py check` + `compat.json` + offline source per release; exact match or stop (one exception: Q2's fallback, confirmed once per app version, warns every run); no TagStudio import in `check` (II3, research §9).
- `check` details from building M1, N1–N8, approved 2026-12-17 (design §4), e.g. a missing library stops `check`; `--set-active` only to the installed app's tested release.
- `check` reads a library's DB version read-only: `immutable` only for a closed WAL library (header says WAL, no `-wal`/`-journal` file), else `mode=ro`, which stops on a hot journal (rollback-journal libraries, e.g. on network shares); M1 proof: a plain read-only open leaves `-wal`/`-shm` files (research §9).
- Files (format 1 approved 2026-12-15, design §5 "File formats"): `chat.json`, `tags.json` in the library; `compat.json` (tested releases, tracked) and `settings.json` (this computer's paths, tracked; plus `settings.example.json`) next to `chatlib.py`; `active` release kept in `settings.json`, after a TagStudio update `check` stops and offers to switch it (`--set-active`), only to a tested release (K1, K2a); `chatlib.py test` runs both P2 tests (real Qt + stand-in) and adds the release to `tested` only if all pass (K3b); `--library` overrides for one run; no env vars (G3). `file` key + fallback search by `__<8-char id>.url`, stop unless exactly 1 match (G1).
- Every write: `check`, back up (into `.chatlib\backups\`, see below), write, remind user to refresh TagStudio (II4).
- Qt "both": PySide6 if it works, else stand-in helper (D1).
- Disambiguation: one parent; required (script-enforced) when tags share a name, e.g. `Mods (VS)` / `Mods (Minecraft)`; not needed for unique names (II5, J1 2026-12-15).
- Tags (2026-12-15): `tags.json` is the master (F1); in 1.0 `check` compares via `ts_id` (F1b, W1, design §5): a write that would overwrite a TagStudio edit stops and offers keep (fix `tags.json` by hand, re-run until clean) / overwrite (recommended) / cancel (no write, exit); harmless differences only print a note; each entry has readable `name` + parent and TagStudio's tag id `ts_id`, re-found by name + parent if ids break (F2); chats name ambiguous tags by display form, e.g. `"Mods (VS)"` (F3); all JSON files start with `"format": 1` so later layout changes are detected (F4). Tags for values you filter by (platform, language, topic: e.g. `C#` under parent `Language`); fields for free or one-off values (date, notes) (H1).
- Separate skills `rename-chat` and `tag-chat`. `chat.json` starts empty; chats add themselves.
- `.ts_ignore` empty in all libraries: json/script files get indexed (fine).
- Notes: this file is the hub; history = git commits (since 2026-12-14). design.md starts with an index (§0), updated whenever a heading changes (R7).
- Repo: one **public** GitHub repo as a show-off (https://github.com/IllMagnus/ai-chat-organizer-with-tagstudio), GPL-3.0 (TagStudio's licence; we import its code). Must work and make sense on its own (README). No private repo.
- Stand-in test run: env var `P2_FORCE_STANDIN=1` in both test scripts makes them skip Qt (2026-12-15).
- Commits (CLAUDE.md TS6): only on explicit words; Conventional Commits, first line ≤72 chars; no attribution trailer. Rules once kept in Claude memory now live in CLAUDE.md TS6 and global I1, I6, I7 (2026-12-18); label style in global I4 (2026-12-21).
- Labels (2026-12-18): the early project decisions I1–I6 (research §7) are now II1–II6, so they don't clash with the global rules I1–I7. Project rules P1–P6 (CLAUDE.md) are now TS1–TS6 (2026-12-21), so P1/P2 mean only the research and test phases; older commits use the old labels.
- Public repo hygiene: made-up chat ids (`04444444-…` to `44444444-…`, real titles kept); real data (library files, `start context\`) never committed; own paths in `settings.json` are fine (TS3). Skills go in `skills/` to show the whole workflow. User reviews every commit; personal git email in commits accepted.
- `chatlib.py` extra commands (2026-12-17): `newtag` (C1; `edittag`/`deltag` later), `field` (C2), `remove` (C3; also resets test data). Never removes tags it doesn't manage (Favorite, Archived, tags not in `tags.json`), only notes them (C4). Own tests with pytest (C7).
- Development and tests only on fake libraries in this folder (R1–R4, R6, 2026-12-17): `dev-libraries\dev-1\` (git-ignored, set up like the real one; `settings.json` → `dev_library_dir`, flag `--dev`; more as `dev-2\`, … via `--library <folder>`, which stays for any folder; the `dev-` prefix because TagStudio's Open Recent menu shows only the folder's own name) and pytest's `tests\scratch\` (marker-file rule; the P2 scratch folders move there). Relative paths in `settings.json` count from `chatlib.py`'s folder. `library_dir` stays empty until go-live (step G), so a forgotten flag can't reach the real library.
- `.chatlib\` in each library root (2026-12-17): lock file and backups. `init` adds `.chatlib` to `.ts_ignore` (TagStudio doesn't skip dot-folders by itself); `check` warns if it's missing. Until L4 is settled: before each write, back up the database + `chat.json` + `tags.json` into `.chatlib\backups\<time>\`, never delete (C5i).
- `state.json` next to `chatlib.py`, git-ignored: this computer's state (e.g. `last_check`), so the tracked `settings.json` changes only with real settings (C6-a, 2026-12-17).
- One venv per TagStudio release, `.venvs\<release>\`, replacing `.venv\` (Q3-b, R5, 2026-12-17): `chatlib.py test` builds it (Python 3.14, core packages at that release's `pyproject.toml` pins, source installed editable) and runs the P2 tests there; switching or falling back = changing `active`, nothing reinstalled. `chatlib.py` starts under any Python 3.14 and restarts itself in the active venv for TagStudio work.
- Failed re-test of a new release (Q2, 2026-12-17): library DB version unchanged → `check` offers to keep the last working release (also before testing), confirmed once per app + DB version in `state.json`, warning on every run; DB version changed → writes blocked until the script is fixed; the manual way back is printed, never done automatically.
- Build (S1–S6, 2026-12-17): one file `chatlib.py`; `check` stdlib only, TagStudio loaded only after it passes; one shared routine for all writes, `--dry-run`; write order check → lock → backup → `.url` → TagStudio → JSON → unlock; fixed exit codes; Windows file-name rules marked in code (design §5).

## Current state (2026-12-21)
- P1 research done.
- P2 tests 44/44 (research §8): Windows 11 with real Qt and with the stand-in (2026-12-15 in `.venv\`, 2026-12-17 in `.venvs\v9.7.0-pr1\`); Linux (2026-12-14) with the stand-in only.
- Moved to Claude Code: AI-NOTES hub + `docs/` + `tests/`, README, LICENSE, requirements.txt, CLAUDE.md; commits up to e3d3dba (pushed up to e3d3dba).
- Windows env (2026-12-17): `.venvs\v9.7.0-pr1\` (Python 3.14.10, PySide6 6.11.2, pytest 9.0.3), TagStudio source installed editable (9.7.0rc1).
- File formats approved (format 1, 2026-12-15; `state.json` layout and `venv_root` added in M1): design §5.
- `chatlib.py` plan approved (2026-12-17): decisions in design §4–§5, build plan M1–M7 + go-live G in design §5 "Build plan".
- **M1 done (2026-12-17; review fixes 2026-12-21):** `chatlib.py check` (stdlib only; flags `--dev`/`--library`, `--offline`/`--online`, `--set-active`, `--accept-fallback <app version>`; S5 exit codes), `settings.json`, `settings.example.json`, `compat.json`, `pytest.ini` + `tests\conftest.py` + `tests\test_chatlib.py` (165 pass), `.gitignore`, `requirements.txt` (+ pytest). Real run (again 2026-12-21, after the fixes): OK on a P2 scratch library, which stayed byte-identical; GitHub lookup works. Details: design §5 (`check` bullet, formats).
- M1 review (multi-agent, 2026-12-18): 43 of 44 findings confirmed; no false OK in normal use, but edge cases. Fixes X1–X12 in [docs/m1-review.md](docs/m1-review.md). 2026-12-21: X1–X8, X10, X11 applied (X8 changed: Python check at top of file), X9 rejected (note kept there), X12 deferred to M6. Full results, local only: `tests\scratch\m1-review\`.

## Open questions
- First tag set (old list: design.md §9).
- Adding chats from other platforms (Character.AI etc.).

## Next steps
1. Build `chatlib.py` in milestones M1–M7 (design §5 "Build plan"), only on `dev-libraries\` and `tests\scratch\`; each starts with a short plan for user OK and ends in one commit. Starting point: `p2_test.py`. 1.0 runs it from this repo; no hard-coded repo paths, so the later release (L2) stays possible. Now: a short plan for M2.
2. Go-live (step G), each part after user OK: read-only `check` on the real library, set `library_dir`, `init` there.
3. Skills. First check the old `tag-chats` skill, "Chat tags legend" doc and Claude memory "chat-tags": do they exist, status, purpose (only so they don't clash; they don't shape the new design). Then make `rename-chat`, `tag-chat` and `memory-update` (the chat reviews its own content and proposes thoughtful updates to the Claude memories); write `tag-conventions.md`; retire or replace the old ones.
4. TagStudio guide/cheatsheet from research (incl. attribute-value idea).
5. Rename and tag existing chats, one by one.
6. Later: TagStudio Claude Project (postponed: Projects bugged).

## Later (after 1.0)
- L1. Edit tags in TagStudio's window too: `sync` reads tag changes (F1) and chat tagging (F1a) back into `tags.json` / `chat.json`, using `ts_id` and a last-sync copy; user OKs each change. Also bring in tags chatlib doesn't manage yet (Favorite, Archived, TagStudio-only tags; C4).
- L2. Public release anyone can download and install: `AI Chats\` works without this repo (`chatlib.py` + `compat.json` + `settings.json` in a downloaded tools folder with the Python env and TagStudio source; paths in `settings.json`).
- L8. Review this project's licence (user, 2026-12-29; now plain GPL-3.0). Compare with the licence, notice and credits of https://github.com/IllMagnus/lyrics-toolkit: `LICENSE` (AGPL-3.0-or-later), `NOTICE.md` (credit terms, what the licence doesn't cover), `docs/CREDITS.md` (other people's work). Check what fits here, since we import TagStudio's GPL-3.0 code.
- L3. Tag colour, icon, hidden flag, category exclusions in `tags.json` (H3). Until then they're set in TagStudio's window and the script ignores them.
- L4. Backups (C5, open question): how many to keep, what to include, where.
