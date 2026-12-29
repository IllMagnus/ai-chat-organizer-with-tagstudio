# State of the experiment

Updated: 2026-12-23 18:45

- **Done:** M2 to M5: every command except `test`. 588 tests pass (`.venvs/v9.7.0-pr1/Scripts/python -m pytest -q`, about 1 minute). P2 scripts 36 + 8 + 21. 540 random seeds pass. Report up to EE53, EEM4.
- **In progress:** independent review of M4 by agents (workflow run `wf_5a75ec5e-452`), on copies of snapshot `03-m4-sync`. Findings must be checked and fixed before 1.0.
- **Next:** M6: `test` (builds a release's venv, runs the P2 scripts twice, records the release), the speed tests A8a-A8g in `experiment/bench/`. Then review of M5 + M6, the experiment library, M7 (README, docs), final review, report summary.

## How to run things
- P2 scripts: `p2_test.py`, then `p2_test2.py`; `p2_test3.py` on its own. Again with `P2_FORCE_STANDIN=1`.
- Snapshot after a milestone: `py -3.14 experiment/tools/snapshot.py <name>`.
- Many random seeds: `.venvs/v9.7.0-pr1/Scripts/python experiment/tools/random_many.py <first> <how many>`.
- Copies for reviewers: `py -3.14 experiment/tools/review_copy.py <target>`.
