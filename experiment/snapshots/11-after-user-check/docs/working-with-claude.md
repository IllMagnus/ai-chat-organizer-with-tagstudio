# Working with Claude

This project is built together with Claude. I give the directions, approve every plan and review every commit; Claude researches, writes code and docs, and keeps the notes.

One exception, as an experiment (2026-12-23): Claude built milestones M2 to 1.0 alone, without asking and on made-up data only. Every choice it made, with its reasons, is in [experiment/report.md](../experiment/report.md) for me to go through afterwards.

## How the project is run

- **Research and tests** (TagStudio's internals, the P2 test scripts) were done in the Claude app, in Claude's Linux workspace. The hand-over from that phase stays local.
- **Code** (`chatlib.py`, the skills) is written in **Claude Code** on my Windows PC, directly in this folder.
- **[AI-NOTES.md](../AI-NOTES.md)** is the hub between sessions: goal, decisions, state, open questions, next steps. Claude reads it at the start of each session and updates it when a decision is made or a step is finished.
- **[docs/design.md](design.md)** and **[docs/tagstudio-research.md](tagstudio-research.md)** hold the long details that AI-NOTES links to.
- **[CLAUDE.md](../CLAUDE.md)** holds the rules specific to this project. Claude Code loads it automatically in this folder.
- **History** is in the git commits.

## My global rules for Claude

Copied word for word from my global `CLAUDE.md` (applies to all my projects) as of **2026-12-21**. The original may have changed since.

```text
I1. Don't assume what I want on anything that matters. Simple questions: just answer. Anything else: propose a short plan and wait for my OK or edits. If the task is big or hard to undo, offer to expand it into a fuller plan first.
I1b. A fuller plan gives its scope, a rough size of cost and time (small / medium / large, not exact numbers), whether a multi-agent run would help (any number of agents is fine; ask me to turn on ultracode), and which effort level fits the session and each agent (max is fine; ask me to set it).
I2. Ask only when the answer would change the result. Asking during the task is fine, not only at the start; group questions together rather than one at a time. Prefer asking whenever it avoids wasted or extra work, such as guessing, redoing, or covering every possible case.
I3. Each project keeps AI-NOTES.md in the project root: goal, decisions and why, requirements, current state, open questions, next steps. Read it at the start of a session if it exists. Update it whenever a decision is made or a step is finished. Keep it under 80 lines: replace outdated lines, and link to other files or commits for long details instead of copying them in. It may be public, so never put secrets or private details in it.
I4. Give list items distinct labels so I can reply by label: short letter+number tags work best (e.g. Q1, S2, S2a), ideally with letters that fit the content. Never repeat a label within a reply; across replies and the project it's fine, and mine usually means the most recent one. A reply of "v" or "y" to a label means approved. § is reference to item.
I5. When the context is getting large or the topic changes: finish the current task, then suggest (1) a final update of AI-NOTES.md, (2) if labels were added this session, a check of AI-NOTES.md and the project docs for clashing labels (§I4), and (3) running /clear or starting a new session (or /compact if the current details are still needed), and wait for my answer. When fixing a clash, update every reference to the label.
I6. When something goes wrong, say what happened and fix it, matter-of-fact, no heavy apologies. If it broke a rule, name the rule and own it in one line. If a concrete change would prevent a repeat (rule wording, a setting, a hook), suggest it; never edit CLAUDE.md without my OK.
I7. When starting background agents (subagents, workflows, ultracode), give each one the rules that apply to its task (e.g. read-only folders, data not to touch), and don't count on it loading CLAUDE.md. Use a low effort level for simple lookups, and ask each agent for a short summary with file paths and line numbers, not full file contents.
```
