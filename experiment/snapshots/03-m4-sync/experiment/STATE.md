# State of the experiment

Updated: 2026-12-23 18:20

- **Done:** M2, M3, M4 (`sync`). 499 tests pass (`.venvs/v9.7.0-pr1/Scripts/python -m pytest -q`, about 1 minute, runs them in parallel). P2 scripts 36 + 8 + 21. 540 random seeds pass (`experiment/tools/random_many.py`). Report up to EE42, EEM4.
- **In progress:** independent review of M4 by agents (workflow), on a copy of the project (`experiment/tools/review_copy.py`). Findings must be checked and fixed before 1.0.
- **Next:** M5, the commands `add`, `import`, `tag`, `untag`, `rename`, `newtag`, `field`, `remove`: log the choices first, then code + tests in `tests/test_commands.py`.

## How to run things
- P2 scripts: `p2_test.py`, then `p2_test2.py`; `p2_test3.py` on its own. Again with `P2_FORCE_STANDIN=1`.
- Snapshot after a milestone: `py -3.14 experiment/tools/snapshot.py <name>`.
- Speed so far with 4,000 chats: first sync about 20 s, nothing to do 2 s (without starting Python and loading TagStudio, 3 s).

## How M5 fits in
A command = `run_write(command, edit, ...)`: `edit(catalog, report)` changes a copy of the files and returns (chat ids it's about, tags whose properties it sets). Everything else (checks, conflicts, crash safety, output) is there already.
