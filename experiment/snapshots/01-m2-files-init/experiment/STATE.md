# State of the experiment

Updated: 2026-12-23 17:25

- **Done:** M2 (chat.json, tags.json, file names, `init`): 340 tests pass (`tests/test_chatlib.py` 170, `tests/test_catalog.py` 170). Report up to EE18, EEM2.
- **In progress:** nothing half-finished.
- **Next:** M3, the TagStudio layer: log its choices first (backups as zip, lock, journal, waiting on a locked database, restart into the venv, how entries and tags are written), then code + tests in `tests/test_tagstudio.py`.

## How to run things
- Tests, each file in its own process at the same time: `.venvs/v9.7.0-pr1/Scripts/python -m pytest -q tests/test_chatlib.py` (and `test_catalog.py`, ...).
- Snapshot after a milestone: `py -3.14 experiment/tools/snapshot.py <name>`.
- The dev library is `dev-libraries/dev-1/` (made by `init --dev`; no TagStudio library in it until M3).

## Needed for M3 and M4
All facts about TagStudio: [tagstudio-facts.md](tagstudio-facts.md) (labels W, T, R, S). The ones that decide the design:
- Create an entry complete with tags and fields in one `add_entries` call (R38); one duplicate path refuses the whole call (R36).
- Change a tag only with `get_tag` + `update_tag(tag, parent_ids=fresh set, aliases=list with the old TagAlias objects)` (T9, T11, T12, T13); `update_tag` never reports success or failure: read back (Tx2).
- Change fields in place with `update_text_field`; never remove + add (W10, Sx1).
- `update_entry_path`: False can also mean "already there" (W12, R14); it leaves the `filename` column stale (R2).
- Locked database: some calls fail at once, others wait 60 s (W22, W23): retry with a fresh read.
- Files need different modified times, or TagStudio may relink a chat's tags to another chat's file (W26, R16).
- An empty and a missing shorthand are the same (W7). Text saved in TagStudio's window changes no-break spaces and line ends (S34).
- An open TagStudio window needs the library reopened to see new tags (W1, W13).
