# Experiment rules: Claude builds 1.0 alone

Status: **started 2026-12-23** (user: "Approve and start"). The rules and the finish line A1-A11 are final (L6). Ultracode is on: independent reviews by agents after M4, M5 and at the end, and wherever they help; each agent gets the limits L1-L5 in its prompt (global rule I7).

Claude builds `chatlib.py` from M2 to 1.0 and makes every choice itself. The user reads the report afterwards and comments by label. Agreed in chat on 2026-12-23.

The labels here (A, K, L, V) are this file's own. The same letters mean other things in `docs/design.md` and `AI-NOTES.md`; elsewhere they're written with this file's name, e.g. "RULES A8h".

## Files

| File | Holds |
| --- | --- |
| `experiment\RULES.md` | This file: limits, working rules, finish line |
| `experiment\STATE.md` | Where the work is right now: done, in progress, next (short, rewritten often) |
| `experiment\report.md` | Every choice (EE1, EE2…) and every mistake or dead end (EEM1, EEM2…), in order |
| `experiment\tagstudio-facts.md` | 146 facts about TagStudio, from its code or tested |
| `experiment\reviews\` | What the independent reviewers found, and what became of it |
| `experiment\AI Chats\` | Stand-in for the original library |
| `experiment\data\` | The made-up chats and tags it's filled with |
| `experiment\library-log.md`, `readme-log.md`, `searches.md` | Logs: filling the library, running every README command, the searches with their expected results |
| `experiment\snapshots\<step>\` | Plain copy of the project files after each milestone (in git only on the branch `experiment-m2-to-1.0-snapshots`) |
| `experiment\bench\` | Speed measurements |
| `experiment\tools\` | Helper scripts of the experiment (snapshots, made-up data, crash and search checks) |

EE labels are used only inside the report. Each choice has fixed sublabels: `.o1, .o2` other options, `.w1, .w2` reasons, `.s` how sure, `.q` would I normally have asked, `.u` how hard to undo. Deeper levels only where needed (`EE1.w1.a`).

## Limits (never crossed, even alone)

- **L1.** The real library `C:\Users\damor\Desktop\Desktop Archive\AI Chats\` is never opened, read or written. `library_dir` points to `experiment\AI Chats\`.
- **L2.** `start context\` is read-only, and nothing from it goes into other files. All chats and ids are made up.
- **L3.** No Git: no staging, commits, branches or pushes.
- **L4.** No edits to any `CLAUDE.md`, no update of the TagStudio app, no use of the user's accounts.
- **L5.** Only folders with this project's marker file are deleted, or files made in this experiment.
- **L6.** The finish line below isn't changed after the start. An item that can't be met is reported as failed.

## Keeping the context

- **K1. Files are the memory, not the chat.** Anything needed later is written to a file in the same step it is found or decided.
- **K2. Log first.** A choice goes into `report.md` before the code that depends on it. A mistake is logged when it is found, before it is fixed. Entries aren't rewritten later: a change of mind is a new entry that names the old one.
- **K3. `STATE.md` is updated** at the start and end of every step, and before anything long or risky. It always names the next concrete action and anything half-finished.
- **K4. After a context summary or in a new session,** read in this order before doing anything: `AI-NOTES.md`, this file, `STATE.md`, the end of `report.md`, then the design section for the current step. If a summary and a file disagree, the file wins; if a file and the code disagree, look at the code and fix the file.
- **K5. Re-read before relying.** Before changing code, read that part again. Before starting a milestone, re-read its design section and the limits above.
- **K6. Load only what's needed:** search first, read sections, keep long output in a file and read its summary.

## Keeping the work reliable

- **V1. One milestone at a time.** A milestone ends only when all tests pass, `report.md`, `STATE.md` and the docs are up to date, and a snapshot is saved.
- **V2. A test for every rule.** Each bug found first gets a test that fails, then the fix. A test is never deleted, skipped or loosened to make it pass; if the test itself was wrong, that is logged.
- **V3. Check results, don't assume them.** After a write, read the files and the TagStudio database back and compare. "Done" is only said about something that was run, with its result.
- **V4. TagStudio's behaviour comes from its source or a test,** never from memory.
- **V5. Self-review at the end of each milestone:** re-read the full change against the design and the finish line, looking for ways to lose data.
- **V6. Stuck:** after three failed attempts at the same problem, log it and try a different approach. If that fails too, finish everything that doesn't depend on it and report it.
- **V7. Speed.** Independent tests and checks run at the same time. Speed measurements run alone, so other work doesn't distort them.

## Finish line for 1.0

Each item ends as passed or failed in the report, with the evidence.

- **A1. All commands work:** `init`, `add`, `import`, `tag`, `untag`, `rename`, `field`, `remove`, `newtag`, `sync`, `check`, `test`.
- **A2. All data is in:** about 300 made-up chats and 100+ tags in `experiment\AI Chats\`. Each chat has exactly one `.url` file and one TagStudio entry, with the right tags and fields.
- **A3. Search finds the right chats:** at least 30 searches, expected results written down beforehand (parent tags, aliases, repeated names, fields).
- **A4. Repeating is safe:** a second `sync` changes nothing; renaming a chat keeps its tags and fields.
- **A5. TagStudio edits are safe:** a write that would overwrite a change made in TagStudio stops first and shows both sides.
- **A6. Crashes are recoverable:** a write is stopped halfway at every step; each time, re-running fixes it or the backup restores it.
- **A7. Bad input is refused:** parent loops, unknown tags, duplicate ids and broken JSON each give a clear message and change nothing.
- **A8. Speed with 4,000 chats** (4 tags and 2 fields each, 120 tags), on this computer. Limits set by the user, A8e-A8h approved, on 2026-12-23. Each is the median of 3 runs of the whole command, from start to exit, in a throwaway library:
  - A8a. First full import of all 4,000: under 90 s
  - A8b. `sync` with nothing to change: under 15 s
  - A8c. Changing one chat (`add`, `tag`, `rename`): under 5 s
  - A8d. These measurements are repeatable tests, run separately from the normal tests, with results saved in `experiment\bench\`.
  - A8e. Internet: only `check` run by itself looks for new TagStudio releases. Write commands never use the internet, so lag or a lost connection can't slow or stop them. A test proves it.
  - A8f. First load: one uncounted warm-up run comes before the 3 counted ones. The slower first load after a restart is reported separately, without a limit.
  - A8g. Busy computer: before measuring, wait up to 5 minutes for processor, disk and memory to calm down. If the 3 runs differ by more than 30%, measure again, at most twice. Every result is saved, also the bad ones, and the limits stay the same.
  - A8h. Low memory or full disk in real use: low memory only makes a command slower; no time limit cuts off a write. A file or database held by another program is retried for a few seconds, then the command stops with a clear message. Free disk space is checked before writing; if there's too little, the command stops before changing anything. If the disk fills up halfway, A6 applies.
- **A9. All tests pass:** chatlib's own, plus P2 with real Qt and with the stand-in.
- **A10. Usable without Claude:** the README explains setup and daily use, and every command in it was run exactly as written.
- **A11. The user's 5-minute check in the app.** Only the user can pass this one; the report lists what to open, search and click.

Basis for A8: `experiment\bench\baseline-results.txt` (2026-12-23, 3 runs of `ts_baseline.py`), which times TagStudio's own calls without chatlib.
