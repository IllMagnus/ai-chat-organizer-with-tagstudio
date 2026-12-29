# Notes of the reviewer "logic", stopped before it reported

Only what it wrote between its steps. Not checked.

- 18:05 I'll start by reading the project copy and the relevant documents.
- 18:05 Now the code itself, from the M2 section onward.
-  Now the code itself, from the M2 section onward.
- 18:14 The baseline passes. I'll set up a small lab for experiments inside my copy.
- 18:15 C1 confirmed (same titles collapse into one question). Next: long field texts.
- 18:15 C2 confirmed in several forms. Next: a chat's id corrected by hand.
- 18:15 C3 confirmed, and it is severe (it never settles). Let me check whether there is any way out of it, then test the cut-off write with a tag that was deleted in TagStudio.
- 18:16 C4 confirmed. Next: entries in subfolders of `chats/`.
- 18:18 That hung on the Windows Store's `python` alias (my own command's fault). I'll patch the lab file with a script and the full Python path instead.
- 18:18 C5 confirmed. Next: titles that end with "?" and the search by short id.
- 18:18 C6 confirmed. Next: fields removed in TagStudio and changed on our side, and tags dropped from `tags.json`.
- 18:19 Both confirmed (C8 removes the user's own tag links without asking). Next: tag numbers that belong to somebody else's tag.
- 18:19 C9 confirmed. Next: accented file names stored in the other Unicode form on the disk, missing `chats/`, and too long paths.
- 18:20 The "delete that file" wording is a real trap. Next: parents that can't be kept, both-sides edits of tags, and small libraries.
- 18:20 C11 confirmed. Now speed with 4,000 chats: first sync, repeat, bulk renames, bulk field edits, many tags and fields.
- 18:23 Linear, acceptable. Now many tags and fields per chat, and many tags in total.
- 18:26 Speed is fine (linear, no traps worth reporting). More targeted cases: hand-added chats with a `file`, files renamed without the short id, folder case, shared short ids, long lists of questions.
- 18:27 Let me build a repaired copy of `chatlib.py` in the lab (fixes for what I found so far), so that a random test can look for deeper problems behind them.
- 18:28 The repaired copy is really what those 76 tests used. Now check that the repairs solve the experiments.
- 18:29 All repairs hold. Now a broader random test (both sides, files in Explorer, lost numbers, shared short ids, refreshes, cut-offs) against the repaired copy, to find what's behind these.
- 18:34 You've hit your 5-hour limit · resets 9:10pm (Europe/London)
