# M1 review: findings and proposed fixes

Multi-agent review of milestone M1 (`chatlib.py check`), run 2026-12-17/18: four reviewers (rules, safety, tests, docs), each followed by an adversarial verifier. 44 findings: 43 confirmed, 1 refuted (docs-14). Verdict: the core rules hold, and no false OK was found in normal use. The findings are edge cases, weak spots in the tests and docs that no longer match the code.

Full results (local, git-ignored): `tests\scratch\m1-review\review-result.json` (every finding with its evidence, failure scenario, suggested fix and verdict) and `tests\scratch\m1-review\test_proposed.py` (the tests reviewer's 20 proposed tests, 29 cases, which pass on the current code and catch every broken copy of `chatlib.py` that the current tests missed).

**Status (2026-12-21): X1–X8, X10, X11 applied (X8 changed); X9 rejected; X12 deferred to M6, applied there (2026-12-23).** After the fixes: 165 tests pass (85 before; 3 added later for PowerShell-safe quoting), and a real offline `check` on a P2 scratch library gives OK and leaves it byte-identical. Not rerun: the 68 broken copies of `chatlib.py`.

## Most important findings

- **Rollback-journal libraries.** When WAL fails (e.g. on an SMB share), TagStudio switches the library to rollback-journal mode (`library.py`, `_use_wal_if_supported`). There is then never a `-wal` file, so `check` opens the database as `immutable`. After a crash mid-migration, that read can see a version that was never committed, and report OK.
- **`--accept-fallback` race.** It confirms whatever app is installed when it is re-run, not the version that was offered.
- **UNC paths.** A library on `\\server\share\...` can never pass `check`: the SQLite URI reads the server name as the URI authority.
- **Failed writes.** If `settings.json` or `state.json` is open elsewhere or read-only, saving it crashes with a traceback, the report is lost, and an un-ignored `.tmp` file is left behind.
- **Tests.** They mostly cover the happy paths: 42 of 68 deliberately broken copies of `chatlib.py` still passed all 85 tests, including ones that opened the database read-write, accepted rc2 as rc1, or accepted an unconfirmed fallback.

## Proposed fixes

Finding ids (in brackets) refer to `review-result.json`.

- **X1 Safe database read.** Use `immutable` only when the header (bytes 18–19 = 2) says WAL and there is no `-wal` file; otherwise `mode=ro`, which stops on a hot journal. UNC paths become `file:////server/share/...`. Odd path characters give a STOP, not a crash. Reword "nothing changed": SQLite may create its `-shm` file when a `-wal` exists. [safety rules-1, unc-1, shm-1, docs-2, docs-10]
- **X2** `--accept-fallback <version>`: refused unless it is the installed app; the STOP prints the exact command; a repeated flag gets a note. [rules-1]
- **X3** `compat.json` refuses two tested releases with the same app version. [rules-2]
- **X4 Printed commands.** Quote paths safely (a trailing `\` broke them), use the full path of `chatlib.py`, and give a "Reinstall it" line that also works in PowerShell (e.g. `py -3.14 -m pip --python "<venv>" install --no-deps -e "<source>"`). [rules-3, docs-7]
- **X5 Clearer advice.** For a newer library database, name the tested release that matches it ("install its app, then `--set-active`"). The way back says to close TagStudio and move away `-wal`/`-shm` before restoring. The N2 STOP says "until it's ready", not "until it's tested", and lists the steps. [rules-4, rules-7, docs-8]
- **X6 Release lookup.** Meet N4 also when GitHub can't be reached or answers with no readable tag (keep `latest_release_seen`). Print "not older" only when both versions were compared. Word HTTP errors correctly. [rules-5, docs-1, rules-9]
- **X7 Safe writes.** Unique temp file (`tempfile.mkstemp` in the same folder), removed on failure, a few retries of `os.replace`. The report always prints; a failed save becomes a STOP or WARN line. `*.tmp` is git-ignored. [write-1]
- **X8 Stricter input.** Repeated JSON keys stop `check`. Test runs must have passed (`N/N`, N > 0). Folders that can't be listed give a STOP. The Python 3.14 check moves to the top of the file, right after `import sys` and before every other import and definition, so the friendly message shows on any other Python instead of a crash on `import tomllib` (<3.11) or on `X | None` hints (<3.10). Approved 2026-12-21 instead of the first proposal, a lazy `tomllib` import, which only fixed part of it. [dup-1, rules-10, crash-1, gate-1]
- **X9 Rejected (2026-12-21), kept as a note.** Post/dev versions (`9.7.0.post1`, `9.7.0.dev1`) are not understood: `check` stops on them. TagStudio has never used them, and the failure is a safe stop. If a release ever uses one, `check` will stop and this needs fixing then. [rules-8]
- **X10 Tests.**
  - Adopt `test_proposed.py`, and add tests for X1–X8.
  - Library snapshots also compare folders. `main()` tests patch `SCRIPT_DIR` and pass `--offline`. The unknown-command test uses a fake name.
  - `pytest.ini`: `norecursedirs` also skips `tagstudio-src`, `dev-libraries` and `"start context"`.
  - An OS-level lock on `tests\scratch` stops two test runs from clashing.
  - The repo-files test reads with a BOM allowed. Its `library_dir is None` check stays as a pre-go-live tripwire, to change at step G.
  - [tests-1…13, docs-3]
- **X11 Docs.**
  - Add the Q2 exception wherever "exact match or stop" appears (README, design §6, AI-NOTES, the `check` help).
  - research §9: step 5 means a new venv per release; settings.json no longer holds "last check".
  - research §5: `.ts_ignore` gets a `.chatlib` line.
  - Replace the M1.x sub-labels (M1.1, M1.3, M1.5) with "M1".
  - design §5: add the venv root and the nullable keys to the settings bullet; settings.json is hand-edited, and so is compat.json until M6.
  - README: `check` changes no library, but it writes `state.json`.
  - At commit time, AI-NOTES must not say "not committed yet".
  - [docs-4…6, docs-9, docs-11…13]
- **X12 Deferred to M6 (approved 2026-12-21), applied 2026-12-23** as an optional key `fingerprint`, so the format number stays 1. Record a fingerprint of the tested source in `compat.json`: a main-branch snapshot with the same version passes today. This needs a format change and `test`. [rules-6]

After the fixes: rerun all tests (and the broken copies, if wanted), then the user reviews and commits M1 (TS6).
