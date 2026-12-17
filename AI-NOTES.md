# AI-NOTES: chat organization with TagStudio

Hub file: read first each session. Details: [docs/design.md](docs/design.md) (full decisions, alternatives, file specs, history), [docs/tagstudio-research.md](docs/tagstudio-research.md) (TagStudio facts, P2 results, `check` design, Windows setup). Code reference: [tests/p2_test.py](tests/p2_test.py), [tests/p2_test2.py](tests/p2_test2.py). Project rules for Claude: [CLAUDE.md](CLAUDE.md) (`start context\` read-only, etc.); workflow + global rules copy: [docs/working-with-claude.md](docs/working-with-claude.md).

## Goal
Organize all AI chats (Claude, Perplexity, Character.AI, others; hundreds to thousands) with tags in **TagStudio** instead of folders. One `.url` file per chat in a TagStudio library; a script adds and tags them.

## Locations
- App: `C:\Users\damor\AppData\Local\Programs\TagStudio\` (v9.7.0-pr1 = app `9.7.0rc1`, DB 502, Python 3.14)
- Library: `C:\Users\damor\Desktop\Desktop Archive\AI Chats\`. **Don't touch until `check` exists and the user agrees.**
- Project: `C:\Users\damor\Desktop\Desktop Archive\IT\claude\TagStudio\` (this folder). Offline source: `tagstudio-src\v9.7.0-pr1\` (ignore `TagStudio-main\`). Venv: `.venv\` (replaced in M1 by `.venvs\<release>\`, one per release; Q3-b).

## Key decisions (why: docs/design.md §4)
- Titles `[Main topic] session subtopics`; no tags in titles.
- Tags live in `tags.json` (registry, master), `chat.json` (each chat's tags) and TagStudio, in TagStudio's format (names, aliases, shortened names, parents).
- `.url` files named `title__<8-char id>.url` (B1).
- Write to TagStudio through its own Python code (A3), never raw SQL. Calls: research §8.
- Rename = rename file + `update_entry_path` (I1); auto-relink unreliable (all `.url` files are 85 bytes).
- Version safety: `chatlib.py check` + `compat.json` + offline source per release; exact match or stop; no TagStudio import in `check` (I3, research §9).
- Files (format 1 approved 2026-12-15, design §5 "File formats"): `chat.json`, `tags.json` in the library; `compat.json` (tested releases, tracked) and `settings.json` (this computer's paths, tracked; plus `settings.example.json`) next to `chatlib.py`; `active` release kept in `settings.json`, after a TagStudio update `check` stops and offers to switch it (`--set-active`), only to a tested release (K1, K2a); `chatlib.py test` runs both P2 tests (real Qt + stand-in) and adds the release to `tested` only if all pass (K3b); `--library` overrides for one run; no env vars (G3). `file` key + fallback search by `__<8-char id>.url`, stop unless exactly 1 match (G1).
- Every write: `check`, back up (into `.chatlib\backups\`, see below), write, remind user to refresh TagStudio (I4).
- Qt "both": PySide6 if it works, else stand-in helper (D1).
- Disambiguation: one parent; required (script-enforced) when tags share a name, e.g. `Mods (VS)` / `Mods (Minecraft)`; not needed for unique names (I5, J1 2026-12-15).
- Tags (2026-12-15): `tags.json` is the master (F1); in 1.0 `check` compares via `ts_id` (F1b, W1, design §5): a write that would overwrite a TagStudio edit stops and offers keep (fix `tags.json` by hand, re-run until clean) / overwrite (recommended) / cancel (no write, exit); harmless differences only print a note; each entry has readable `name` + parent and TagStudio's tag id `ts_id`, re-found by name + parent if ids break (F2); chats name ambiguous tags by display form, e.g. `"Mods (VS)"` (F3); all JSON files start with `"format": 1` so later layout changes are detected (F4). Tags for values you filter by (platform, language, topic: e.g. `C#` under parent `Language`); fields for free or one-off values (date, notes) (H1).
- Separate skills `rename-chat` and `tag-chat`. `chat.json` starts empty; chats add themselves.
- `.ts_ignore` empty in all libraries: json/script files get indexed (fine).
- Notes: this file is the hub; history = git commits (since 2026-12-14). design.md starts with an index (§0), updated whenever a heading changes (R7).
- Repo: one **public** GitHub repo as a show-off (https://github.com/IllMagnus/ai-chat-organizer-with-tagstudio), GPL-3.0 (TagStudio's licence; we import its code). Must work and make sense on its own (README). No private repo.
- Stand-in test run: env var `P2_FORCE_STANDIN=1` in both test scripts makes them skip Qt (2026-12-15).
- Commit messages: Conventional Commits, first line ≤72 chars (CLAUDE.md P7, 2026-12-15).
- Public repo hygiene: made-up chat ids (`04444444-…` to `44444444-…`, real titles kept); real data (library files, `start context\`) never committed; own paths in `settings.json` are fine (P3). Skills go in `skills/` to show the whole workflow. User reviews every commit; personal git email in commits accepted.
- `chatlib.py` extra commands (2026-12-17): `newtag` (C1; `edittag`/`deltag` later), `field` (C2), `remove` (C3; also resets test data). Never removes tags it doesn't manage (Favorite, Archived, tags not in `tags.json`), only notes them (C4). Own tests with pytest (C7).
- Development and tests only on fake libraries in this folder (R1–R4, R6, 2026-12-17): `dev-libraries\dev-1\` (git-ignored, set up like the real one; `settings.json` → `dev_library_dir`, flag `--dev`; more as `dev-2\`, … via `--library <folder>`, which stays for any folder; the `dev-` prefix because TagStudio's Open Recent menu shows only the folder's own name) and pytest's `tests\scratch\` (marker-file rule; the P2 scratch folders move there). Relative paths in `settings.json` count from `chatlib.py`'s folder. `library_dir` stays empty until go-live (step G), so a forgotten flag can't reach the real library.
- `.chatlib\` in each library root (2026-12-17): lock file and backups. `init` adds `.chatlib` to `.ts_ignore` (TagStudio doesn't skip dot-folders by itself); `check` warns if it's missing. Until L4 is settled: before each write, back up the database + `chat.json` + `tags.json` into `.chatlib\backups\<time>\`, never delete (C5i).
- `state.json` next to `chatlib.py`, git-ignored: this computer's state (e.g. `last_check`), so the tracked `settings.json` changes only with real settings (C6-a, 2026-12-17).
- One venv per TagStudio release, `.venvs\<release>\`, replacing `.venv\` (Q3-b, R5, 2026-12-17): `chatlib.py test` builds it (Python 3.14, core packages at that release's `pyproject.toml` pins, source installed editable) and runs the P2 tests there; switching or falling back = changing `active`, nothing reinstalled. `chatlib.py` starts under any Python 3.14 and restarts itself in the active venv for TagStudio work.
- Failed re-test of a new release (Q2, 2026-12-17): library DB version unchanged → `check` offers to keep the last working release (also before testing), confirmed once per app + DB version in `state.json`, warning on every run; DB version changed → writes blocked until the script is fixed; the manual way back is printed, never done automatically.
- Build (S1–S6, 2026-12-17): one file `chatlib.py`; `check` stdlib only, TagStudio loaded only after it passes; one shared routine for all writes, `--dry-run`; write order check → lock → backup → `.url` → TagStudio → JSON → unlock; fixed exit codes; Windows file-name rules marked in code (design §5).

## Current state (2026-12-17)
- P1 research done.
- P2 tests 44/44 (research §8): Windows 11 (2026-12-15) with real Qt and with the stand-in; Linux (2026-12-14) with the stand-in only.
- Moved to Claude Code: AI-NOTES hub + `docs/` + `tests/`, README, LICENSE, requirements.txt, CLAUDE.md; commits up to 2dc1182 (pushed up to 2dc1182).
- Windows env ready (2026-12-15): `.venv\` (Python 3.14.10, PySide6 6.11.2), TagStudio source installed editable (9.7.0rc1).
- File formats designed and approved (format 1, 2026-12-15): design §5. `chatlib.py` not started.
- `chatlib.py` plan approved (2026-12-17): decisions in design §4–§5, build plan M1–M7 + go-live G in design §5 "Build plan".
- M1 plan approved (2026-12-17); M1.0 done. Next: M1.1 `.venvs\v9.7.0-pr1\` + pytest 9.0.3 (in `requirements.txt`), P2 tests ×2 there, then delete `.venv\`; `.gitignore` + `.venvs/`, `dev-libraries/`, `tests/scratch/`, `state.json`, − `.venv/`; venv path in README, research §10, P2 docstrings. M1.2 `settings.json` (+ `"venv_root": ".venvs"`), `settings.example.json` (placeholder paths), `compat.json` (v9.7.0-pr1, 3 runs). M1.3 `state.json`: `format`, `last_check` {`date`, `online`, `latest_release_seen`}, `fallback` (null or app version, DB version, release, date). M1.4 skeleton: only `check`; `--dev` / `--library` exclusive; while `library_dir` is empty write commands refuse and `check` skips only the library part; Python 3.14; S5 exit codes. M1.5 `check` order: files valid + `active` tested → app version (dist-info name) → source + DB version (text) → venv has that source (`direct_url.json`) → library DB read-only (first prove on a scratch copy it leaves no files) → `.chatlib` in `.ts_ignore` (warn) → rules (research §9, K2a, Q2) → GitHub release lookup max once a day, 5 s timeout; flags `--offline`, `--online`, `--set-active <release>`, `--accept-fallback`. M1.6 pytest on fake folders in `tests\scratch\`, network faked, `pytest.ini` so `p2_test.py` isn't collected. M1.7 docs (design §5: `state.json`, `venv_root`, flags).

## Open questions
- First tag set (old list: design.md §9).
- Adding chats from other platforms (Character.AI etc.).

## Next steps
1. Build `chatlib.py` in milestones M1–M7 (design §5 "Build plan"), only on `dev-libraries\` and `tests\scratch\`; each starts with a short plan for user OK and ends in one commit. Starting point: `p2_test.py`. 1.0 runs it from this repo; no hard-coded repo paths, so the later release (L2) stays possible.
2. Go-live (step G), each part after user OK: read-only `check` on the real library, set `library_dir`, `init` there.
3. Skills. First check the old `tag-chats` skill, "Chat tags legend" doc and Claude memory "chat-tags": do they exist, status, purpose (only so they don't clash; they don't shape the new design). Then make `rename-chat`, `tag-chat` and `memory-update` (the chat reviews its own content and proposes thoughtful updates to the Claude memories); write `tag-conventions.md`; retire or replace the old ones.
4. TagStudio guide/cheatsheet from research (incl. attribute-value idea).
5. Rename and tag existing chats, one by one.
6. Later: TagStudio Claude Project (postponed: Projects bugged).

## Later (after 1.0)
- L1. Edit tags in TagStudio's window too: `sync` reads tag changes (F1) and chat tagging (F1a) back into `tags.json` / `chat.json`, using `ts_id` and a last-sync copy; user OKs each change. Also bring in tags chatlib doesn't manage yet (Favorite, Archived, TagStudio-only tags; C4).
- L2. Public release anyone can download and install: `AI Chats\` works without this repo (`chatlib.py` + `compat.json` + `settings.json` in a downloaded tools folder with the Python env and TagStudio source; paths in `settings.json`).
- L3. Tag colour, icon, hidden flag, category exclusions in `tags.json` (H3). Until then they're set in TagStudio's window and the script ignores them.
- L4. Backups (C5, open question): how many to keep, what to include, where.
