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

### M3: writing to TagStudio, lock, backups

**EE19. Each backup is one zip file per write (`.chatlib\backups\<time>_<command>.zip`) with the database, `chat.json` and `tags.json`. Nothing is ever deleted; `check` tells you when they pass 1 GB.**
- **EE19.o1** A folder with plain copies, as C5i said: with 4,000 chats that's 3.9 MB per write against 0.75 MB zipped (measured), and every tagged chat is a write.
- **EE19.o2** Delete old backups automatically: how many to keep is your open question L4, so I don't decide it here.
- **EE19.w1** Making the zip takes less than 0.1 s, and Windows opens zip files without any extra program.
- **EE19.s** Sure.
- **EE19.q** Yes: it changes the form you approved (folder → zip).
- **EE19.u** Easy.

**EE20. Before writing, chatlib saves what it is about to do in `.chatlib\unfinished.json`. If the write is cut off, the next command finishes it first and says so.**
- **EE20.o1** Rely on repeating the same command: if you ran another command instead, the half-done write would look like an edit you made in TagStudio, and chatlib would ask you about something you never did.
- **EE20.o2** Go back to the backup automatically: that would also undo anything you changed in TagStudio since.
- **EE20.w1** Finishing uses the same code as a normal write, so there's no second, rarely used way that could be wrong.
- **EE20.s** Sure.
- **EE20.q** No.
- **EE20.u** Medium: the crash tests build on it.

**EE21. Only one chatlib command writes at a time. A second one waits up to 5 seconds, then stops with exit code 5.**
- **EE21.o1** A plain "I'm busy" file: after a crash it would stay and block everything until you deleted it by hand.
- **EE21.w1** Windows itself holds this lock and frees it when the program ends, however it ends.
- **EE21.s** Very sure.
- **EE21.q** No.
- **EE21.u** Easy.

**EE22. If TagStudio is writing at the same moment, chatlib tries again for about 5 seconds, then stops with a clear message (exit code 5).**
- **EE22.o1** Keep TagStudio's own waiting time of 60 seconds: the command would seem frozen for a minute.
- **EE22.w1** You approved "a few seconds" in A8h. TagStudio's writes take milliseconds, so 5 seconds is plenty.
- **EE22.w2** Some of TagStudio's functions don't wait at all but fail at once (fact T8). chatlib reads the data again and retries those too.
- **EE22.s** Sure.
- **EE22.q** No.
- **EE22.u** Easy.

**EE23. After loading TagStudio's code, chatlib checks that it really is the tested copy: right folder, version and database version. If not, it stops.**
- **EE23.o1** Trust `check`, which reads the versions from files: a wrongly set up Python could still load another copy.
- **EE23.w1** Wrong code could upgrade your library silently. This last look costs nothing.
- **EE23.s** Very sure.
- **EE23.q** No.
- **EE23.u** Easy.

**EE24. A new chat goes into TagStudio complete, with its tags and fields, in one step.**
- **EE24.o1** Add the file first, then each tag and field: slower (4,000 chats: about 25 s more, measured), and a crash in between leaves untagged chats.
- **EE24.s** Sure: tested by an agent, and tested again in chatlib's own tests.
- **EE24.q** No.
- **EE24.u** Easy.

**EE25. Every `.url` file gets its own modified time, at least a millionth of a second apart.**
- **EE25.o1** Leave it to Windows: of 200 files written quickly, 41 shared a time with another one (measured by an agent).
- **EE25.w1** TagStudio recognises renamed files by size and time only, and all Claude links have the same size. With equal times it can hand one chat's tags to another chat's file (tested).
- **EE25.w2** Bonus: if you rename a file in Explorer, TagStudio now finds it again by itself. Before, that was a matter of luck (P2-6).
- **EE25.s** Very sure.
- **EE25.q** No.
- **EE25.u** Easy.

**EE26. If TagStudio has the library open, chatlib still writes, but tells you to reopen the library there. If TagStudio is closed, it says nothing.**
- **EE26.o1** Always say "refresh TagStudio", as II4 says: tests show that isn't enough. New tags stay invisible, and TagStudio may silently skip other new files until the library is reopened (facts W1, W13).
- **EE26.o2** Refuse to write while it's open: safest, but you decided against blocking (II4), and the database itself is safe.
- **EE26.w1** An open library is easy to recognise: TagStudio keeps a helper file (`ts_library.sqlite-wal`) next to the database.
- **EE26.w2** One risk stays: saving an *Edit tag* window that was already open can undo aliases or parents chatlib just wrote. The next `sync` notices and asks you.
- **EE26.s** Fairly sure.
- **EE26.q** Yes: it changes II4, your decision.
- **EE26.u** Easy.

**EE27. After renaming a chat, chatlib also corrects the entry's file name column, which TagStudio forgets.**
- **EE27.o1** Leave it: sorting by file name in TagStudio would keep using the old name for every renamed chat, for good.
- **EE27.o2** Add the renamed file as a new entry and merge the old one into it: only TagStudio's own functions, but the chat would jump to the top of the default order (date added).
- **EE27.w1** It's written through TagStudio's own `Entry` class, with the value TagStudio itself gives new entries, not with raw SQL (A3).
- **EE27.s** Fairly sure.
- **EE27.q** Yes: it's the only write that isn't one of TagStudio's own functions.
- **EE27.u** Trivial: delete a few lines.

**EE28. After every write, chatlib reads the result back from TagStudio and compares it with what it wanted.**
- **EE28.o1** Trust the functions: some of TagStudio's report nothing when they fail (fact Tx2).
- **EE28.w1** If the comparison fails, `unfinished.json` stays, so nothing is forgotten.
- **EE28.s** Very sure.
- **EE28.q** No.
- **EE28.u** Easy.

**EE29. Before a write, chatlib tests the database copy for damage and checks the free disk space (three times the library's files plus 50 MB).**
- **EE29.o1** Only copy it: a damaged database would be backed up and then written to, and you'd notice much later.
- **EE29.w1** Both take a few milliseconds. The disk check is part of A8h.
- **EE29.s** Sure.
- **EE29.q** No.
- **EE29.u** Easy.

**EEM3. My first M3 version had five flaws that tests or my own re-reading found before anything used it.**
- **EEM3.a** After a crash, temp folders stayed in `.chatlib\` for good. Now the next command removes them.
- **EEM3.b** "Is TagStudio open?" was tested against chatlib's own way of opening a library, which behaves differently from the window. The test now uses what the window does.
- **EEM3.c** After TagStudio refused one batch of new chats, the next batches with tags would have failed too: the refused tag objects can't be used again.
- **EEM3.d** When a rename was refused because the name was taken, the file name column was changed anyway.
- **EEM3.e** File times were compared as rounded numbers, so two files could still have got the same time.
- **EEM3.f** All five are fixed; c, d and e have a test that failed first.
- **EEM3.p** c and d came from writing only the simple case in the first test. From now on, tests for refused or repeated calls always include tags and fields.

**EE30. A third P2 script (`tests\p2_test3.py`) covers the TagStudio calls that chatlib added.**
- **EE30.o1** Extend `p2_test.py` itself: it's the reference for the 44 checks in all notes, and mixing old and new checks would blur what was tested when.
- **EE30.o2** Use chatlib's own pytest tests instead: they need pytest and chatlib. The P2 scripts must also run in a fresh Python for a new TagStudio release, and show TagStudio's behaviour without chatlib in between.
- **EE30.w1** A new TagStudio release counts as tested only when the P2 scripts pass. Without the new calls, an update could break chatlib unnoticed.
- **EE30.s** Sure.
- **EE30.q** No: the build plan asks for it.
- **EE30.u** Easy.

**EE31. `.url` files are written without forcing each one onto the disk; `chat.json`, `tags.json` and the backup are forced.**
- **EE31.o1** Force every file: takes about 3 times as long for a big import, to protect 85 bytes that `chat.json` can recreate.
- **EE31.s** Sure.
- **EE31.q** No.
- **EE31.u** Trivial.
