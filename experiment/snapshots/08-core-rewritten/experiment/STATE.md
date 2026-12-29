# State of the experiment

**RUNNING again since 2026-12-24, 16:22** (chat "9. [TagStudio] unnamed", id `local_017e3c1f-7ddd-4428-ae93-752ebde0509f`). The user started it with "max effort and ultracode are on. continue the experiment", so workflows are allowed again. Paused before that since 2026-12-23, 19:25; the handover was checked on 2026-12-24 (result at the end). Only one session at a time works in this folder.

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
- **Links from the user (2026-12-23):** Perplexity `/session/<id>` and Character.AI `/chat/<id>` are read, tested with made-up ids. All chats with one character have the same link, so there's one entry per character. The user's real ids are in no file and must stay out.

## The rewrite of the core: in `chatlib.py` since 2026-12-24, 16:26
core1 to core3 are in `chatlib.py`, and everything on the old list (imports, `ChatFile`, `.chatlib/tmp/`, `newest_backup`, `changed_outside`, taking deleted chats over, `init` for lost files, `restore --without-edits`, unexpected errors as a message, the note about shown names) is written. The old core is in snapshot `07-before-core-rewrite`; `experiment/wip/core*.py` are only history now. Choices: EE76 to EE84 in `report.md`.
- Tests: whole suite 755 passed, 1 failed (fixed since). 13 older tests were changed (EE83).
- The whole suite takes about 95 s of full processor load. Run it on a copy in the background: `py -3.14 experiment/tools/suite.py <new folder>`; in the project itself run only the test files that matter.
- Still to write: tests for `restore --without-edits`, a backup of another TagStudio version, the message for unexpected errors, the note about shown names; a rebuilt library and then a single command; a tag made by a cut-off write and renamed in TagStudio (RB9, `Write.made`); two `init` at once (RB17); a backup while the database is locked in rollback-journal mode (RB18). Random tests: also rename, move, copy and delete files; rename and delete tags and fields in TagStudio.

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
