# State of the experiment

Updated: 2026-12-23 17:40

- **Done:** M2, M3. 398 tests pass, P2 scripts 36 + 8 + 21 with real Qt and with the stand-in. Report up to EE31, EEM3.
- **In progress:** nothing half-finished.
- **Next:** M4, the shared routine and `sync`: log its choices first, then code + tests in `tests/test_sync.py`.

## How to run things
- Tests, each file in its own process at the same time (about 15 s): `test_chatlib.py` (170), `test_catalog.py` (171), `test_tagstudio.py` (41), `test_safety.py` (16), with `.venvs/v9.7.0-pr1/Scripts/python -m pytest -q tests/<file>`.
- P2 scripts: `p2_test.py`, then `p2_test2.py`; `p2_test3.py` on its own. Again with `P2_FORCE_STANDIN=1`.
- Snapshot after a milestone: `py -3.14 experiment/tools/snapshot.py <name>`.

## The plan for M4 (one function does every write)
- A write = (base, target, scope, overwrite, strict): base = the files as they were, target = as they should be.
- For each property: TagStudio has the target value -> nothing; has the base value -> change it; has something else -> conflict (W1).
- `strict` (sync): differences in things the command doesn't change are conflicts too. Other commands only mention them.
- Order: check, lock, finish an unfinished write, plan, backup, unfinished.json, files, TagStudio, read back and compare, JSON files, remove unfinished.json.
- After applying, plan again: nothing may be left to do. That is also the check that the write worked.
