# Experiment report: Claude builds chatlib 1.0 alone

Every choice Claude made without asking, in the order it was made, and every mistake. Written while working (rules: [RULES.md](RULES.md)); entries aren't rewritten later.

**How to comment:** reply with any label, e.g. "EE12.w2 wrong because …" or "EE12 v".

| Label | Meaning |
| --- | --- |
| **EE1** | A choice, in one line |
| **EE1.o1**, **.o2** | Another option, and why it lost |
| **EE1.w1**, **.w2** | A reason for the choice |
| **EE1.s** | How sure I was |
| **EE1.q** | Would I normally have asked you? |
| **EE1.u** | How hard it is to undo |
| **EEM1** | A mistake, dead end or problem (**.c** cause, **.f** what I did, **.p** what prevents a repeat) |

<!-- The summary, the finish-line results and the 5-minute check go here at the end. -->

## Log

### Setup (2026-12-23)

**EE1. Copy the project to `experiment\snapshots\` with a small script that checks every copy.**
- **EE1.o1** Copy by hand with Explorer or `cp`: easy to forget a file, and nothing proves the copy is good.
- **EE1.o2** Copy everything, also `.venvs\` and `tagstudio-src\`: hundreds of MB per milestone, and both can be rebuilt.
- **EE1.w1** Without Git this is the only undo, so each snapshot has a list of checksums, and an existing one is never overwritten.
- **EE1.w2** It leaves out `start context\`, because nothing from there may be copied (L2).
- **EE1.s** Very sure.
- **EE1.q** No.
- **EE1.u** Trivial: delete the script and the folder.

**EE2. Let four agents study TagStudio's code before designing M2–M4.**
- **EE2.o1** Read everything alone: possible, but I would skim the window code (`qt\`), which isn't needed for writing but decides what happens when TagStudio is open.
- **EE2.o2** Start coding and find out on the way: mistakes about TagStudio would then be built into every later milestone.
- **EE2.w1** Each agent had to test its claims on a throwaway library or give the file and line, so I can check them.
- **EE2.w2** I read the core code (`library.py`, tag cache, refresh, search) myself at the same time, so two readers looked at the risky parts.
- **EE2.s** Very sure.
- **EE2.q** No: you turned on ultracode.
- **EE2.u** Nothing to undo.

**EEM1. All four agents failed after 7 minutes, with nothing to show.**
- **EEM1.c** The connection to the AI service dropped (DNS error). Their work was cut off before they could report.
- **EEM1.f** Started the same four again. Cost: about 7 minutes and their tokens.
- **EEM1.p** Nothing on my side can prevent it. For long agent work I keep going on my own part meanwhile, so a failure costs less.

### M2: chat.json, tags.json and `init`

**EE3. Keys marked "not required" in the design may be missing when chatlib reads a file; when it writes, it always writes every key.**
- **EE3.o1** Require every key, as `settings.json` does: a hand-written tag would then need 7 keys, most of them empty.
- **EE3.w1** You edit `tags.json` by hand to settle conflicts, so reading should be forgiving and the written file should show every possible key.
- **EE3.s** Very sure.
- **EE3.q** No.
- **EE3.u** Easy.

**EE4. Files are written in the layout of the approved example: one line per tag, and each chat's tags and fields on one line.**
- **EE4.o1** Python's normal 2-space layout: 120 tags would take about 1,300 lines instead of 120, and hand-editing would be painful.
- **EE4.w1** Before writing, chatlib reads its own text back and compares it with the data, so a layout bug can't damage a file.
- **EE4.s** Very sure.
- **EE4.q** No: it's what design §5 shows.
- **EE4.u** Easy: change one function, the next write rewrites the file.

**EE5. Names and titles in the files must be clean: one line, no spaces around them, no control characters. Commands trim spaces by themselves, files with such texts are refused.**
- **EE5.o1** Fix them silently in files too: chatlib would then change what you typed without saying so.
- **EE5.w1** TagStudio trims tag names itself. An untrimmed name in `tags.json` would look like a difference on every run.
- **EE5.w2** Accented letters can be stored in two ways that look the same. chatlib converts everything to the usual one (NFC), so "Caffè" is always the same tag.
- **EE5.s** Sure.
- **EE5.q** No.
- **EE5.u** Easy.

**EE6. Two tags that differ only in upper/lower case, or in `_` against a space, count as the same tag and are refused. On the command line any spelling works and is changed to the one in `tags.json`.**
- **EE6.o1** Allow `Mods` next to `mods`: TagStudio's search can't tell them apart, so it would only cause confusion.
- **EE6.o2** Demand the exact spelling on the command line too: annoying, and it adds no safety.
- **EE6.w1** This is exactly how TagStudio's search compares names (`tag_cache.py`).
- **EE6.s** Sure.
- **EE6.q** Yes: it was open point A3 before the experiment ("how strictly to check capitalisation").
- **EE6.u** Easy now, harder later if `tags.json` holds such pairs.

**EE7. When several tags share a name, every one of them needs a disambiguation, also the first.**
- **EE7.o1** Allow one plain `Mods` next to `Mods (VS)`: "Mods" would then mean either that one tag or all of them.
- **EE7.w1** It's the literal reading of J1 ("tags that share a name must each have a disambiguation").
- **EE7.w2** Consequence: adding a second `Mods` first needs the existing one to get its disambiguation, and `newtag` says so.
- **EE7.s** Sure.
- **EE7.q** No.
- **EE7.u** Easy.

**EE8. A parent loop (A under B, B under A) is refused, and the message shows the loop.**
- **EE8.o1** Let TagStudio decide: its code only blocks a tag from being its own parent, not longer loops.
- **EE8.w1** In a loop, searching any of the tags finds the chats of all of them, so parents lose their meaning.
- **EE8.s** Very sure.
- **EE8.q** No: finish line A7 asks for it.
- **EE8.u** Easy.

**EE9. Links must start with `http://` or `https://`, use plain characters only, and be unique in the list.**
- **EE9.o1** Accept any text: double-clicking a `.url` file opens whatever it holds, so `file:///C:/...exe` would start a program.
- **EE9.w1** A line break inside a link could add extra settings to the `.url` file.
- **EE9.w2** The same link twice is almost surely the same chat added twice.
- **EE9.s** Very sure.
- **EE9.q** No.
- **EE9.u** Easy.

**EE10. `file` in chat.json may only point to a `.url` file directly inside `chats\`.**
- **EE10.o1** Trust the value: chatlib renames and deletes files by this key, so a wrong value (`..\..\something`) could hit another file.
- **EE10.s** Very sure.
- **EE10.q** No.
- **EE10.u** Easy, but I'd keep it.

**EE11. File names: forbidden characters become `_`; titles are cut at 120 characters and then end in `…`; names Windows reserves (`CON`, `NUL`, …) and a leading dot get a `_` in front.**
- **EE11.o1** Cut without a sign: you couldn't tell a cut title from a complete one.
- **EE11.o2** Drop forbidden characters instead of replacing them: `C++: a/b` and `C++ ab` would look alike.
- **EE11.w1** 120 counts emoji as 2, as Windows does. With your library's folder this stays under Windows' limit of 260 characters for a whole path.
- **EE11.w2** TagStudio always ignores files starting with `._`, so a title like `._notes` would never show up.
- **EE11.s** Sure.
- **EE11.q** No: S6 already set the main rule.
- **EE11.u** Easy: `sync` would rename the files.

**EE12. The short id in the file name is 8 characters; only if another chat's file already has that exact name, the newcomer gets 12, 16, … characters.**
- **EE12.o1** Always use the full id: safe, but the names get 28 characters longer and harder to read.
- **EE12.o2** Refuse the second chat: you couldn't add it at all.
- **EE12.w1** A clash needs the same title and the same first 8 characters. It's very rare with Claude's ids, but other platforms may have other kinds of ids.
- **EE12.s** Sure.
- **EE12.q** No.
- **EE12.u** Easy.

**EE13. When a chat's file isn't where `chat.json` says, chatlib looks for the short id in the name (G1); if several files match, the link inside decides.**
- **EE13.o1** Stop as soon as more than one name matches, as G1 says: that would block chats that share their first 8 characters.
- **EE13.w1** The link inside the file is the surest sign of which chat it belongs to. If that doesn't give exactly one file either, chatlib still stops.
- **EE13.s** Sure.
- **EE13.q** Yes, briefly: it refines G1, a decision you approved.
- **EE13.u** Easy.

**EE14. `init` refuses a folder that already holds other files and is neither a TagStudio library nor a chatlib folder.**
- **EE14.o1** Always go ahead: `init --library C:\Users\damor` by mistake would turn your whole user folder into a TagStudio library.
- **EE14.w1** The way out is simple: use an empty folder, or open the folder once in TagStudio yourself.
- **EE14.s** Sure.
- **EE14.q** No.
- **EE14.u** Easy.

**EE15. New libraries keep TagStudio's own ignore list; `init` only adds the `.chatlib` line.**
- **EE15.o1** Empty the list, as you did in your libraries: then `chat.json` and `tags.json` show up in TagStudio as two untagged files between your chats.
- **EE15.w1** TagStudio's default list hides `*.json`, which happens to be what we want here. In an existing library, chatlib never removes a line you wrote.
- **EE15.s** Fairly sure.
- **EE15.q** Yes: it differs from your own libraries (their list is empty).
- **EE15.u** Trivial: empty the file in TagStudio.

**EE16. The tests are split into files that can run at the same time, each with its own scratch folder and lock.**
- **EE16.o1** Keep one lock for all tests: every run would take as long as all tests together, and tests with the real TagStudio code are slow.
- **EE16.o2** Install a parallel test runner (`pytest-xdist`): one more package to keep up to date for little gain.
- **EE16.s** Sure.
- **EE16.q** No.
- **EE16.u** Easy.

**EEM2. A bug from M1: `check` accepted a `.chatlib` line that TagStudio itself doesn't understand.**
- **EEM2.c** I assumed TagStudio trims spaces in front of an ignore line. It doesn't, and an invisible mark at the start of the file (BOM, which some editors add) breaks the first line too. `check` then said OK while TagStudio would index chatlib's backups. One old test even demanded the wrong result.
- **EEM2.f** `check` now reads the list exactly as TagStudio does. I corrected that one old test and added two new ones. No other old test was changed.
- **EEM2.p** Every claim about TagStudio now comes from its code or a test (rule V4). The agents' 146 facts are saved in [tagstudio-facts.md](tagstudio-facts.md).

**EE17. A title with two or more `%` gets `_` for each of them in the file name.**
- **EE17.o1** Leave them: TagStudio opens files through Windows' command line, which replaces e.g. `%PATH%` with its value, so the file wouldn't open (tested by an agent).
- **EE17.o2** Replace every `%`, also a single one: `100% cotton` would needlessly become `100_ cotton`.
- **EE17.s** Sure.
- **EE17.q** No.
- **EE17.u** Easy.

**EE18. `init` adds the ignore line before it makes `.chatlib\`.**
- **EE18.o1** The other way round: a TagStudio scan in between would add chatlib's files to your library, and TagStudio doesn't remove them again by itself.
- **EE18.s** Very sure.
- **EE18.q** No.
- **EE18.u** Easy.
