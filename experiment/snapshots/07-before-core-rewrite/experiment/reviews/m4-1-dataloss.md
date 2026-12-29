# Review of M4, reviewer 1: ways to lose data

Independent agent, working on a copy of snapshot `03-m4-sync` (line numbers are that snapshot's). 24 findings. What became of each is in the last column of [m4-status.md](m4-status.md).

## DL1. The way-out message tells the user to delete chat.json (or tags.json)

- Severity: data-loss
- Where: chatlib.py:2790-2795 (way_out), printed by 3054 and 2914-2917; tests/test_crash.py:263 and 307 check the wrong words
- Scenario: A sync is cut off, or stops in the middle because the user typed something in TagStudio meanwhile, and chat.json is edited afterwards. Choice A of the question asks for exactly that edit. The next sync says: '... chat.json was edited since, so chatlib can't finish it. To go on without finishing that write: delete that file, then run `sync`'. The only file named so far is chat.json; unfinished.json is never named. The user deletes his master list, including edits that are in no backup. The same message then comes back, and `init` makes an empty chat.json (see DL6).
- Suggested fix: Name the file: 'delete .chatlib/unfinished.json (not chat.json)'. Tried: only the two tests that check the old words fail.

## DL2. With more than 30 differences the rest is approved unseen, and whole chats to be deleted come last

- Severity: data-loss
- Where: chatlib.py:2983-2988 (shows 30); the code at 2980 covers all
- Scenario: 32 chats untagged in TagStudio, plus one chat deleted from chat.json by mistake that has the user's own Favorite and notes in TagStudio. The question shows 30 untagged chats and '... and 3 more'. Nothing names the chat that will be deleted, not even --dry-run. The printed code deletes its file, entry and notes.
- Suggested fix: List every deletion, and list them first. If the list is long, write all of it to a file in .chatlib/ and name that file. Only give a code for what was shown.

## DL3. Chats with equal titles: several differences are shown as one, and one code covers them all

- Severity: data-loss
- Where: chatlib.py:2016-2018 (Conflict.id has no chat id), 2188 (setdefault drops the second one)
- Scenario: Three chats are called 'New chat'. Two are missing from chat.json; the user meant to delete one. The question shows one 'chat New chat' and 'would overwrite 1 change'. The code deletes two chats. Also: a code given for one 'New chat' still works after the user makes the same edit to the other one.
- Suggested fix: Put the chat id into Conflict.id and into the ASK text. Tested in exp\suggested_1_tested.diff: 2 questions, and the old code is refused.

## DL4. Long notes: both sides look the same in the question, and the code covers later edits

- Severity: data-loss
- Where: chatlib.py:2587 and 2598-2602 (texts cut to 100 characters go into the id), 2628 (60 characters), 2135 (line breaks removed)
- Scenario: The user adds lines at the end of a long note in TagStudio. The question shows the same first 99 characters for TagStudio and chatlib, so there seems to be no difference, and recommends overwriting. If he goes on typing after the question, the same code still works and wipes text nobody was shown. A change in line breaks only also shows two equal texts.
- Suggested fix: Make the id from the whole texts (tested in exp\suggested_1_tested.diff: the old code is refused). Show the texts around the first place where they differ, with line breaks visible.

## DL5. `file` or `id` mixed up by hand in chat.json: two chats' TagStudio entries are merged without asking

- Severity: data-loss
- Where: chatlib.py:2407 and 2426-2435 (entry_ids takes whatever entry is at `file`), 2527-2530 (merge)
- Scenario: `file` is swapped between two chats, or given to the wrong one, or two ids are swapped, or `file` names a bookmark of the user's own. Sync ends with exit 0 and the note 'TagStudio had two entries for it, now merged'. All of chat B's own tags and notes are now on chat A, and B gets a bare new entry.
- Suggested fix: Count an entry as this chat's double only if its file is the chat's own file or no longer exists on the disk. Tested in exp\suggested_1_tested.diff: both chats keep their things.

## DL6. chat.json missing: chatlib's own advice ends in deleting every chat, and never says 'delete'

- Severity: data-loss
- Where: chatlib.py:1253 (hint), 3207-3212 (init), 2629-2633 and 2992-2998 (question)
- Scenario: chat.json is gone (moved, not synced, or DL1). Sync says '`init` makes a missing file (empty) and changes nothing else'. After init, sync asks 'TagStudio: still there / chatlib: not in chat.json' and recommends B. B deletes all .url files and all entries, with the user's own tags and notes. The question never contains 'delete' or 'remove'. The other way, 'add the chat to chat.json again', loses data too: the question doesn't show the chat's tags and fields, so re-adding it without them makes the next sync strip them without asking.
- Suggested fix: init: if last-sync.json or backups exist, don't make an empty chat.json but name the newest backup. Question: say what B does ('deletes 40 chats: file and TagStudio entry'), don't recommend B for deletions, and print the chat's whole block from last-sync.json to paste back.

## DL7. Chats whose ids start alike: one chat's entry is merged into the other, or deleted with it

- Severity: data-loss
- Where: chatlib.py:2100-2105 and 2430-2434 ('lost' entries are matched by short id only)
- Scenario: Two chats have ids like how-do-i-install-... and how-do-i-remove-... (e.g. ids made from the question, as on Perplexity), so both files end in __how-do-i.url. The second file is moved into a subfolder, or renamed twice with TagStudio seeing only the first rename. Sync moves its own tags and notes to the first chat without asking about it. If the first chat was deleted from chat.json, its question lists the other chat's note as its own, and B deletes that note for good. In the subfolder case the sync also breaks off with a StaleDataError.
- Suggested fix: Check on the disk whether the entry's file is really gone (tested in exp\suggested_1_tested.diff: fixes the subfolder case). Don't take a lost entry when more than one chat has that short id: ask instead (the renamed-twice case is still open).

## DL8. Rebuilt library or older database: a new tag of the user's own is taken for a chatlib tag and overwritten

- Severity: data-loss
- Where: chatlib.py:2252-2255 and 2277-2285 (number counts although the name is different)
- Scenario: .TagStudio/ was made anew, or an older database put back. The user makes one tag of his own ('To read again'), which gets number 1000, the old ts_id of 'Vintage Story', and gives it to chats. Sync asks: tag 'Vintage Story', name: 'To read again' there. B (recommended) renames his tag to Vintage Story and takes it off chats. No answer keeps his tag and also restores Vintage Story.
- Suggested fix: When a number's tag has another name and nothing else fits, ask what it is ('number 1004 was Blender, TagStudio calls it Holiday: renamed, or a tag of your own?') and never recommend B. After a rebuild or restore go by names only.

## DL9. After a backup is put back by hand, the user's next edits in TagStudio are undone without asking

- Severity: data-loss
- Where: chatlib.py:1383 (the zip has no last-sync.json), 1968-1977, 2568; 3044-3057 (unfinished.json)
- Scenario: The user puts back all three files of an older zip. last-sync.json stays newer. He then tags a chat in TagStudio as it was before the restore: sync takes the tag off again and sets the note back, exit 0. A new tag of his own that gets a re-used number is also taken off the chat, reported as 'Blender'. The same happens with an older last-sync.json. If unfinished.json is still there, the next sync repeats the overwrite he wanted to undo.
- Suggested fix: Put last-sync.json into every zip. Add a `restore` command, or written steps, that puts back all four files and removes unfinished.json. Nothing explains restoring today.

## DL10. Correcting a chat's id by hand leads to two errors and deletes its own tags and notes

- Severity: data-loss
- Where: chatlib.py:2615-2642 (plan_removal), 2684-2688 (deletes the file before renaming the same file)
- Scenario: The user fixes a wrong id in chat.json; title, file and link stay. Sync asks about the chat as 'not in chat.json', although it is there under the new id. B: 'WinError 2 cannot find the file'. Next sync: StaleDataError. Third sync: done, but the entry was deleted and made again without the user's Favorite and notes.
- Suggested fix: If a chat in chat.json has the same `file` or url as the one that is gone, it's the same chat with a new id: rename it. Never plan to delete a file or entry that another chat uses.

## DL11. ts_id swapped between two tags: the tags are swapped in TagStudio without asking

- Severity: data-loss
- Where: chatlib.py:2241-2250 (a number counts if TagStudio's name fits the last name of that number)
- Scenario: In tags.json the ts_id of 'Code' and 'RiftLauncher' are swapped by hand. Sync renames both tags in TagStudio, exit 0. Chats come out right, but the user's own files with 'Code' are now 'RiftLauncher', and colour and the hidden flag moved to the other tag.
- Suggested fix: If last-sync.json knows a tag's name under another number that tags.json also uses, the numbers were mixed up: go by the names and say so, or stop.

## DL12. An old --overwrite code keeps working forever

- Severity: data-loss
- Where: chatlib.py:2021-2023 (the code depends only on the differences), 2860
- Scenario: Monday: sync asks about a tag taken off in TagStudio, and the user overwrites with b4bc. Friday he takes the tag off again on purpose and repeats the last command from the terminal's history. The code fits again and the edit is overwritten without being shown. The design says an option used out of habit can't do this.
- Suggested fix: Mix something into the code that every write changes, e.g. the newest backup's name. Tried in exp\suggested_2_tried.diff: the old code is refused.

## DL13. Edits saved in TagStudio's window while a sync runs are overwritten without asking

- Severity: data-loss
- Where: chatlib.py:2855-2884 (reads everything, makes the backup, then writes from what it read)
- Scenario: TagStudio is open. The user saves a field, an alias or a note after chatlib has read the library and before it writes. chatlib writes its own value over it, or deletes the entry, exit 0. If he saves after the backup was made, his text is not in the backup either. With 4,000 chats and 300 changes the gap was 1.1 to 1.5 seconds.
- Suggested fix: Keep one connection open and read PRAGMA data_version before reading and again right before the first change; if it differs, look at the library again. Tried in exp\suggested_2_tried.diff: all these cases are then asked about. Close that connection at the end.

## DL14. A changed link is overwritten without asking when chatlib can't read the .url file's form

- Severity: data-loss
- Where: chatlib.py:892-902 (read_url_file), 2506-2508
- Scenario: The user (or a PowerShell command, which often writes UTF-16) puts another link into a chat's .url file, saved as UTF-16 or written 'URL = https://...'. Windows' own function for such files reads both. chatlib finds 'no link' and writes the old link back, exit 0.
- Suggested fix: Read UTF-16 files (byte order mark) and allow spaces around '='. If a file isn't empty and still has no readable link, ask.

## DL15. Rebuilt library: chatlib takes its own new tags for edits by the user and leaves double tags

- Severity: wrong-result
- Where: chatlib.py:2253-2261 (number alone is tried before the name); new numbers are stored only at the end (2902-2904)
- Scenario: The old numbers had a gap, e.g. because the user once made a tag of his own, or tags.json was reordered. .TagStudio/ is made anew and B is given. chatlib makes the tags, looks again with the old numbers and asks nonsense: tag 'Lua', name: 'Blender' there. After B again there are two 'Lua' tags and the chat carries both. An older database put back gives the same nonsense questions.
- Suggested fix: For numbers whose name doesn't fit, look for exactly one tag with the right name first, and only then trust the number. Tested in exp\suggested_1_tested.diff: one question, no double tags.

## DL16. Two cases where both sides changed are not asked about: deleted field, renamed file

- Severity: wrong-result
- Where: chatlib.py:2602 ('or not have'), 2494 (asks only if the title is unchanged), 2493 (ignores upper/lower case)
- Scenario: (1) A field is deleted or renamed in TagStudio and changed in chat.json: it's silently added again. (2) A file is renamed in Explorer or TagStudio and the chat's title changed in chat.json: the user's file name is silently replaced. (3) A file name changed only in upper/lower case is silently changed back.
- Suggested fix: Line 2602: '(not have and before is None)' (tested). Line 2494: drop the title condition and compare names exactly; test_two_entries_after_a_rename... expects no question today and has to change.

## DL17. Titles ending in ? or a quote: the chat's id in the file name isn't recognised

- Severity: wrong-result
- Where: chatlib.py:2075-2078 (short_ids_in splits 'mods___04444444' into '_04444444')
- Scenario: 'How do I install mods?' becomes 'How do I install mods___04444444.url', because ? turns into _. If the user renames that file and keeps the end, chatlib says 'deleted (its file and its entry)', or, if TagStudio wasn't opened since, silently makes a second file. After B the user's own tags and notes stay behind on the renamed file, which chatlib no longer knows.
- Suggested fix: Take the text after every '__', also overlapping ones. Tested in exp\suggested_1_tested.diff: both titles behave the same.

## DL18. Files in subfolders of chats/ count as missing: moves are undone and copies lose their tags

- Severity: wrong-result
- Where: chatlib.py:2100-2105 ('lost' never looks whether the file exists in the subfolder)
- Scenario: Moved to chats/games/: sync silently makes the file again in chats/ and leaves the moved one behind. After every TagStudio refresh, the next sync merges and removes the extra entry again. A copy in chats/favourites/ with its own Favorite and note: its tags and note are moved to the main chat and its entry is removed, exit 0, with only a note.
- Suggested fix: Check the real path on the disk (tested in exp\suggested_1_tested.diff: the copy is left alone and the move is asked about). The question should say 'moved to chats/games/', not 'deleted'.

## DL19. Renamed or moved files are reported as 'deleted (its file and its entry)'

- Severity: wrong-result
- Where: chatlib.py:2408-2411, 2437-2453 (find_file looks only for the id in the name)
- Scenario: The user renames a file to 'KeyLock.url', moves it to another folder of the library, or renames the chats/ folder, and TagStudio follows. chatlib claims the chat was deleted. B makes a second, bare entry; his own tags and notes stay on the old one. A says 'run: remove', which would take the chat out of chat.json. With chats/ renamed, B fails with 'WinError 3' at every run until the folder is made by hand.
- Suggested fix: Before saying 'deleted', look for the chat's link in the other .url files (links are unique in chat.json) and ask 'renamed to KeyLock.url?'. Check that chats/ exists before writing.

## DL20. Deleted chat with a changed link: two codes send each other in circles

- Severity: confusing
- Where: chatlib.py:2632-2639 (the second question comes only after the first is approved)
- Scenario: A chat is deleted from chat.json and its .url file has another link. Sync prints code 1. With code 1 it asks about the link and prints code 2. With code 2 it asks the first question again and prints code 1, and so on. The user can never finish.
- Suggested fix: Ask both questions at once. Tried in exp\suggested_2_tried.diff: one code, done.

## DL21. 'To keep the first' can be impossible to follow, so only overwriting is left

- Severity: confusing
- Where: chatlib.py:2365-2376 (advice), 1087 and 974-984 (refuse it)
- Scenario: In TagStudio the user puts a chatlib tag under the built-in 'Meta Tags', or adds an alias that differs only in case ('RIFT' next to 'Rift'). The advice is to write that into tags.json, but chatlib then refuses tags.json. Every sync stays blocked until he gives up his edit.
- Suggested fix: Leave built-in parents and such aliases alone with a note (like C4), or say plainly that chatlib can't keep it and how to undo it in TagStudio.

## DL22. With few tags, a tag renamed in TagStudio is reported as deleted

- Severity: confusing
- Where: chatlib.py:2252-2255 (needs more than half of the numbers), 2266-2267
- Scenario: Two tags, one renamed in TagStudio and not on any chat yet. The question says 'tag Ideas: deleted'. B makes a second tag 'Ideas'; the user's files stay on 'Good ideas', which chatlib no longer knows.
- Suggested fix: If TagStudio still has a tag with that number, say 'number 1001 is called Good ideas now' instead of 'deleted'.

## DL23. The user's own copies in .chatlib/ are deleted without a word

- Severity: minor
- Where: chatlib.py:1317-1329 (deletes *.tmp, backup-*, new-*)
- Scenario: The user keeps a copy as .chatlib/backup-before-cleanup/ or .chatlib/new-tags.json. The next command that writes deletes it, even when it says 'nothing to do'.
- Suggested fix: Put temp files in .chatlib/tmp/ and empty only that folder.

## DL24. init advises removing the folder that holds TagStudio's own backups

- Severity: minor
- Where: chatlib.py:3180-3183
- Scenario: ts_library.sqlite is missing, e.g. moved away while putting a backup back. init says 'open the folder once in TagStudio, or remove that folder'. .TagStudio/ also holds backups/ts_library_backup_*.sqlite, just what the user needs now.
- Suggested fix: Say 'rename that folder' and name the backups found in .TagStudio/backups/ and .chatlib/backups/.

## Checked and found right

- Matrix of 109 combinations (unchanged / changed / deleted on each side) for tag name, shorthand, category, aliases, parents, disambiguation, chat tags, fields, title/file name, link, whole tag, whole chat: asked exactly when it should, except the two cases in DL16 (exp\m1_matrix.py)
- Over 400 random runs of 3 to 4 rounds with edits on both sides, incl. renamed, moved, copied and deleted files and TagStudio refreshes (exp\fuzz.py): the only real problems were causes listed above, and a second sync right after never changed anything
- Tag renamed differently on both sides, or deleted there and renamed here: asked
- Disambiguation unticked there, parents changed on both sides, category or shorthand changed there while an alias changed here: asked
- All ts_id and all `file` values removed by hand: found again, nothing made twice
- ts_id removed here and tag renamed there; `file` removed here and file renamed there: asked
- Link changed on both sides: asked, both links shown
- Chat deleted there and changed here: asked
- Chat deleted here with own tags, a text field and a date field there: all listed in the question; another field added afterwards makes the old code invalid
- Field changed there and removed here; own field there and the same name added here: asked
- Second entry after a rename TagStudio couldn't follow, with a chatlib tag set on it: asked before merging
- last-sync.json missing: asks instead of overwriting
- Tag dropped from tags.json and renamed in TagStudio: the renamed tag stays, only taken off the chats, as designed
- A tag of the user's own as parent: the 'to keep the first' advice names the right steps (project's own test)
- Project tests against my patched copy (exp\suggested_1_tested.diff): test_conflicts, test_sync, test_catalog 248 passed; test_random and test_crash 21 passed, 2 failed only on the wording from DL1. test_killed_before_every_single_step was not run, because it starts more than 3 processes. chatlib.py in my copy is the original again
