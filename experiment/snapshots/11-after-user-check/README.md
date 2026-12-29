# Organizing AI chats with TagStudio

A personal project to organize hundreds of AI chats (Claude, Perplexity, Character.AI, others) with **tags instead of folders**, using [TagStudio](https://github.com/TagStudioDev/TagStudio), an open-source, tag-based file organizer.

> **Status: version 1.0 is built, tested only on made-up chats so far.** The script, `chatlib.py`, has all its commands. See [AI-NOTES.md](AI-NOTES.md) for the current state.

## How it works

1. Every chat becomes a small Windows internet shortcut (`.url` file), named after the chat title plus a short id, e.g. `[Vintage Story] KeyLock fork cleanup__04444444.url`. Double-clicking it opens the chat in the browser.
2. All shortcuts live in a folder opened as a **TagStudio library**, where chats are browsed and searched. Tags can have parents, aliases and shortened names, e.g. searching `"Vintage Story"` also finds chats tagged `RiftLauncher`, if that tag is under it.
3. A master list (`chat.json`) and a tag registry (`tags.json`) sit next to them. The script keeps the shortcuts and TagStudio's tags in step with these two files. It writes through **TagStudio's own Python code**, not raw SQL, so it follows TagStudio's rules.

What keeps your data safe:

- **Nothing you change in TagStudio is overwritten without asking.** The script stops, shows both sides, and tells you how to keep either one.
- **A backup before every write**, and `restore` to go back to it.
- **A write that is cut off** (crash, power cut, Ctrl+C) is finished by the next command that writes.
- **Version check:** the script refuses to write unless the installed TagStudio, the TagStudio source it uses and the library's database version match exactly. The one exception: if only the app changed and the library's database didn't, you can confirm once that the script keeps using the last tested release, and every run then warns. Opening a library with different TagStudio code can silently migrate it; we tested this.

## Setup (Windows 10 or 11; tested on 11)

You need [TagStudio v9.7.0 Pre-Release 1](https://github.com/TagStudioDev/TagStudio/releases/tag/v9.7.0-pr1) installed, [Python 3.14](https://www.python.org/downloads/), and this repo in a folder of its own.

1. From the same TagStudio release page, download "Source code (zip)" and unzip it as `tagstudio-src\v9.7.0-pr1\` in the repo folder, so that `tagstudio-src\v9.7.0-pr1\pyproject.toml` exists.
2. Copy `settings.example.json` over `settings.json` and fill in your paths, with `/` instead of `\`. `library_dir` is the folder for your chats, e.g. `"C:/Users/<you>/Documents/AI Chats"`; it needn't exist yet. `app_install_dir` is where TagStudio is installed.
3. Open PowerShell in the repo folder. This makes the Python environment the script needs (it downloads about 20 packages, 700 MB on the disk, a few minutes) and tests everything on throwaway libraries:

   ```powershell
   py -3.14 chatlib.py test
   ```

4. Make the library:

   ```powershell
   py -3.14 chatlib.py init
   ```

5. In TagStudio, open that folder with *File > Open/Create Library*.

`init` also works on a library you already have in TagStudio: it only adds what's missing and never overwrites anything.

## Daily use

Make a few tags first. `--category` shows a tag as a heading in TagStudio, `--shorthand` is its short name, `--parent` puts it under another tag:

```powershell
py -3.14 chatlib.py newtag Games --category
```

```powershell
py -3.14 chatlib.py newtag "Vintage Story" --shorthand VS --parent Games
```

```powershell
py -3.14 chatlib.py newtag Code
```

Add a chat with its link and a title. The habit here is `[Main topic] what it's about`:

```powershell
py -3.14 chatlib.py add https://claude.ai/chat/04444444-4444-4444-4444-444444444444 "[Vintage Story] KeyLock fork" --tag VS Code
```

For most links of Claude, Perplexity, Character.AI, ChatGPT and Gemini that's all. If the script can't tell which part of a link is the chat's id, it asks for `--id`, and for a website it doesn't know, for `--platform`. On Character.AI all your chats with one character have the same link, so there's one entry per character.

Change it later. A chat can be named by the start of its id (at least 4 characters; it's also at the end of the file name), its link, or its exact title:

```powershell
py -3.14 chatlib.py rename 04444444 "[Vintage Story] KeyLock fork cleanup"
```

```powershell
py -3.14 chatlib.py field 04444444 "Language=C#" "Date=2026-12-08"
```

```powershell
py -3.14 chatlib.py untag 04444444 Code
```

`tag` puts another tag on a chat. `remove 04444444` takes a chat off the list, with its file and its entry in TagStudio; the chat on its website stays. Deleting the file yourself doesn't do that: the next `sync` makes it again.

In PowerShell, put a title or text with a `$` in single quotes: `'[Shop] $100 budget'`.

If TagStudio is open while you do this, chatlib tells you what to do there. After tagging a chat or changing its fields, it's enough to select the chat again. After anything else (new or changed tags, and chats that were added, renamed or removed), reopen the library (*File > Open Recent*); a sync (Ctrl+R) isn't enough. You can keep working in TagStudio while a command runs: if you change the same thing, your change stays, and the next `sync` asks about it.

All commands, with their options: `py -3.14 chatlib.py --help`, and e.g. `py -3.14 chatlib.py add --help`. Every command that changes chats or tags also takes `--dry-run`, which shows what would happen and changes nothing. (`init`, `restore`, `check` and `test` don't have it.)

### Several tags with the same name

`Mods` for one game and `Mods` for another are two tags. Tell them apart with `--disambiguation`, the parent that is shown in brackets:

```powershell
py -3.14 chatlib.py newtag Mods --disambiguation "Vintage Story"
```

This one is shown as `Mods (VS)`, and you use that name for it everywhere.

### Many chats at once

`import` reads a table saved as CSV, e.g. from Excel. The first line names the columns: `url` and `title` are needed; `id`, `platform` and `tags` (separated by `;`) are optional (`link`, `name` and `tag` work too); every other column becomes a field. For example, save this as `chats.csv`:

```text
url,title,tags,Date
https://claude.ai/chat/14444444-4444-4444-4444-444444444444,[RiftLauncher] backup and restore,VS;Code,2026-12-10
https://claude.ai/chat/24444444-4444-4444-4444-444444444444,[Outbreak] worldbuilding sheet,,2026-12-11
```

```powershell
py -3.14 chatlib.py import chats.csv --dry-run
```

```powershell
py -3.14 chatlib.py import chats.csv
```

One mistake in the file and nothing is imported; the report names the lines. Chats that are in the list already stay as they are, so you can import a longer list later. `import` also reads `conversations.json` from [Claude's data export](https://support.claude.com/en/articles/9450526-export-your-claude-data), but that part was built from descriptions and never tried with a real export.

### Editing by hand

You can edit `tags.json` and `chat.json` in the library yourself, e.g. to give a tag another alias, parent or name. Then:

```powershell
py -3.14 chatlib.py sync
```

Chats and tags are named in these files as TagStudio shows them, e.g. `Mods (VS)`. So if you rename a tag in `tags.json`, or change the shortened name that others show in brackets, use the new names in `chat.json` too; `sync` tells you if you forgot one. A tag you delete there stays in TagStudio; delete it there too if you want. If you delete a chat there, `sync` asks before it deletes the chat's file and its entry in TagStudio; `remove` does it in one step.

### If you change something in TagStudio or Explorer

The two files are the master. Tags and fields that only exist in TagStudio, like *Favorite*, are yours and stay. But if you change something there that the script manages (say you take a tag off a chat), or rename or move one of its files in Explorer, the next `sync` stops and shows both sides. It says how to keep your change: a command, or, for a change to a tag itself, what to write in `tags.json`. And it prints the command that overwrites your change. To overwrite everything in one step, without being asked first: `sync --overwrite all`. The report then lists what was overwritten, and `restore` goes back. Only chats that are missing in `chat.json` are never deleted that way. For now, each change you want to keep is a command of its own. So if you want to tag many chats at once, don't do it in TagStudio: use `import`, or edit `chat.json`.

### Going back

Without a name, `restore` lists the backups, the newest first:

```powershell
py -3.14 chatlib.py restore
```

With a name from that list it puts TagStudio's database, `chat.json` and `tags.json` back as they were just before that command wrote. What you did in TagStudio since then, also favorites and tags of your own, is undone, too. TagStudio must be closed for that. A restore can itself be undone: it makes a backup first, and prints its name.

- The files in `chats\` aren't in the backups, so run `sync` afterwards: it asks about files that were renamed since, and names the files of chats that were added since (add those again with `add`).
- A backup made just before a `sync` already has the edits by hand that you ran it for. To undo these too, add `--without-edits`.
- Go back only with `restore`, not by copying files out of a backup yourself: the script's own record of the last write has to go back with them.

The backups are small zip files, one per write, in `.chatlib\backups\` in your library. The script never deletes them; `check` tells you when they pass 1 GB.

### Searching in TagStudio

| You want | Type |
| --- | --- |
| Everything under a tag | `"Vintage Story"` or `VS` (names with spaces need quotes) |
| One of several tags with the same name | `"Mods (VS)"` |
| Two tags together, either one, one without the other | `VS Code`, `VS OR Code`, `VS NOT Code` |
| Chats without tags | `special:untagged` |
| A word in the title | `path:keylock` (write it in small letters) |
| A topic in brackets | `path:"[Vintage Story]"` |
| A field | `field:c#[name=language]` |

### When TagStudio gets an update

Don't install it yet. Download the new release's source as in step 1 of the setup and run `py -3.14 chatlib.py test <release>`, e.g. `test v9.8.0`. If everything passes, install the new TagStudio, open your library in it once, and run the `check --set-active` command that `test` printed. If something fails, stay with the old TagStudio for now. After an update that changed the database, `restore` can't use the backups from before it with the new TagStudio; it then says how to go back. `check` looks for new releases once a day:

```powershell
py -3.14 chatlib.py check
```

## Repository layout

| Path | What |
| --- | --- |
| [AI-NOTES.md](AI-NOTES.md) | Project hub: goal, key decisions, state, open questions, next steps |
| [docs/design.md](docs/design.md) | Full design: decisions and why, rejected alternatives, file formats, history |
| [docs/tagstudio-research.md](docs/tagstudio-research.md) | TagStudio internals: tags, fields, search syntax, database versions, tested API calls |
| [docs/working-with-claude.md](docs/working-with-claude.md) | How the project is run with Claude, and my global rules for Claude |
| [CLAUDE.md](CLAUDE.md) | Project rules Claude Code loads automatically in this folder |
| [chatlib.py](chatlib.py) | The script, one file |
| [compat.json](compat.json) | TagStudio releases tested with the script |
| [settings.json](settings.json), [settings.example.json](settings.example.json) | This computer's settings (mine); the example is a template with placeholder paths. Formats: [design.md §5](docs/design.md#file-formats-format-1-approved-2026-12-15) |
| [tests/](tests/) | `p2_test.py` to `p2_test4.py`: what `chatlib.py test` runs, on throwaway libraries. `test_*.py`: the script's own tests (pytest) |
| [experiment/](experiment/) | From the second milestone on, Claude built version 1.0 alone, as an experiment: its rules, a log of every choice, the made-up test library and the speed measurements |
| `requirements.txt` | Tools for the script's own tests |
| `skills/` | *Planned*: Claude skills that rename and tag a chat from inside it |

Chat ids in the examples are made up.

## How this is made

**AI notice:** code written and project managed with help from AI. Directions/plan, reviews and testing by me.

The project is built with Claude (Claude Code and the Claude app). [docs/working-with-claude.md](docs/working-with-claude.md) explains the workflow and quotes my rules for Claude; [CLAUDE.md](CLAUDE.md) holds the project-specific ones. The notes are working notes written by Claude, so they say "the user" for me and contain my own paths.

## Running the tests

After the setup above, from the repo folder:

```powershell
.venvs\v9.7.0-pr1\Scripts\python -m pip install -r requirements.txt
```

```powershell
.venvs\v9.7.0-pr1\Scripts\python -m pytest
```

They take one to two minutes with all processor cores busy, work only in `tests\scratch\`, and never touch a real library, the installed TagStudio or the internet. Only folders with the tests' own marker file are ever deleted. `p2_test.py` and `p2_test2.py` also ran on Linux; everything else, `chatlib.py` included, is tested only on Windows, and its Windows-only parts are marked `# Windows:` in the code.

## Licence

[GPL-3.0](LICENSE), the same as TagStudio, whose code this project imports.
