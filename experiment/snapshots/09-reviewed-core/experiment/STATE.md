# State of the experiment

**RUNNING again since 2026-12-24, 16:22** (chat "9. [TagStudio] unnamed", id `local_017e3c1f-7ddd-4428-ae93-752ebde0509f`). The user started it with "max effort and ultracode are on. continue the experiment", so workflows are allowed again. Paused before that since 2026-12-23, 19:25; the handover was checked on 2026-12-24 (result at the end). Only one session at a time works in this folder.

## For the session that goes on
- Read, in this order: `CLAUDE.md`, `AI-NOTES.md`, `experiment/RULES.md`, this file, the end of `experiment/report.md` (from "What the independent review of M4 found"), `experiment/reviews/m4-1-dataloss.md` and `m4-2-robust.md`, then `experiment/wip/core1.py` to `core3.py`.
- The user wants Claude to take every choice alone and to log it in the report (RULES K2). No questions back, except for something outside RULES. The limits L1 to L6 always hold: no Git at all, never the real library, `start context\` read-only, no `CLAUDE.md` edits.
- Labels of report entries are used only inside the report, never in code, tests or other documents. Look up the last ones there and go on counting.
- First take a snapshot (`07-before-core-rewrite`), so the old core can be brought back.
- **Plan limit:** check the usage at the start, before starting an agent, and after every big step. At 80 % of the 5-hour window start stopping: begin nothing new, bring the step to a safe point, update this file, end. At most two agents at a time, each with the limits L1 to L5 in its prompt. Workflows are allowed since the user turned ultracode on again (2026-12-24).
- Long commands: split them, or run them in the background. The whole test suite took 96 s: run it as two halves (lists of test files) at the same time, `-n 4` each.
- More Python packages are allowed if needed (they go into `requirements.txt`, with the reason in the report).
- Line numbers in the reviews are those of older copies: search by function name. The reviewers' proof scripts were in a temp folder and may be gone; the new tests replace them.

## Where it stands
- **M2 to M6 are built, every command works.** `chatlib.py test`: 80/80 with real Qt and with the stand-in. `experiment/AI Chats/` is filled (287 chats, 130 tags) and checked: `library-log.md`, `searches.md` (51/51). README, AI-NOTES, design and research notes are updated once (M7). README check: 16 of 17 commands, the 17th was fixed since.
- **Links from the user (2026-12-23):** Perplexity `/session/<id>` and Character.AI `/chat/<id>` are read, tested with made-up ids. All chats with one character have the same link, so there's one entry per character. The user's real ids are in no file and must stay out.

## Done in this session (2026-12-24)
- The new core is in `chatlib.py` (16:26), every item of the old to-do list is written and tested. Snapshots: `07-before-core-rewrite` (old core), `08-core-rewritten`.
- Random tests now also rename, move, copy and delete files and rename and delete tags: 300 seeds and 250 command seeds passed. They found EEM11 and EE85.
- `reviews/m4-status.md`: what became of every old finding. Documents corrected after `m7-docs.md` (README, design, research, m1-review, RULES, headers). Notes of "user" worked through (EE88 to EE90).
- The whole suite takes 90 to 100 s of full processor load. Run it on a copy in the background: `py -3.14 experiment/tools/suite.py <new folder>`; in the project itself only the test files that matter.

## In progress (17:30)
- Workflow `review-new-core` (run id `wf_5c35273d-d5d`): reviewers "core" (F1 to F13) and "robust" (F1 to F10) haven't delivered their final reports yet, but everything they wrote so far into `exp/findings.md` of their copies (`review-core`, `review-robust` in this session's scratchpad) is fixed and logged: EEM13 to EEM21. When they report: save the reports as `reviews/new-1-core.md` and `new-2-robust.md`, fix only what is new, add both to `reviews/m4-status.md`.
- `tools/mutants.py <folder> 100 1` runs in the background since 17:24 (small mistakes in copies of chatlib.py; prints those that no test notices). For each: extend a test, or note that it changes nothing. It replaces the planned reviewer "tests". Log the result.
- The user asked (17:16) whether there are too many tests on the same thing: answered, measured with `tools/overlap.py` and merged (EE92, EE93). Since then: extend an existing test where one fits; run only the test files a change touches; the whole suite only at milestones (`tools/suite.py`, on a copy in the background).

## Next
1. One more reviewer, "user": a newcomer with the README, who follows every printed advice literally (fresh copy with `tools/review_copy.py`).
2. Speed tests when nothing else runs: `.venvs/v9.7.0-pr1/Scripts/python experiment/bench/speed.py` (limits A8a to A8c; it now also measures a second import, without a limit). Log the results and A8f's first load.
3. `py -3.14 chatlib.py test` (writes the fingerprint into compat.json; then copy the real entry into design.md's sample). Fill `experiment/AI Chats/` again (delete it with Python first), `library_check.py`, `search_check.py`, `readme_check.py <empty folder>`.
4. Whole suite and `random_many.py` with new seeds on the final code.
5. AI-NOTES is up to date except for the final numbers (state, at most 80 lines). The promised search for "later", "deferred", "M6", "M7" is done: nothing forgotten.
6. Top part of `report.md` (at the placeholder comment): what to look at first, finish line A1 to A11 with evidence, the 5-minute check, questions for the user (EE64 and EE91: their own texts; EE75; EE49). Plan for the 5-minute check: open `experiment\AI Chats` in TagStudio; searches `"Mods (VS)"`, `Games`, `囲碁` with the counts from `searches.md`; click `[Vintage Story] KeyLock fork cleanup and speed` (tags Claude, Vintage Story, Mods (VS), C#; fields Language, Date); take C# off it, set Favorite, run `sync` (stops, shows both sides), run the printed `--overwrite`, reopen: C# is back, Favorite still there.
7. Final snapshot; STATE.md: finished.

## How to run things
- Tests: `.venvs/v9.7.0-pr1/Scripts/python -m pytest -q` (about 1 minute, in parallel).
- Snapshot: `py -3.14 experiment/tools/snapshot.py <name>`. Copies for reviewers: `py -3.14 experiment/tools/review_copy.py <target>`.
- Many random seeds: `.venvs/v9.7.0-pr1/Scripts/python experiment/tools/random_many.py <first> <how many> [rounds | commands]`.
- Fill the library again: delete `experiment/AI Chats/` (with Python: Git Bash can't delete some names), then `py -3.14 experiment/tools/fill_library.py`.

## Result of the handover check (2026-12-24, by the old chat)
Ready. Checked: these notes against the files, the half-written code on paper, the whole test suite, the 42 findings, the promises in the report. The gaps found are filled in above. Not checked: whether the new code works (it has never run).
