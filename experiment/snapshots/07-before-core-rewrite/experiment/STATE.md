# State of the experiment

**PAUSED since 2026-12-23, 19:25, by the user. Go on only when the user says so in a chat.** Nothing runs in the background and nothing is scheduled any more. The handover was checked on 2026-12-24 (result at the end). The session that goes on replaces this paragraph with the date and time it started. Only one session at a time works in this folder.

## For the session that goes on
- Read, in this order: `CLAUDE.md`, `AI-NOTES.md`, `experiment/RULES.md`, this file, the end of `experiment/report.md` (from "What the independent review of M4 found"), `experiment/reviews/m4-1-dataloss.md` and `m4-2-robust.md`, then `experiment/wip/core1.py` to `core3.py`.
- The user wants Claude to take every choice alone and to log it in the report (RULES K2). No questions back, except for something outside RULES. The limits L1 to L6 always hold: no Git at all, never the real library, `start context\` read-only, no `CLAUDE.md` edits.
- Labels of report entries are used only inside the report, never in code, tests or other documents. Look up the last ones there and go on counting.
- First take a snapshot (`07-before-core-rewrite`), so the old core can be brought back.
- **Plan limit:** check the usage at the start, before starting an agent, and after every big step. At 80 % of the 5-hour window start stopping: begin nothing new, bring the step to a safe point, update this file, end. At most two review agents at a time, no workflows (`RULES.md` says ultracode is on; the user has switched it off since), each with the limits L1 to L5 in its prompt.
- Long commands: split them, or run them in the background. The whole test suite took 96 s: run it as two halves (lists of test files) at the same time, `-n 4` each.
- More Python packages are allowed if needed (they go into `requirements.txt`, with the reason in the report).
- Line numbers in the reviews are those of older copies: search by function name. The reviewers' proof scripts were in a temp folder and may be gone; the new tests replace them.

## Where it stands
- **M2 to M6 are built, every command works.** `chatlib.py test`: 80/80 with real Qt and with the stand-in. `experiment/AI Chats/` is filled (287 chats, 130 tags) and checked: `library-log.md`, `searches.md` (51/51). README, AI-NOTES, design and research notes are updated once (M7). README check: 16 of 17 commands, the 17th was fixed since.
- **The test suite fails on purpose right now** (whole run on 2026-12-24: 82 failed, 667 passed, 1 skipped): the 82 are new tests that describe what the reviews found and what the rewrite below must do. Files: `tests/test_files.py`, `test_tag_numbers.py`, `test_meanwhile.py`, and additions in `test_conflicts.py` and `test_catalog.py`. By file: 30, 12, 23, 11, 6. All older tests pass.
- **Links from the user (2026-12-23):** Perplexity `/session/<id>` and Character.AI `/chat/<id>` are read, tested with made-up ids. All chats with one character have the same link, so there's one entry per character. The user's real ids are in no file and must stay out.

## Half-finished: the rewrite of the core (never run yet)
`experiment/wip/core1.py`, `core2.py`, `core3.py`, in this order, replace everything in `chatlib.py` from the `@dataclass` line above `class Synced` up to, and without, the heading "naming chats and tags on the command line (M5)". The choices behind it are at the end of `report.md`. Checked on paper: the result is valid Python, and the only names it lacks are `Counter`, `PATH_LIMIT`, `newest_backup`, `platform_of` and `work_dir` (below); the attributes and changed functions below are needed, too. `checkpoint()` stands just above that place and stays. Still to write for it:
1. Import `Counter`; `PATH_LIMIT = 259`; `Report.kept`; `Catalog.forgotten`; `platform_of(link)`.
2. `list_chat_files`: by `file_key(path)`, with `ChatFile(path, modified_ns)`, also in subfolders. `read_url_file`: UTF-16, `URL = ...`; "" for an empty file, None if it can't be read.
3. `.chatlib/tmp/` for all temp files (`work_dir()`), emptied by the lock, instead of `TEMP_NAMES`.
4. `newest_backup()`; `make_backup` gives up after a few seconds when the database is locked.
5. `OpenLibrary.changed_outside()` with `PRAGMA data_version` on its own connection (first test whether opening a library writes something). `add_entries` leaves out tags that are gone.
6. `write_file`: only one try per check for `chat.json` and `tags.json`. `finish_files`: its own list of kept files per write; last-sync.json in the order of `chat.json`. Its report must not repeat files kept by an earlier write. `execute`: the note "overwriting N differences" whenever there was a right code (not only if nothing disturbed). Stop with "try again" if TagStudio keeps saving before the first change; forget what was agreed at every new look.
7. `add` and `import` take tags and fields of a chat in `forgotten` over, with a note. `forgotten` (chats in last-sync.json that chat.json lacks) should be built from only those chats: core3 builds the whole catalog, which is slow with 4,000 chats.
8. `init`: lost files again from last-sync.json; stop if only backups are left; refuse files named like its folders; look for the database again after taking the lock; "rename" instead of "remove" `.TagStudio`.
9. `load_catalog`'s hint; aliases that differ only in capitals are allowed.
10. `restore NAME --without-edits` (finding RB7): a backup made before a `sync` already holds the `chat.json` that was edited by hand. If it differs from what last-sync.json in the same zip says (`Synced.catalog()`), `restore` mentions it, and with this option it puts `chat.json` and `tags.json` back as they were before those edits. Log it in the report first. Also a clear message for backups of another TagStudio version. `main`: unexpected errors as a message.
11. A test for: a rebuilt library, then a single command (two tags could get the same `ts_id`).
12. `fill_in()` is now `synced_from(catalog)`: change the helper `synced()` in `test_catalog.py`. Old tests that describe the old behaviour and must be adapted (log it): in `test_crash.py` the edit in TagStudio after a crash ("it isn't finished yet"), files edited after a crash, files edited while writing, the unreadable record ("delete that file"); in `test_safety.py` the file list (`.name`, `.stat()`, subfolders), leftover temp files, the names in `.chatlib/`.
13. Random tests: also rename, move, copy and delete files; rename and delete tags and fields in TagStudio.
14. Tests still missing for finished ideas: a tag made by a cut-off write and renamed in TagStudio before the next command (RB9: `Write.made`); two `init` at once (RB17); a backup while the database is locked in rollback-journal mode (RB18).
15. A NOTE from `sync` when a tag with a disambiguation lacks its shown name, like `Mods (VS)`, among its aliases (DF11): TagStudio's search finds it by that name only then.

## Reviews
- Done: `reviews/m4-1-dataloss.md` (24 findings), `reviews/m4-2-robust.md` (18), `reviews/m7-docs.md` (34, not worked on yet).
- Stopped before they reported: "logic" (hit the plan's 5-hour limit at 18:34), "tests" and "user" (by the pause). Their notes: `wip/notes-*.md`. Don't resume them: they looked at old code. Review the new code instead, also with "mutation tests" (small mistakes put into the code on purpose: does a test notice?), which "tests" had only begun.
- The 42 findings of M4 were compared with this file on 2026-12-24: each is covered by a test, the new code or the lists above, except two things to accept and explain in `m4-status.md`: DL9 (files put back by hand without `restore`: the README must say "only with `restore`"), and the rest of RB3 and RB9 (an edit in the milliseconds between look and write; undoing by hand, after a crash, what that very write had just done).
- `reviews/m4-status.md` (what became of each finding) is mentioned in the report, but not written yet.
- In `m7-docs.md`, a few points were corrected on 2026-12-23 already: check each against the present text. Decided: DF20 (labels with two meanings) gets one line at the top of `RULES.md` and `tagstudio-facts.md`, no renaming, because the user knows the labels of RULES.

## Next
Finish the rewrite until all tests pass; documents (`m7-docs.md`, notes of "user", the link forms and `--id` in the README); review of the new code with M5 and M6; speed tests (`bench/speed.py`) when nothing else runs; whole test suite, `random_many.py` with new seeds, `chatlib.py test`, fill the library again, library, search and README checks; search all notes for "later", "deferred", "M6", "M7" (promised in the report); then the report's top part (read-first list, finish line, 5-minute check), final snapshot.

## How to run things
- Tests: `.venvs/v9.7.0-pr1/Scripts/python -m pytest -q` (about 1 minute, in parallel).
- Snapshot: `py -3.14 experiment/tools/snapshot.py <name>`. Copies for reviewers: `py -3.14 experiment/tools/review_copy.py <target>`.
- Many random seeds: `.venvs/v9.7.0-pr1/Scripts/python experiment/tools/random_many.py <first> <how many> [rounds | commands]`.
- Fill the library again: delete `experiment/AI Chats/` (with Python: Git Bash can't delete some names), then `py -3.14 experiment/tools/fill_library.py`.

## Result of the handover check (2026-12-24, by the old chat)
Ready. Checked: these notes against the files, the half-written code on paper, the whole test suite, the 42 findings, the promises in the report. The gaps found are filled in above. Not checked: whether the new code works (it has never run).
