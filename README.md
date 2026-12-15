# Organizing AI chats with TagStudio

A personal project to organize hundreds of AI chats (Claude, Perplexity, Character.AI, others) with **tags instead of folders**, using [TagStudio](https://github.com/TagStudioDev/TagStudio), an open-source, tag-based file organizer.

> **Status: work in progress.** Research and design are done, and the TagStudio calls were tested on Windows and Linux (44/44 checks, with and without Qt). The main script, `chatlib.py`, is next. See [AI-NOTES.md](AI-NOTES.md) for the current state.

## How it works

1. Every chat becomes a small Windows internet shortcut (`.url` file), named after the chat title plus a short id, e.g. `[Vintage Story] KeyLock fork cleanup__04444444.url`. Double-clicking it opens the chat in the browser.
2. All shortcuts live in a folder opened as a **TagStudio library**, where chats are tagged, browsed and searched. Tags can have parents, aliases and shortened names, e.g. searching `Vintage Story` also finds chats tagged `RiftLauncher`.
3. A master list (`chat.json`) and a tag registry (`tags.json`) sit next to them. A script, `chatlib.py`, keeps the shortcuts and TagStudio's tags in step with that list. It writes through **TagStudio's own Python code**, not raw SQL, so it follows TagStudio's rules.
4. Inside a chat, two Claude skills do the work: `rename-chat` gives the chat a clear title (`[Main topic] session subtopics`), and `tag-chat` suggests tags and runs the script.

The design puts safety first:

- **Version check:** `chatlib.py check` refuses to write unless the installed TagStudio, the TagStudio source used by the script and the library's database version match exactly. Opening a library with different TagStudio code can silently migrate it; we tested this.
- **Backups and refresh:** every write backs up the library database first, then reminds you to refresh TagStudio.

## Repository layout

| Path | What |
| --- | --- |
| [AI-NOTES.md](AI-NOTES.md) | Project hub: goal, key decisions, state, open questions, next steps |
| [docs/design.md](docs/design.md) | Full design: decisions and why, rejected alternatives, file formats, history |
| [docs/tagstudio-research.md](docs/tagstudio-research.md) | TagStudio internals: tags, fields, search syntax, database versions, tested API calls |
| [docs/working-with-claude.md](docs/working-with-claude.md) | How the project is run with Claude, and my global rules for Claude |
| [CLAUDE.md](CLAUDE.md) | Project rules Claude Code loads automatically in this folder |
| [tests/](tests/) | `p2_test.py`, `p2_test2.py`: exercise every TagStudio call the script needs, on throwaway scratch libraries. Also the re-test after TagStudio updates. |
| `requirements.txt` | Python packages for the script and tests |
| `chatlib.py`, `compat.json`, `settings.json`, `skills/` | *Planned* (formats: [design.md §5](docs/design.md#file-formats-format-1-approved-2026-12-15)) |

Chat ids in the examples are made up.

## How this is made

**AI notice:** code written and project managed with help from AI. Directions/plan, reviews and testing by me.

The project is built with Claude (Claude Code and the Claude app). [docs/working-with-claude.md](docs/working-with-claude.md) explains the workflow and quotes my rules for Claude; [CLAUDE.md](CLAUDE.md) holds the project-specific ones. The notes are working notes written by Claude, so they say "the user" for me and contain my own paths.

## Running the tests

Requirements: Windows (Linux works too), **Python 3.14**, and the TagStudio source of the exact release you use. Currently: [v9.7.0 Pre-Release 1](https://github.com/TagStudioDev/TagStudio/releases/tag/v9.7.0-pr1).

1. Download that release's "Source code (zip)" and unzip it as `tagstudio-src\v9.7.0-pr1\` in the repo folder, so that `tagstudio-src\v9.7.0-pr1\pyproject.toml` exists.
2. From the repo folder:

   ```powershell
   py -3.14 -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   pip install --no-deps -e tagstudio-src\v9.7.0-pr1
   python tests\p2_test.py
   python tests\p2_test2.py
   ```

The tests create scratch libraries inside `tests\` and only ever delete folders that carry their own marker file. They never touch a real library. PySide6 is optional: without it, the tests use a small stand-in for the one Qt helper TagStudio's core imports.

## Licence

[GPL-3.0](LICENSE), the same as TagStudio, whose code this project imports.
