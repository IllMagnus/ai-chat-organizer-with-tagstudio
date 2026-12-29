# Review of the documents (M7)

Independent agent, comparing every document with the program. 34 findings (DF1 to DF34). Line numbers are those of its copy, 2026-12-23 18:45.

## DF1. After a cut-off write, chatlib says "delete that file", and the only file it names is chat.json

- Severity: data-loss
- Where: chatlib.py:2864 (way_out; line 2875 in the main project at 19:05), printed from lines 3144 and 2986; README.md:17. (All line numbers are from my copy.)
- What happened: I cut off a `rename` halfway, edited chat.json by hand and ran `sync`. Exit 3: "The last write (`rename`, ...) was cut off, and chat.json was edited since, so chatlib can't finish it. To go on without finishing that write: delete that file, then run `sync`." The file it means is .chatlib/unfinished.json, but it names only chat.json. I deleted chat.json as told: the same message came again, and once more after `init` had made an empty chat.json. My hand edit was in no backup. The same advice appears when chat.json is saved in an editor while a command runs ("chat.json was edited while chatlib was working, so your edit is kept ... delete that file"). No document covers this. README:17 only says a cut-off write "is finished by the next command".
- Suggested fix: Program: "To go on without finishing that write: delete {full path of unfinished.json} (not chat.json or tags.json), then run `sync`." Add a test that the message names unfinished.json. README:17: "... is finished by the next command that writes (`check` only warns). If you edit `chat.json` or `tags.json` before that, chatlib stops: then delete `.chatlib\unfinished.json` in the library, nothing else, and run `sync`."

## DF2. Every command silently deletes things in .chatlib named backup-*, new-*, restore-* or *.tmp

- Severity: data-loss
- Where: chatlib.py:1343-1355 (called at 1337); docs/design.md:225-226; README.md never mentions .chatlib
- What happened: I copied `.chatlib/backups` to `.chatlib/backup-copy` and chat.json to `.chatlib/backup-chat.json`, as a careful user might. The next `field` command deleted both without a word. `sync --dry-run` did the same to a folder `backup-mine`, although README:80 says --dry-run "changes nothing". design.md only mentions "short-lived temp files" in that folder.
- Suggested fix: design.md:226 and README "Going back": "`.chatlib\` is chatlib's own folder: keep nothing of yours in it. Anything there named `backup-*`, `new-*`, `restore-*` or `*.tmp` counts as a temp file and is deleted by the next command, also with `--dry-run`. Copy backups to another place." Safer in the program too: temp names nobody would pick, e.g. `chatlib-tmp-*`, and no clean-up in a dry run.

## DF3. Backups from before a TagStudio update can't be restored, and nothing says what to do

- Severity: stuck
- Where: chatlib.py:3682-3684; README.md:126-132 and 146-152; docs/design.md:243
- What happened: I simulated an update that changes the database (502 to 503) and restored a backup from before it. Exit 3: "can't be restored, so nothing was changed: its database is version 502, but the active TagStudio release uses 503". That happens to every earlier backup after such an update. Neither the message nor any document gives a way out. There is one, and I tested it in the simulation: go back to the old TagStudio, run `check --set-active <old release>` (it reports STOPPED because of the newer database, but the switch is saved), then `restore` works.
- Suggested fix: README, "When TagStudio gets an update": "If the new release changed the database, `restore` can't use backups from before the update. To go back to one: reinstall the old TagStudio, run `check --set-active <old release>` (it still says STOPPED, that's fine), then `restore <name>`." Put the same in the message and in design.md's `restore` bullet.

## DF4. The header of p2_test.py teaches a setup that no longer works

- Severity: stuck
- Where: tests/p2_test.py:9-21 (still so in the main project); docs/tagstudio-research.md:157-167 (rewritten there at 18:49)
- What happened: It says `pip install -r requirements.txt`, then `pip install --no-deps -e tagstudio-src\v9.7.0-pr1`, "full steps in README.md". requirements.txt now holds only pytest, pytest-xdist and psutil: none of the 11 packages TagStudio's code needs. The README no longer has these steps. `chatlib.py test` wouldn't repair such an environment: for a stand-in with only TagStudio's install record, `verify_venv` answered "TagStudio 9.7.0rc1, installed from that source", so `test` would go straight to scripts that can't load their packages.
- Suggested fix: Header: "How to run, from the project root: `py -3.14 chatlib.py test` makes the environment and runs all four P2 scripts. One by one: `.venvs\v9.7.0-pr1\Scripts\python tests\p2_test.py`, then p2_test2.py (it copies this script's library), p2_test3.py, p2_test4.py." Better still, `verify_venv` also checks that the core packages are there.

## DF5. --dry-run and --overwrite aren't on every command that writes

- Severity: wrong
- Where: README.md:80; docs/design.md:244
- What happened: README: "Every command that writes also takes `--dry-run`, which shows what would happen and changes nothing." design.md: "Every command that writes has `--dry-run` and `--overwrite CODE`." I ran `init --dry-run`, `restore x --dry-run`, `test --dry-run` and `init --overwrite abcd`: all ended with "unrecognized arguments", exit 2.
- Suggested fix: README: "Every command that changes chats or tags also takes `--dry-run`: it shows what would happen and changes no chats or tags. (`init`, `restore`, `check` and `test` don't have it.)" design.md: "Every command that changes chats or tags has `--dry-run` and `--overwrite CODE`; `init`, `restore`, `check` and `test` don't."

## DF6. design.md says `check` finds edits made in TagStudio; it doesn't look at them

- Severity: wrong
- Where: docs/design.md:202, 203, 206, 429; AI-NOTES.md:26 (rewritten in the main project meanwhile)
- What happened: 202: "`check` compares via `ts_id` (F1b), so `sync` never silently overwrites them". 429: "`check` stops before overwriting a TagStudio edit (W1)". I renamed a tag in TagStudio: `check` said "Result: OK", exit 0, while `sync` stopped with a question. Lines 203 and 206 are also from before W1 was built: "the user copies it into `tags.json` / `chat.json` by hand", "**overwrite with `tags.json`** (recommended)", "Exact flags: when writing `chatlib.py`."
- Suggested fix: 202: "... are not read back, but every command that writes first compares TagStudio with `last-sync.json` and our files (F1b), so nothing is overwritten silently. `check` doesn't look at tags: it can say OK while `sync` would stop." 203: "**keep TagStudio's** (the report prints the command, or what to write in `tags.json`), **overwrite** (recommended only if you don't know the changes), or do nothing". 206: "exit code 4; the choice is passed on the re-run with `--overwrite <code>`." 429: "..., and a write stops before overwriting a TagStudio edit (W1)."

## DF7. G1 promises a stop, but a missing file is simply made again

- Severity: wrong
- Where: docs/design.md:299 and 121; AI-NOTES.md:22 (all still so in the main project)
- What happened: design.md: "anything other than exactly 1 match → stop (G1)". AI-NOTES: "stop unless exactly 1 match (G1)". I deleted a chat's `.url` file and ran `sync`: "NOTE ... its file was missing, so it's made again", "Result: done", exit 0. By the code, only several files with the same link stop it. Line 121 says "`sync` asks about every change made outside chatlib", but a chat whose TagStudio entry alone was removed was also "added again" without a question.
- Suggested fix: 299: "... searches `chats/` for the short id and for the chat's link inside the file. One match: used (a renamed file is asked about). None: the file is made again, or asked about if the TagStudio entry is gone too. Several: stop (G1)." 121, add: "Only noted, not asked: a file or an entry that is missing alone; it's made again." AI-NOTES:22: "`file` key + search by short id and link; missing → made again, several → stop (G1)".

## DF8. AI-NOTES "Key decisions": the lines that are wrong now

- Severity: wrong
- Where: AI-NOTES.md:22, 23, 26, 28, 31, 34, 36, 37
- What happened: Still wrong in the main project at 19:05: line 22 "runs both P2 tests (real Qt + stand-in)" (there are four scripts, as the new venv line says) and "stop unless exactly 1 match (G1)" (DF7). Line 34 (35 there): "made-up chat ids (`04444444-…` to `44444444-…`, real titles kept)": 282 of the 287 chats in experiment\AI Chats have other ids, such as `00000001-4444-4444-4444-444444444444` and `Px0151MadeUpIdForTests`. Also the new W1 line there, "keep (the report prints the command)", isn't true for changed tags (DF10).
Wrong in my copy, corrected in the main project since: 23 "remind user to refresh TagStudio", 26 "`check` compares via `ts_id`", 28 "`.ts_ignore` empty in all libraries", 31 "in both test scripts", 36 "`library_dir` stays empty until go-live", 37 "into `.chatlib\backups\<time>\`".
- Suggested fix: 22: "`chatlib.py test` runs the four P2 scripts twice (real Qt, stand-in)" and the G1 text of DF7. 34/35: "made-up chat ids (`04444444-…` to `44444444-…` in docs and tests; `0000….-4444-…` and `…MadeUpIdForTests` in `experiment\AI Chats\`)". W1 line: "keep (the report prints the command, or what to write in `tags.json`)". CLAUDE.md TS5 gives the same id range; changing that needs the user's OK.

## DF9. `library_dir` "stays empty until go-live" is no longer true

- Severity: wrong
- Where: docs/design.md:106, 171, 218, 363 (sample), 374, 424; against experiment/RULES.md:23 and the main project's settings.json
- What happened: 374: "`null` until go-live (step G), then `C:/Users/damor/Desktop/Desktop Archive/AI Chats`. While it's `null`, write commands without `--dev` or `--library` refuse to run (R3)." The main project's settings.json has `"library_dir": "experiment/AI Chats"`, as RULES.md L1 asks. So a command without a flag now writes into the experiment's library instead of refusing.
- Suggested fix: 374: "`library_dir`: since the experiment the stand-in library `experiment/AI Chats`; from go-live (step G) `C:/Users/damor/Desktop/Desktop Archive/AI Chats`. If it's `null`, write commands without `--dev` or `--library` refuse to run (R3)." In 106, 171, 218 and 424 write "doesn't point to the real library until go-live" instead of "stays empty" / "empty".

## DF10. For a changed tag there's no "exact command", and the printed advice alone leads to an error

- Severity: wrong
- Where: README.md:124; chatlib.py:2415-2426
- What happened: README: the next `sync` "stops and shows both sides, with the exact command for keeping your change and the one for overwriting it." That's true for tags on a chat. But I renamed the tag Code to Programming in TagStudio, and `sync` printed only: "to keep the first: in tags.json, give this tag "name": "Programming"". I did exactly that. The next `sync` stopped with exit 3: "chat.json: 1 chat uses the tag 'Code', which isn't in tags.json".
- Suggested fix: README: "... stops and shows both sides. It prints the command that overwrites your change, and how to keep it: a command, or, for a change to a tag itself, what to write in `tags.json`." Program, for a changed name: "in tags.json, give this tag "name": "Programming", and in chat.json change "Code" to "Programming" (1 chat)".

## DF11. Searching "Mods (VS)" works only for tags made with `newtag`

- Severity: wrong
- Where: README.md:139 and 112-120; chatlib.py:3451-3452
- What happened: README's search table promises `"Mods (VS)"` for "One of several tags with the same name". I added a tag Saves with the disambiguation Vintage Story to tags.json by hand, as "Editing by hand" allows, and ran `sync`: `"Saves (VS)"` finds nothing. Only `newtag` adds the shown name as an alias. I then changed the shortened name VS to VSt by hand: `"Mods (VSt)"` finds nothing, only the old `"Mods (VS)"` does. That change also renames every tag shown with it, so chat.json has to follow. README:120 only mentions renaming a tag.
- Suggested fix: README:120: "If you rename a tag in `tags.json`, or change the shortened name that other tags show in brackets, use the new names in `chat.json` too; `sync` tells you if you forgot one. A tag with a disambiguation also needs its shown name, e.g. `Mods (VS)`, among its aliases: TagStudio's search finds it by that name only then (`newtag` does this for you)." Or let `sync` keep that alias itself.

## DF12. The fingerprint guard (X12) is documented as active, but compat.json has no fingerprint

- Severity: wrong
- Where: compat.json (main project too, at 19:05); docs/design.md:343-347 and 355; docs/m1-review.md:7 and 46; chatlib.py:3885
- What happened: design.md's sample shows `"fingerprint": "a1a23617318067a2b909751f57b757da"` under runs of 2026-12-15 with 44/44. The real file has runs of 2026-12-23 with 80/80 and no fingerprint. Without that key `check` compares nothing, so a main-branch copy with the same version number still passes, which X12 was meant to stop. m1-review.md:46 contradicts itself: "an optional key `fingerprint`, so the format number stays 1" and "This needs a format change".
- Suggested fix: Run `py -3.14 chatlib.py test` once more with the final chatlib.py; it writes the key (the value in the sample is right for this source copy). Then copy the real entry into design.md. m1-review.md:46, end: "a main-branch snapshot with the same version passed before. `chatlib.py test` records it."

## DF13. design.md both forbids and allows editing chat.json and tags.json by hand

- Severity: wrong
- Where: docs/design.md:113, 194 against 245, 270 and README.md:114; also 218 and 232
- What happened: 194: "Written by: `chatlib.py` only (via the `tag-chat` skill), not edited by hand, so it stays valid." 113: "`tags.json` and `chat.json` are written only by `chatlib.py`, so every change needs a command." But 270: "`settings.json`, `chat.json` and `tags.json` may also be edited by hand; `sync` then brings TagStudio in line", and the README has a section on it. Two smaller ones: 218 "chatlib writes it only through `check --set-active`", but `init` makes a missing settings.json (235); 232 "Made, renamed and removed by `sync` / `rename`", but `add`, `import` and `remove` do it too.
- Suggested fix: 194: "Written by: `chatlib.py`. May be edited by hand; every command checks it first, and `sync` carries the edit over." 113: "Commands are safer than editing by hand, which also works (then `sync`)." 218: "chatlib writes it only through `check --set-active`, and `init` if it's missing." 232: "Made, renamed and removed by the commands that write (`add`, `import`, `rename`, `remove`, `sync`); don't edit it by hand."

## DF14. chatlib doesn't say when it runs without Qt

- Severity: wrong
- Where: docs/design.md:98; docs/tagstudio-research.md:78; chatlib.py:1542, 1597-1602
- What happened: D1 in both documents: "if it's missing or broken use a small stand-in helper and say so". I blocked PySide6 and ran `rename`: normal output, not a word about it. The program stores "stand-in" but never prints it. Only the P2 scripts print "Qt mode".
- Suggested fix: Either add a line to the report ("NOTE  real Qt can't be loaded, so chatlib uses its stand-in"), or change both texts to "use a small stand-in helper (the P2 scripts say which one they used)".

## DF15. The C5i row still describes one backup folder per write

- Severity: wrong
- Where: docs/design.md:108, against 124 and 226
- What happened: 108: "the database (...), `chat.json` and `tags.json` into `.chatlib\backups\<time>\`. Nothing is deleted." The program writes one zip per write, e.g. `2026-12-23_185143.054Z_import.zip`, with last-sync.json in it too. Row 124 says "instead of a folder".
- Suggested fix: 108: "Before each write: the database (SQLite's backup method, as TagStudio's own backup uses), `chat.json`, `tags.json` and `last-sync.json` into one zip, `.chatlib\backups\<UTC time>_<command>.zip` (see "Backups (M3)" below). Nothing is deleted."

## DF16. "No bulk import needed", although `import` exists

- Severity: wrong
- Where: docs/design.md:94, 142 and 453
- What happened: 94: "Start empty. Each chat adds itself ... | No bulk import needed. Other platforms decided later." 142 lists "Bulk import (claude.ai data export, ...)" as rejected: "Not needed: chats add themselves one by one." M5 built `import` for CSV tables and Claude's data export, and `add` takes other platforms with `--id` and `--platform`. 453 still asks "How to add chats from other platforms".
- Suggested fix: 94: "Start empty. Each chat adds itself when the user asks inside it; `import` (M5) adds many at once from a table or an export." 142, add: "Built in M5 after all, as `import`." 453: "How to get the ids and links of chats on other platforms (`add --id --platform` and `import` take them)".

## DF17. The research notes still say a refresh is enough

- Severity: wrong
- Where: docs/tagstudio-research.md:75 and 115 (still open in the main project; its line 150 and design.md:63, 99, 149 were corrected there at 18:49)
- What happened: 75: "no detection. After any write, the script just **reminds the user to refresh** TagStudio." 115: "**P2-5. Refresh is safe.**" Section 11 of the same file (173) says an open window needs the library reopened, and that a sync then silently refuses up to 1,000 new files. chatlib does detect an open library and prints "A sync (Ctrl+R) isn't enough".
- Suggested fix: 75, add: "Replaced 2026-12-23: chatlib says to *reopen the library*, and only when TagStudio has it open (§11)." 115: "**P2-5. TagStudio's own refresh keeps what chatlib added** when the library is opened after the write: ... For a window that was open meanwhile, see §11."

## DF18. The README doesn't say that a restore leaves the files out, or where the backups are

- Severity: confusing
- Where: README.md:126-132
- What happened: README: "with a name from that list it goes back to it." I added one chat, renamed another, and restored the backup from before. chat.json and TagStudio went back, the `chats` folder didn't. `sync` then stopped with exit 4 about the renamed file. The added chat was only a NOTE ("1 .url file in chats/ in no chat of chat.json") and had to be added again. The README also never says where the backups are, or that they're kept forever.
- Suggested fix: "Without a name, `restore` lists the backups; with a name from that list it puts TagStudio's database, `chat.json` and `tags.json` back as they were. TagStudio must be closed for that. The files in `chats\` aren't in the backups, so run `sync` afterwards: it asks about files renamed since, and names files of chats added since (add those again with `add`). A restore can itself be undone: it makes a backup first. The backups are small zips in `.chatlib\backups\` in the library. chatlib never deletes them; `check` tells you when they pass 1 GB."

## DF19. A new user who hasn't filled in library_dir is told it stays empty

- Severity: confusing
- Where: chatlib.py:449 and 4357 (4381 in the main project), docstring line 16; against README.md:25
- What happened: With `library_dir` null, as in settings.example.json, `init` prints "No library chosen: settings.json -> library_dir stays empty until go-live (step G). Use --dev or --library <folder>." (exit 2). `check` says the same in its SKIP line. README step 2 says to fill it in, and "go-live (step G)" is a step of this project's own plan that a README reader can't know.
- Suggested fix: 449: "No library chosen: fill in library_dir in settings.json (README, Setup, step 2), or add --library <folder> or --dev." 4357: "library: none chosen (settings.json -> library_dir is empty); --library <folder> or --dev checks one".

## DF20. Labels with two meanings: A1-A3, K1-K3, L1-L4, W1, R1-R7, S1-S6, T1-T2

- Severity: confusing
- Where: experiment/RULES.md:23-71 and experiment/tagstudio-facts.md (linked from docs/tagstudio-research.md:171), against design.md, AI-NOTES.md, chatlib.py and tests
- What happened: A3 is TagStudio's own Python code (design.md:88) and also "Search finds the right chats" (RULES.md:55). K1, K2a, K3b are about `active` and `test` (design.md:376, 215); RULES.md's K1-K3 are "Files are the memory", "Log first", "STATE.md is updated". L1-L4 are plans after 1.0 (AI-NOTES:67-70) and also the experiment's limits (RULES.md:23-26); design.md:51 and 218 write a bare "L2". W1, R1-R7 and S1-S6 are design decisions and also facts in tagstudio-facts.md: tests/test_tagstudio.py:385 says "facts W1", chatlib.py means the conflict rule. T1 and T2 are tests in p2_test2.py and also facts. chatlib.py:2732 cites "(A8h)", which only RULES.md defines, while "A3" in the same file is design.md's.
- Suggested fix: Give the experiment its own prefix, as EE and EEM have: EA, EK, EL, EV in RULES.md and FW, FT, FR, FS in tagstudio-facts.md, and update the references (also in tests and chatlib.py:2732). Smaller: one line at the top of both files, "The labels here are this file's own; elsewhere write e.g. RULES A8h or facts W1", and that form in chatlib.py:2732.

## DF21. `newtag` takes over a tag TagStudio already has; no document says so, and its advice can't be followed

- Severity: confusing
- Where: chatlib.py:2306-2313 and 2426; docs/design.md:112 and 242
- What happened: TagStudio already had a tag Cooking with the alias Recipes. `newtag Cooking` stopped (exit 4): "to keep the first: in tags.json, give this tag "aliases": ["Recipes"]". But the tag isn't in tags.json yet, because nothing was written. `newtag Cooking --alias Recipes` works, says only "Result: done", and the next `sync` asked about the chat that had the tag in TagStudio. design.md:112 says bringing such tags in comes "after 1.0 (AI-NOTES L1)".
- Suggested fix: design.md:242 and the README: "If TagStudio already has a tag of that name, `newtag` takes it over instead of making a second one. Give the same aliases, parents and shortened name as there, or it asks. `sync` then asks about the chats that have it." 112: "Bringing them in: `newtag` with the same name; automatically after 1.0 (AI-NOTES L1)." Message: print the `newtag` command with the missing options.

## DF22. The README doesn't say how to add chats from Perplexity or Character.AI

- Severity: confusing
- Where: README.md:3, 58-62, 94; chatlib.py:3217-3221
- What happened: The README promises "Claude, Perplexity, Character.AI, others", calls the columns `id` and `platform` "optional", and never mentions `--id` or `--platform`. `add https://character.ai/chat/abcDEF123 "[Roleplay] test"` and a `www.perplexity.ai/search/...` link both stopped (exit 2): "The chat's id can't be read from ...: add --id <id>". An import with such a link gives the same advice, but `import` has no `--id`.
- Suggested fix: README, after the `add` example: "Links without a long id (Character.AI, some Perplexity links) also need `--id` with the part of the link that is different for every chat. For a site chatlib doesn't know, add `--platform NAME`." README:94: "`id` and `platform` are only needed for such links". In an import the message should say "fill in the column id".

## DF23. The samples of chat.json and tags.json don't fit together

- Severity: confusing
- Where: docs/design.md:286 and 309-311
- What happened: I put both samples through chatlib's own checks: "chat.json: 1 chat uses the tag 'Code', which isn't in tags.json". The sample tag Mods has `"aliases": []`, although 242 says such a tag gets its shown name as an alias.
- Suggested fix: Add as the last tag, so "The third tag's display form is `Mods (VS)`" stays true: `{ "name": "Code", "shorthand": null, "aliases": [], "parents": [], "disambiguation": null, "category": false, "ts_id": 1005 }`. Give Mods `"aliases": ["Mods (VS)"]`.

## DF24. The README never shows `tag` and `remove`, nor what deleting things yourself does

- Severity: minor
- Where: README.md:64-76 and 112-120
- What happened: Someone who wants a chat gone will probably delete its `.url` file. The next `sync` makes it again ("its file was missing, so it's made again"). A tag deleted from tags.json stays in TagStudio ("TagStudio keeps the tag itself: Saves (VS)"). The README mentions neither, and neither command.
- Suggested fix: "Change it later": "`tag` puts another tag on a chat. `remove 04444444` takes a chat off the list, with its file and its entry in TagStudio; the chat on its website stays. Deleting the file yourself doesn't do that: `sync` makes it again." "Editing by hand": "A tag you delete there stays in TagStudio; delete it there too if you want."

## DF25. Places that still count two or three P2 scripts

- Severity: minor
- Where: docs/design.md:7; pytest.ini:2-3; tests/p2_test3.py:3 and 7-8; tests/p2_test.py:20 (AI-NOTES.md:22: see DF8)
- What happened: There are four since M6, and `chatlib.py test` runs them all. design.md:7: "`../tests/p2_test.py`, `../tests/p2_test2.py`: working examples of every TagStudio call the script needs; also the re-test for TagStudio updates" (line 164 of the same file names all four). pytest.ini: "The P2 scripts (tests/p2_test.py, tests/p2_test2.py) are standalone scripts". p2_test3.py: "Standalone like the other two" and "only when all three scripts pass".
- Suggested fix: design.md:7: "`../tests/p2_test.py` to `../tests/p2_test4.py`: ...". pytest.ini: "(tests/p2_test.py to p2_test4.py)". p2_test3.py: "Standalone like p2_test.py and p2_test2.py" and "only when all four scripts pass". p2_test.py:20: "... tests\p2_test3.py and tests\p2_test4.py".

## DF26. "The P2 scripts also run on Linux" is known only for the first two

- Severity: minor
- Where: README.md:191
- What happened: compat.json has one Linux run, 44/44 on 2026-12-14: p2_test.py and p2_test2.py. design.md:164 says p2_test3.py and p2_test4.py ran "on Windows".
- Suggested fix: "`p2_test.py` and `p2_test2.py` also ran on Linux; everything else, `chatlib.py` included, is tested only on Windows, and its Windows-only parts are marked `# Windows:` in the code."

## DF27. Small inaccuracies in the README, and the test count in design.md

- Severity: minor
- Where: README.md:10, 20, 26, 64; docs/design.md:165
- What happened: 10: "searching `Vintage Story`": without quotes TagStudio finds nothing (tested; the table at 138 has it right). 20: "Setup (Windows 10 or 11)", while design.md:234 adds "tested on 11". 26: "about 25 packages ... a minute or two": the 11 core packages bring 20 in all, and the program itself says "installing 11 packages (a few minutes)"; 700 MB is right (713 measured). 64: "the start of its id" needs at least 4 characters: `untag 044 VS` gave "No chat in chat.json fits '044'", with no hint why. design.md:165: "M6: 620 pass", but 628 tests are collected now (STATE.md says 624).
- Suggested fix: 10: "searching `"Vintage Story"` (with the quotes) also finds chats tagged `RiftLauncher`, if that tag is under it". 20: "Setup (Windows 10 or 11; tested on 11)". 26: "about 20 packages, 700 MB on the disk, a few minutes". 64: "the start of its id (at least 4 characters; it's also at the end of the file name)"; the same in `--help`. 165: update the number at the very end, or leave it out.

## DF28. "Every other column becomes a field" isn't true for link, name and tag

- Severity: minor
- Where: README.md:94; docs/design.md:237; `import --help`; chatlib.py:3495
- What happened: A table with the columns `url,title,Name,Date` stopped with "The table has two columns for title", exit 2. The program reads `link`, `name` and `tag` as other names for url, title and tags. Nothing says so.
- Suggested fix: README:94: "`url` and `title` are needed; `id`, `platform` and `tags` (separated by `;`) are optional (`link`, `name` and `tag` are read as url, title and tags); every other column becomes a field." Same in design.md and --help.

## DF29. The order of `check` and the restart is outdated

- Severity: minor
- Where: docs/design.md:247; chatlib.py:10-12
- What happened: design.md's order goes from "`.chatlib` in `.ts_ignore` (warning only)" straight to "rules". `check` also checks chat.json and tags.json there ("OK chat.json (3 chats) and tags.json (4 tags) are valid"; mistakes in them give exit 3), warns about a cut-off write and notes backups over 1 GB. chatlib.py's docstring says "every other command runs `check` first and then starts itself again with the active release's own Python". It's the other way round (main() restarts, then checks), and `test` does neither.
- Suggested fix: 247: "... → `.chatlib` in `.ts_ignore` (warning only) → chat.json and tags.json are valid (M2) → a cut-off write (warning), backups over 1 GB (note) → rules ...", and "its source copy (version, `DB_VERSION`, fingerprint)". Docstring: "every other command except `test` first starts itself again with the active release's own Python and runs `check` there, before it loads TagStudio's code".

## DF30. The table "Job in `chatlib.py`" lists TagStudio calls chatlib doesn't use

- Severity: minor
- Where: docs/tagstudio-research.md:92-104 and 73; docs/design.md:88 against 126
- What happened: chatlib.py never calls `get_tag_ids_by_name`, `tag_display_name`, `save_library_backup_to_disk` or `search_library`. It reads all tags with `search_tags("")` and `get_cached_tag`, works out the shown names itself and makes its own backups. design.md:88 and research II2 also say the script "contains no database logic of its own", while design.md:126 describes one write that isn't one of TagStudio's functions.
- Suggested fix: Rename the first column to "Job" and add below the table: "chatlib as built reads all tags with `search_tags("")` + `get_cached_tag`, works out the shown names itself and makes its own backups (design.md §4)." design.md:88: "no database logic of its own, except the file name column (M3, below)".

## DF31. Labels that point to nothing

- Severity: minor
- Where: docs/design.md:107, 484 (S4ua) and 492 (F5); README.md:167 (M2)
- What happened: "S4ua" appears twice and is explained nowhere. "F5" appears once, for the public release that AI-NOTES calls L2. README: "From M2 on, Claude built version 1.0 alone": a README reader doesn't know M2.
- Suggested fix: 107 and 484: "S4" instead of "S4ua". 492: "(L2)" instead of "(F5)". README: "From the second milestone on (M2 in design.md's build plan), Claude built version 1.0 alone".

## DF32. `.ts_ignore` isn't empty any more

- Severity: minor
- Where: docs/design.md:174
- What happened: "TagStudio's database, backups, settings, `.ts_ignore` (empty)". After `init` it always has the `.chatlib` line, and in a library made by `init` also TagStudio's own list (`*.aae`, `*.json`, `*.xmp`), as 235 says.
- Suggested fix: "... `.ts_ignore` (emptied by the user in his own libraries; `init` adds `.chatlib`; libraries made by `init` also keep TagStudio's default list)".

## DF33. RULES.md's file table misses five things that are in experiment/

- Severity: minor
- Where: experiment/RULES.md:9-17
- What happened: The folder also holds tagstudio-facts.md (which research §11 links to), searches.md, library-log.md, readme-log.md and data\. The table lists none of them.
- Suggested fix: Add rows: `tagstudio-facts.md` (146 facts about TagStudio), `searches.md` (expected search results), `library-log.md` and `readme-log.md` (logs of filling the library and running the README's commands), `data\` (made-up data). I took these descriptions from the names and from STATE.md, so check them.

## DF34. The README's AI notice doesn't fit version 1.0 yet

- Severity: minor
- Where: README.md:175 against 167 and docs/working-with-claude.md:5
- What happened: "Directions/plan, reviews and testing by me." The other two places say Claude built M2 to 1.0 alone, without asking, and that the user goes through it afterwards. It's the user's own statement, so he should decide.
- Suggested fix: For example: "**AI notice:** code written and project managed with help from AI. Directions/plan, reviews and testing by me, except that Claude built version 1.0 alone from milestone 2 on, as an experiment (see [experiment/](experiment/))."

## Good

- All README commands except `test` ran exactly as written in PowerShell, on a library in my copy: init, newtag, add, rename, field, untag, import (dry run and real), sync, restore, check. Every option in the README exists in --help. Not run: `test` (it's a test suite) and the online part of `check` (no internet).
- Every search in the README's table finds what it promises, and the menu names and Ctrl+R match TagStudio's source.
- No broken links or anchors, in my copy or in the main project's newest documents. design.md §0 lists all headings, in the right order.
- Many numbers are right: 80 P2 checks (36 + 8 + 21 + 15), 11 core packages, 146 facts, 44 M1 findings, 85-byte files, database 502, exit codes 0 to 5.
- The chat.json and tags.json samples in design.md have exactly the layout chatlib writes, and the described keys of last-sync.json and unfinished.json match the program.
- Most stop messages say what to do and print a full command. The printed command for keeping a tag change on a chat worked as given.
- Deleting a chat asks first and says so in capitals. Importing a file with mistakes imports nothing and names the lines.
- docs/working-with-claude.md: nothing wrong found. Its copy of the global rules matches the version I was given.
- Still open in the main project's files when I last looked (about 19:05), unless a finding says otherwise.
