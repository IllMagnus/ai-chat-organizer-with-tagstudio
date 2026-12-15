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
- Tags live in `chat.json` + TagStudio only, in TagStudio's format (names, aliases, shortened names, parents).
- `.url` files named `title__<8-char id>.url` (B1).
- Write to TagStudio through its own Python code (A3), never raw SQL. Calls: research §8.
- Rename = rename file + `update_entry_path` (I1); auto-relink unreliable (all `.url` files are 85 bytes).
- Version safety: `chatlib.py check` + `compat.json` + offline source per release; exact match or stop; no TagStudio import in `check` (I3, research §9).
- Every write: `check`, back up `.TagStudio\`, write, remind user to refresh TagStudio (I4).
- Qt "both": PySide6 if it works, else stand-in helper (D1).
- Disambiguation: optional, one parent, only for generic repeated names (I5).
- Separate skills `rename-chat` and `tag-chat`. `chat.json` starts empty; chats add themselves.
- `.ts_ignore` empty in all libraries: json/script files get indexed (fine).
- Notes: this file is the hub; history = git commits (since 2026-12-14).
- Repo: one **public** GitHub repo as a show-off (https://github.com/IllMagnus/ai-chat-organizer-with-tagstudio), GPL-3.0 (TagStudio's licence; we import its code). Must work and make sense on its own (README). No private repo.
- Stand-in test run: env var `P2_FORCE_STANDIN=1` in both test scripts makes them skip Qt (decided 2026-12-15; not yet coded).
- Commit messages: Conventional Commits, first line ≤72 chars (CLAUDE.md P7, 2026-12-15).
- Public repo hygiene: made-up chat ids (`04444444-…` to `44444444-…`, real titles kept); real data (library files, `start context\`) never committed. Skills go in `skills/` to show the whole workflow. User reviews every commit; personal git email in commits accepted.

## Current state (2026-12-15)
- P1 research + P2 tests done in Claude's Linux workspace (44/44, stand-in Qt only).
- Moved to Claude Code: AI-NOTES hub + `docs/` + `tests/`, README, LICENSE, requirements.txt, CLAUDE.md; first commit pushed to the public GitHub repo (c9e8e06); second commit (13f711d) local, not pushed yet.
- 2026-12-15: `.venv\` created (Python 3.14.10), `requirements.txt` installed (PySide6 6.11.2), TagStudio source installed editable (9.7.0rc1, imports from `tagstudio-src\v9.7.0-pr1\src`). Tests not run; `chatlib.py` not started.

## Open questions
- **D2:** how `tags.json` identifies tags sharing a name (name + parent, or stored tag id).
- Exact formats of `chat.json`, `tags.json`, `compat.json`.
- Master for tags: `tags.json` or TagStudio? How they stay in step.
- First tag set (old list: design.md §9).
- `check`: on failed re-test of a new version, offer fallback to last working one (to design).
- Adding chats from other platforms (Character.AI etc.).

## Next steps
1. Add the `P2_FORCE_STANDIN=1` switch to both test scripts, then run `tests\p2_test.py` and `tests\p2_test2.py`, with real Qt and with the stand-in.
2. Decide D2; define the three JSON formats.
3. Write `chatlib.py` (`init`, `add`, `tag`, `untag`, `rename`, `sync`, `check`) from `p2_test.py`. First decide where it lives: in this repo only (run from here) or also copied into the library folder (design §2).
4. `init` an empty `chat.json` in the library (after user OK).
5. Skills. First check the old `tag-chats` skill, "Chat tags legend" doc and Claude memory "chat-tags": do they exist, status, purpose (only so they don't clash; they don't shape the new design). Then make `rename-chat`, `tag-chat` and `memory-update` (the chat reviews its own content and proposes thoughtful updates to the Claude memories); write `tag-conventions.md`; retire or replace the old ones.
6. TagStudio guide/cheatsheet from research (incl. attribute-value idea).
7. Rename and tag existing chats, one by one.
8. Later: TagStudio Claude Project (postponed: Projects bugged).
