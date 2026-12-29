# State of the experiment

Updated: 2026-12-23 18:37

- **Done:** M2 to M6: every command works. 624 tests. `chatlib.py test`: 80/80 with real Qt and with the stand-in, also in a freshly built environment. The stand-in library `experiment/AI Chats/` is filled (287 chats, 130 tags, 34 commands: `library-log.md`); A2 checked (`tools/library_check.py`), A3 checked (51/51 searches: `searches.md`, `tools/search_check.py`). README written (M7), not yet run through `tools/readme_check.py`. Report up to EE61, EEM6.
- **In progress:** independent review of M4 by agents (workflow run `wf_5a75ec5e-452`), on copies of snapshot `03-m4-sync`; a few of its findings may be fixed already (EEM6).
- **Next:** work through the review's findings (failing test first, then the fix); speed tests (`bench/speed.py`) when nothing else runs; review of M5 + M6; README check; AI-NOTES and docs; final review; summary, finish line and 5-minute check in the report.

## How to run things
- Tests: `.venvs/v9.7.0-pr1/Scripts/python -m pytest -q` (about 1 minute, in parallel).
- Snapshot: `py -3.14 experiment/tools/snapshot.py <name>`. Copies for reviewers: `py -3.14 experiment/tools/review_copy.py <target>`.
- Many random seeds: `.venvs/v9.7.0-pr1/Scripts/python experiment/tools/random_many.py <first> <how many>`.
- Fill the library again: delete `experiment/AI Chats/` (with Python: Git Bash can't delete some names), then `py -3.14 experiment/tools/fill_library.py`.
