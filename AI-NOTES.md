# AI-NOTES: chat organization with TagStudio

Hub file: read first each session. Details: [docs/design.md](docs/design.md) (full decisions, alternatives, file specs, history), [docs/tagstudio-research.md](docs/tagstudio-research.md) (TagStudio facts, P2 results, `check` design, Windows setup). Code reference: [tests/p2_test.py](tests/p2_test.py), [tests/p2_test2.py](tests/p2_test2.py). Project rules for Claude: [CLAUDE.md](CLAUDE.md) (`start context\` read-only, etc.); workflow + global rules copy: [docs/working-with-claude.md](docs/working-with-claude.md).

## Goal
Organize all AI chats (Claude, Perplexity, Character.AI, others; hundreds to thousands) with tags in **TagStudio** instead of folders. One `.url` file per chat in a TagStudio library; a script adds and tags them.

## Locations
- App: `C:\Users\damor\AppData\Local\Programs\TagStudio\` (v9.7.0-pr1 = app `9.7.0rc1`, DB 502, Python 3.14)
- Library: `C:\Users\damor\Desktop\Desktop Archive\AI Chats\`. **Don't touch until `check` exists and the user agrees.**
- Project: `C:\Users\damor\Desktop\Desktop Archive\IT\claude\TagStudio\` (this folder). Offline source: `tagstudio-src\v9.7.0-pr1\` (ignore `TagStudio-main\`). Venv: `.venv\`.

## Key decisions (why: docs/design.md §4)
- Titles `[Main topic] session subtopics`; no tags in titles.
- Tags live in `tags.json` (registry, master), `chat.json` (each chat's tags) and TagStudio, in TagStudio's format (names, aliases, shortened names, parents).
- `.url` files named `title__<8-char id>.url` (B1).
- Write to TagStudio through its own Python code (A3), never raw SQL. Calls: research §8.
- Rename = rename file + `update_entry_path` (I1); auto-relink unreliable (all `.url` files are 85 bytes).
- Version safety: `chatlib.py check` + `compat.json` + offline source per release; exact match or stop; no TagStudio import in `check` (I3, research §9).
- Files (format 1 approved 2026-12-15, design §5 "File formats"): `chat.json`, `tags.json` in the library; `compat.json` (tested releases, tracked) and `settings.json` (this computer's paths, tracked; plus `settings.example.json`) next to `chatlib.py`; `active` release kept in `settings.json`, after a TagStudio update `check` stops and offers to switch it (`--set-active`), only to a tested release (K1, K2a); `chatlib.py test` runs both P2 tests (real Qt + stand-in) and adds the release to `tested` only if all pass (K3b); `--library` overrides for one run; no env vars (G3). `file` key + fallback search by `__<8-char id>.url`, stop unless exactly 1 match (G1).
- Every write: `check`, back up `.TagStudio\`, write, remind user to refresh TagStudio (I4).
- Qt "both": PySide6 if it works, else stand-in helper (D1).
- Disambiguation: one parent; required (script-enforced) when tags share a name, e.g. `Mods (VS)` / `Mods (Minecraft)`; not needed for unique names (I5, J1 2026-12-15).
- Tags (2026-12-15): `tags.json` is the master (F1); in 1.0 `check` compares via `ts_id` (F1b, W1, design §5): a write that would overwrite a TagStudio edit stops and offers keep (fix `tags.json` by hand, re-run until clean) / overwrite (recommended) / cancel (no write, exit); harmless differences only print a note; each entry has readable `name` + parent and TagStudio's tag id `ts_id`, re-found by name + parent if ids break (F2); chats name ambiguous tags by display form, e.g. `"Mods (VS)"` (F3); all JSON files start with `"format": 1` so later layout changes are detected (F4). Tags for values you filter by (platform, language, topic: e.g. `C#` under parent `Language`); fields for free or one-off values (date, notes) (H1).
- Separate skills `rename-chat` and `tag-chat`. `chat.json` starts empty; chats add themselves.
- `.ts_ignore` empty in all libraries: json/script files get indexed (fine).
- Notes: this file is the hub; history = git commits (since 2026-12-14).
- Repo: one **public** GitHub repo as a show-off (https://github.com/IllMagnus/ai-chat-organizer-with-tagstudio), GPL-3.0 (TagStudio's licence; we import its code). Must work and make sense on its own (README). No private repo.
- Stand-in test run: env var `P2_FORCE_STANDIN=1` in both test scripts makes them skip Qt (2026-12-15).
- Commit messages: Conventional Commits, first line ≤72 chars (CLAUDE.md P7, 2026-12-15).
- Public repo hygiene: made-up chat ids (`04444444-…` to `44444444-…`, real titles kept); real data (library files, `start context\`) never committed; own paths in `settings.json` are fine (P3). Skills go in `skills/` to show the whole workflow. User reviews every commit; personal git email in commits accepted.

## Current state (2026-12-15)
- P1 research done.
- P2 tests 44/44 (research §8): Windows 11 (2026-12-15) with real Qt and with the stand-in; Linux (2026-12-14) with the stand-in only.
- Moved to Claude Code: AI-NOTES hub + `docs/` + `tests/`, README, LICENSE, requirements.txt, CLAUDE.md; commits up to 27a1d1d (pushed up to 108ea80).
- Windows env ready (2026-12-15): `.venv\` (Python 3.14.10, PySide6 6.11.2), TagStudio source installed editable (9.7.0rc1).
- File formats designed and approved (format 1, 2026-12-15): design §5. `chatlib.py` not started.

## Open questions
- First tag set (old list: design.md §9).
- `check`: on failed re-test of a new version, offer fallback to last working one (to design).
- `chatlib.py test`: how the new source copy gets imported (reinstall it into `.venv\` or point Python at it for that run only); decide when writing `chatlib.py`.
- Adding chats from other platforms (Character.AI etc.).

## Next steps
1. Write `chatlib.py` (`init`, `add`, `tag`, `untag`, `rename`, `sync`, `check`, `test`) from `p2_test.py`, plus `compat.json` and `settings.example.json`. 1.0 runs it from this repo; library path from `settings.json`; no hard-coded repo paths, so the later release (L2) stays possible.
2. `init` an empty `chat.json` in the library (after user OK).
3. Skills. First check the old `tag-chats` skill, "Chat tags legend" doc and Claude memory "chat-tags": do they exist, status, purpose (only so they don't clash; they don't shape the new design). Then make `rename-chat`, `tag-chat` and `memory-update` (the chat reviews its own content and proposes thoughtful updates to the Claude memories); write `tag-conventions.md`; retire or replace the old ones.
4. TagStudio guide/cheatsheet from research (incl. attribute-value idea).
5. Rename and tag existing chats, one by one.
6. Later: TagStudio Claude Project (postponed: Projects bugged).

## Later (after 1.0)
- L1. Edit tags in TagStudio's window too: `sync` reads tag changes (F1) and chat tagging (F1a) back into `tags.json` / `chat.json`, using `ts_id` and a last-sync copy; user OKs each change.
- L2. Public release anyone can download and install: `AI Chats\` works without this repo (`chatlib.py` + `compat.json` + `settings.json` in a downloaded tools folder with the Python env and TagStudio source; paths in `settings.json`).
- L3. Tag colour, icon, hidden flag, category exclusions in `tags.json` (H3). Until then they're set in TagStudio's window and the script ignores them.
