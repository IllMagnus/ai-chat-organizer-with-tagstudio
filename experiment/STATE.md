# State of the experiment

**FINISHED on 2026-12-24.** chatlib 1.0 is built (all commands, README, documents) and has met the whole finish line (A1 to A11; the user did the 5-minute check on 2026-12-24). The user settled the nine main points of [report.md](report.md) on 2026-12-27 (changes since: EE96, EE97); what comes next, and the git branches, are in `AI-NOTES.md`.

The experiment ran in two parts: 2026-12-23 (M2 to M7) and 2026-12-24, from 16:22 (the heart of every write written anew after two reviews, reviewed again, documents, more tests).

## For the session that goes on
- Working alone without questions ended with the experiment. The project's rules in `CLAUDE.md` hold again: a plan first. The user makes every commit; Claude only stages, when asked (2026-12-29).
- Read `CLAUDE.md`, `AI-NOTES.md`, then the top of `report.md`: result per finish-line item, what to look at first, what only the user can answer.
- The user comments by label ("EE12 v", "EE26.w1 wrong because …"). The labels EE… and EEM… are used only in the report, never in code, tests or other documents. Last ones used: EE97, EEM24. Entries aren't rewritten: a new one names the old one.
- What became of each finding of the reviewers: `reviews/m4-status.md`. The reviews' line numbers are those of older copies: search by function name.
- Links from the user (2026-12-23): Perplexity `/session/<id>` and Character.AI `/chat/<id>` are read, tested with made-up ids. The user's real ids are in no file and must stay out.

## What's in this folder that isn't needed any more
- `wip/`: drafts of the new core and the notes of three reviewers that were cut off. All of it is in `chatlib.py` and in the report. Can be deleted.
- `snapshots/`: a plain copy after each step, only there to go back. In git only on the branch `experiment-m2-to-1.0-snapshots`, which is never merged into `main`.

## How to run things
- Tests: `.venvs/v9.7.0-pr1/Scripts/python -m pytest` (about 1.5 minutes of full processor load). On a private copy, so that work can go on meanwhile: `py -3.14 experiment/tools/suite.py <new folder>`.
- Release test (P2 with real Qt and with the stand-in): `py -3.14 chatlib.py test`.
- Speed (finish line A8): `.venvs/v9.7.0-pr1/Scripts/python experiment/bench/speed.py`, when nothing else runs.
- Many random seeds: `.venvs/v9.7.0-pr1/Scripts/python experiment/tools/random_many.py <first> <how many> [rounds | commands]`.
- Do the tests notice mistakes? `py -3.14 experiment/tools/mutants.py <new folder> <how many> [seed]`. Which tests run the same lines? `py -3.14 experiment/tools/overlap.py <new folder>`.
- README, command by command, in a fresh copy: `py -3.14 experiment/tools/readme_check.py <empty folder>`.
- Fill the stand-in library again: delete `experiment/AI Chats/` (with Python: Git Bash can't delete some names), then `py -3.14 experiment/tools/fill_library.py`; check it with `library_check.py` and `search_check.py run`, both in the venv's Python.
- Snapshot: `py -3.14 experiment/tools/snapshot.py <name>`. Copies for reviewers: `py -3.14 experiment/tools/review_copy.py <target>`.
