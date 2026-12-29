# Organizing AI chats with TagStudio

A personal project to organize hundreds of AI chats (Claude, Perplexity, Character.AI, others) with **tags instead of folders**, using [TagStudio](https://github.com/TagStudioDev/TagStudio), an open-source, tag-based file organizer.

> **Status: work in progress.** Research and design are done, and the TagStudio calls were tested on Windows and Linux (44/44 checks, with and without Qt). The main script, `chatlib.py`, is being built in milestones. Milestone M1, the version safety check `chatlib.py check`, is done. See [AI-NOTES.md](AI-NOTES.md) for the current state.

## How it works

1. Every chat becomes a small Windows internet shortcut (`.url` file), named after the chat title plus a short id, e.g. `[Vintage Story] KeyLock fork cleanup__04444444.url`. Double-clicking it opens the chat in the browser.
2. All shortcuts live in a folder opened as a **TagStudio library**, where chats are tagged, browsed and searched. Tags can have parents, aliases and shortened names, e.g. searching `Vintage Story` also finds chats tagged `RiftLauncher`.
3. A master list (`chat.json`) and a tag registry (`tags.json`) sit next to them. A script, `chatlib.py`, keeps the shortcuts and TagStudio's tags in step with that list. It writes through **TagStudio's own Python code**, not raw SQL, so it follows TagStudio's rules.
4. Inside a chat, two Claude skills do the work: `rename-chat` gives the chat a clear title (`[Main topic] session subtopics`), and `tag-chat` suggests tags and runs the script.

The design puts safety first:

- **Version check:** `chatlib.py check` refuses to write unless the installed TagStudio, the TagStudio source used by the script and the library's database version match exactly. The one exception: if only the app changed and the library's database didn't, you can confirm once that the script keeps using the last tested release, and every run then warns. Opening a library with different TagStudio code can silently migrate it; we tested this.
- **Backups and refresh:** every write backs up the library database first, then reminds you to refresh TagStudio.

## Repository layout

| Path | What |
| --- | --- |
| [AI-NOTES.md](AI-NOTES.md) | Project hub: goal, key decisions, state, open questions, next steps |
| [docs/design.md](docs/design.md) | Full design: decisions and why, rejected alternatives, file formats, history |
| [docs/tagstudio-research.md](docs/tagstudio-research.md) | TagStudio internals: tags, fields, search syntax, database versions, tested API calls |
| [docs/working-with-claude.md](docs/working-with-claude.md) | How the project is run with Claude, and my global rules for Claude |
| [CLAUDE.md](CLAUDE.md) | Project rules Claude Code loads automatically in this folder |
| [chatlib.py](chatlib.py) | The script. So far only `check` (milestone M1): it compares the installed TagStudio, the TagStudio source copy and its Python environment, and a library's database version, without changing the library (it records its daily release lookup in `state.json`; `--set-active` updates `settings.json`). The other commands follow in M2–M6. |
| [compat.json](compat.json) | TagStudio releases tested with the script |
| [settings.json](settings.json), [settings.example.json](settings.example.json) | This computer's settings (mine); the example is a template with placeholder paths. Formats: [design.md §5](docs/design.md#file-formats-format-1-approved-2026-12-15) |
| [tests/](tests/) | `p2_test.py`, `p2_test2.py`: exercise every TagStudio call the script needs, on throwaway scratch libraries. Also the re-test after TagStudio updates. `test_chatlib.py`: the script's own tests (pytest, settings in [pytest.ini](pytest.ini); `conftest.py` lets only one test run at a time use `tests\scratch\`). |
| `requirements.txt` | Python packages for the script and tests |
| `skills/` | *Planned*: the `rename-chat` and `tag-chat` Claude skills |

Chat ids in the examples are made up.

## How this is made

**AI notice:** code written and project managed with help from AI. Directions/plan, reviews and testing by me.

The project is built with Claude (Claude Code and the Claude app). [docs/working-with-claude.md](docs/working-with-claude.md) explains the workflow and quotes my rules for Claude; [CLAUDE.md](CLAUDE.md) holds the project-specific ones. The notes are working notes written by Claude, so they say "the user" for me and contain my own paths.

## Running the tests

Requirements: Windows 10 or 11 (the P2 tests also run on Linux; `chatlib.py` is tested only on Windows, and its Windows-only parts are marked `# Windows:` in the code), **Python 3.14**, and the TagStudio source of the exact release you use. Currently: [v9.7.0 Pre-Release 1](https://github.com/TagStudioDev/TagStudio/releases/tag/v9.7.0-pr1).

1. Download that release's "Source code (zip)" and unzip it as `tagstudio-src\v9.7.0-pr1\` in the repo folder, so that `tagstudio-src\v9.7.0-pr1\pyproject.toml` exists.
2. From the repo folder:

   ```powershell
   py -3.14 -m venv .venvs\v9.7.0-pr1
   .venvs\v9.7.0-pr1\Scripts\activate
   pip install -r requirements.txt
   pip install --no-deps -e tagstudio-src\v9.7.0-pr1
   python tests\p2_test.py
   python tests\p2_test2.py
   python -m pytest
   ```

The P2 tests create scratch libraries inside `tests\`, and `pytest` builds fake setups in `tests\scratch\` (with GitHub faked). Both only ever delete folders that carry their own marker file, and never touch a real library. PySide6 is optional: without it, the P2 tests use a small stand-in for the one Qt helper TagStudio's core imports.

To check a library without changing it, first put your own paths in `settings.json` (template: `settings.example.json`), then run `py -3.14 chatlib.py check --library <folder>`. Exit code 0 means OK and 3 means stopped; the report says why.

## Licence

[GPL-3.0](LICENSE), the same as TagStudio, whose code this project imports.
