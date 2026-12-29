# Review of M4, reviewer 2: crashes, other programs, odd conditions

Independent agent, working on a copy of snapshot `03-m4-sync` (line numbers are that snapshot's). 18 findings. What became of each is in [m4-status.md](m4-status.md).

## RB1. After a cut-off write, the message says "delete that file", but the only file it names is chat.json

- Severity: data-loss
- Where: chatlib.py:2792 (way_out), used at 2916 and 3054
- Scenario: 1. A sync is cut off, or you save chat.json while a sync runs. 2. The next command prints: "The last write was cut off, and chat.json was edited since, so chatlib can't finish it. To go on without finishing that write: delete that file, then run `sync`". unfinished.json is never mentioned. 3. Taken literally, you delete chat.json, the master file with your newest edits. The message then stays the same, also after `init` has made an empty chat.json. 4. Once the right file is deleted, sync recommends an overwrite that removes every chat (RB2).
- Suggested fix: Name the full path in way_out(): "delete <library>/.chatlib/unfinished.json (NOT chat.json)". Better: a command or option that drops the cut-off write, so nobody deletes files by hand.

## RB2. If chat.json gets lost, following the printed advice deletes every chat

- Severity: data-loss
- Where: chatlib.py:1253 (hint), 2629 (question), 2996 ("recommended")
- Scenario: 1. chat.json is deleted or moved by mistake. 2. sync says only: "`init` makes a missing file (empty)"; the copies in .chatlib/backups/ aren't mentioned. 3. init makes an empty chat.json. 4. sync asks for each chat "still there / not in chat.json" and calls B "recommended if you don't know them". 5. B deletes all .url files and all entries, including your own tags and notes in TagStudio. The word "delete" never appears before that.
- Suggested fix: When chat.json or tags.json is missing but last-sync.json or backups exist, point to the newest backup first. Say "deletes N chats (file, tags and notes)" in the question, don't recommend B for deletions, and refuse or ask separately when most chats would go.

## RB3. An edit saved in TagStudio's window during a sync is silently overwritten, and the report says "done"

- Severity: data-loss
- Where: chatlib.py:2857-2884 (look, backup, then write); 1856 change_field, 1865 remove_field, 1752 change_tag, plan.remove_entries
- Scenario: chatlib reads the library, makes the backup and only then writes, without looking again. If you save the same field, the same tag's aliases or shorthand, or a note on a chat being removed in that time, your edit is replaced. The next sync says "nothing to do". With 4,000 chats the gap is about 2.7 s per sync. Only things this sync is changing itself are at risk.
- Suggested fix: Read `PRAGMA data_version` on one open connection before the look and again just before the first change; if it differs, look again. Tested in exp/e33_fix_gap.py: all 3 cases are then asked about. For the remaining milliseconds, re-read a field or tag right before changing it.

## RB4. An --overwrite code also covers edits nobody was shown

- Severity: data-loss
- Where: chatlib.py:2017 (Conflict.id), 2556/2571 (only the title), 2587 (text cut at 100 characters)
- Scenario: (a) Two chats have the same title. You untag one in TagStudio and get code a9c1, then untag the other. The report still shows one question with the same code, and overwriting undoes both. (b) A long note differs only after character 99. The report shows two identical texts, and if you write on in TagStudio the old code still fits and deletes the new text. (c) The same after a crash: the agreement kept in unfinished.json covers later writing in that note, without a question.
- Suggested fix: Build Conflict.id from the chat id (or tag number) and the full texts, for example a hash of them. Show the part of a long text that differs.

## RB5. One failed write can leave a journal that crashes every later command (TypeError)

- Severity: crash
- Where: chatlib.py:2245 (k.last is None); cause: 2904 sets ts_id before prepare(0) saves the journal at 2912
- Scenario: 1. Add a new tag to tags.json by hand while the file is write-protected or held by a program. 2. sync: "in use by another program, or write-protected". 3. sync again: the same message. 4. Free the file. From now on every sync ends in "TypeError: 'NoneType' object is not subscriptable", and nothing says that .chatlib/unfinished.json must be deleted. One failure is enough if the tag was made in TagStudio first. Two kills in a row do it too.
- Suggested fix: Complete the record when loading the journal: last = fill_in(last, target) in Unfinished.load(). Tested in exp/e34_fixes.py and in 230 fuzz runs (exp/e14_fuzz.py). Also catch unexpected errors in run_write and name the journal's path.

## RB6. Restoring a backup by hand after a crash damages the database or has no effect

- Severity: data-loss
- Where: chatlib.py:1348 (make_backup), 1251, 1379 and 2794 (messages that point to the backups)
- Scenario: After a killed write, or while TagStudio is open, ts_library.sqlite-wal lies next to the database. You unzip the three files over the old ones. SQLite then replays the old -wal over the restored database. The newest backup: the cut-off write is back. An older backup: the database is damaged, and `check` still says OK. No message or document says how to restore, although _way_back (line 3350) knows about the -wal file.
- Suggested fix: Add a `restore <zip>` command (TagStudio closed; removes -wal, -shm and unfinished.json; saves the current state first). Until then, put a short how-to in every zip and in the messages.

## RB7. The newest backup can't undo a sync: its chat.json is already the edited one, and last-sync.json is missing

- Severity: wrong-result
- Where: chatlib.py:1383 (what goes into the zip)
- Scenario: (a) A bad hand edit in chat.json, then sync. Restoring that sync's zip brings back the old database but the edited chat.json. The next sync quietly does it all again, and a deleted chat stays behind as an entry without a file, unmentioned. (b) last-sync.json still describes the later state, so sync claims tags were "deleted" in TagStudio. (c) If you make your own tags after restoring, they get the numbers of chatlib's newer tags. sync shows "tag 'Blender', name: Holiday", and the recommended overwrite renames your tag Holiday to Blender and takes it off your chat.
- Suggested fix: Put last-sync.json into the zip and restore it too. Also save chat.json and tags.json as they were after the last successful sync, so an undo is possible.

## RB8. Chats whose title ends in "?" aren't found by their short id: false "deleted", then a doubled chat

- Severity: wrong-result
- Where: chatlib.py:2075 (short_ids_in)
- Scenario: "why does it fail?" becomes "why does it fail___14444444.url", and the split at "__" gives "_14444444", which never matches (also for : * " / _ at the end). (a) You rename the start of the file name in Explorer: sync says the chat is "deleted (its file and its entry)", and the recommended overwrite makes a second file and entry. Your own tags and notes stay on the old one, which chatlib no longer knows. (b) The same after a cut-off rename whose journal was deleted as told. (c) With last-sync.json lost and `file` empty in chat.json, the double is made without any question.
- Suggested fix: Take every ending after any "__", overlapping ones too: [stem[i+2:] for i in range(len(stem)-1) if stem[i:i+2] == "__"]. Tested in exp/e34_fixes.py. Add titles ending in ? : * and _ to the tests.

## RB9. After a cut-off write, edits in TagStudio to what it had already done are undone or doubled without asking

- Severity: wrong-result
- Where: chatlib.py:2556-2561 and 2168 (a finished step counts as "only our side changed"); 2758 (the journal doesn't record what is done)
- Scenario: A write that gives a chat the tag Code is cut off after TagStudio was changed. In TagStudio you take the tag off again: the next command puts it back without asking. If you rename a tag the write had just made (Blender to Blender 3D), a second tag Blender is made and the chat gets both. A deleted new tag is made again. After a finished write, the same untagging is asked about.
- Suggested fix: Save the journal again once the second look has confirmed TagStudio's part (last = target, with the new tag numbers), and write new tag numbers into it right after the tags are made.

## RB10. An edit of chat.json is overwritten if the editor holds the file while chatlib waits to replace it

- Severity: data-loss
- Where: chatlib.py:2913 (check) and 2919 (use_file retries without checking again)
- Scenario: chatlib compares the file's hash, then tries to replace it for several seconds. If a program has chat.json open for saving at that moment, the replacement fails until it has saved. Then chatlib replaces the freshly saved file and says "done". Needs a program that holds the file open while saving, so it's rare.
- Suggested fix: Compare the hash again inside the retried action, right before each os.replace.

## RB11. Your own copies in .chatlib/ named backup-..., new-... or *.tmp are deleted by any command

- Severity: data-loss
- Where: chatlib.py:1317-1329 (TEMP_NAMES, remove_leftovers)
- Scenario: You keep a copy as .chatlib/backup-before-the-big-cleanup.zip, or unzip one to .chatlib/backup-old/. The next command, even a sync with nothing to do, deletes them without a word.
- Suggested fix: Give temp files a prefix nobody would choose (for example "~chatlib-tmp-") and delete only those.

## RB12. A path too long for Windows is noticed only in the middle of the write and then blocks everything

- Severity: confusing
- Where: chatlib.py:1435
- Scenario: Only where Windows' long paths are off (they're on on this computer). One long title in a deep library folder: sync makes some files, then stops with "too long". Every later command stops the same way. If you shorten the title in chat.json, you get "chat.json was edited since ... delete that file" (RB1).
- Suggested fix: Check all new file paths while planning and refuse before the backup, naming the chat.

## RB13. chats/ missing: the write starts, fails with a raw Windows error and stays unfinished

- Severity: confusing
- Where: chatlib.py:2675 (apply_plan never checks the folder); 1403 (a missing chats/ counts as empty)
- Scenario: You delete or move chats/. Every sync ends with "[WinError 3] The system cannot find the path specified: ....tmp -> ..." and "the next command that writes finishes it first", which it can't. `init` would fix it, but nothing says so. If chats is a file, init fails too, with a raw WinError 183.
- Suggested fix: Before writing: if chats/ is missing, make it (or say "run init"); if it's a file, stop with a clear message.

## RB14. A sync with nothing to do still leaves a "cut-off write" if you save chat.json meanwhile

- Severity: confusing
- Where: chatlib.py:2912-2917 (prepare(0) runs before the hash check)
- Scenario: You save chat.json while Claude runs a sync that changes nothing. chatlib makes a backup and unfinished.json first and only then notices the edit. From then on every command stops until you delete unfinished.json by hand, although nothing had been written. The message is the one from RB1.
- Suggested fix: Do the hash check before prepare(0). If nothing was written yet, just say "chat.json changed meanwhile, run sync again".

## RB15. Traceback when a tag is deleted in TagStudio while chatlib adds chats that use it

- Severity: crash
- Where: chatlib.py:1793 (tags[t] for t in n.tags); call() catches only database errors
- Scenario: A sync adds new chats with the tag Code, and in the same seconds you delete Code in TagStudio: Python traceback "KeyError: 1003" instead of a message. The next sync recovers and asks.
- Suggested fix: Leave a missing tag out (the next look asks about it) or raise TagStudioError. In general, turn unexpected errors in run_write into a message with the "isn't finished" hint.

## RB16. From the 31st difference on, you can't see what the code will overwrite

- Severity: confusing
- Where: chatlib.py:2985-2988
- Scenario: 40 edits in TagStudio: the report shows 30 and "... and 10 more". No option shows the rest, but the printed code overwrites all 40.
- Suggested fix: Write the full list to a text file (for example .chatlib/differences.txt) and name it in the report.

## RB17. init: a raw error for the second of two at once, and a half-made library when chats is a file

- Severity: minor
- Where: chatlib.py:3178 and 3201 (has_library is read before the lock), 3204 (make_folder)
- Scenario: Two inits at once in an empty folder: one works, the other ends with "[WinError 5] Access is denied". A file named chats: init makes .chatlib and .TagStudio first, then fails with WinError 183. No harm; running init again works once chats is out of the way.
- Suggested fix: Look for the database again after taking the lock, and check chats and .chatlib before making anything.

## RB18. The backup waits without a limit if another program locks the database completely

- Severity: minor
- Where: chatlib.py:1368-1373 (Python's backup() repeats forever; the LockedError branch isn't reached)
- Scenario: Only in rollback-journal mode (for example a library on a network drive): with an exclusive lock held for 40 s, the backup waited 40 s without a message instead of stopping after 5 s. In the normal WAL mode it doesn't happen.
- Suggested fix: Use backup(pages=..., progress=...) and raise LockedError from the progress function when the time is up.

## Checked and found right

- All scripts are in C:/Users/damor/AppData/Local/Temp/claude/s/329608623057/scratchpad/review-m4/robust/exp/. Run them from the copy's folder. One change outside exp/: tests/helpers.py read_library now quotes the path, because it failed on # and % (chatlib itself didn't).
- Three syncs at once, 8 times (e10): always in step, no tag made twice. A second sync or init in the middle of the first gets exit 5 with a clear message.
- 90 syncs killed or interrupted (Ctrl+C) at random milliseconds, up to 3 times in a row (e19): all ended exactly like an undisturbed run.
- Full disk simulated at 49 places: backup, journal, .url files, TagStudio's database, JSON files (e21): clear messages, all finished later.
- Fuzz with several crashes, busy or full-disk errors, edits on both sides, Explorer renames, deletions and TagStudio refreshes (e11, e14), with RB5 and RB8 patched in the fuzz: 350 runs. What remained were false alarms of the fuzz and one rare corner: if a chat's link was changed too and the cut-off write is then dropped, a stray or doubled file can stay.
- TagStudio's own sync (Ctrl+R) repeated while chatlib renames and adds chats, 12 rounds with 498 window actions (e20): in step, nothing doubled, no own field or Favorite lost.
- Database locked for 25 s in the normal mode (e09): stops after 5.4 s with a clear message, and the next sync finishes. In rollback mode check stops with "try again in a moment".
- Write-protected chat.json, .url file or database (e08): clear message, finished after fixing. A folder in place of a chat's file is reported as "in use or write-protected", which is slightly misleading.
- Library paths with spaces, #, %, ', emoji, &, ;, =, brackets, $, backticks, accents, and up to 245 characters with long paths on (e15): sync, check, init and the printed overwrite code all work.
- .chatlib deleted: message says run init, then sync is quiet. .TagStudio deleted: refused, nothing changed. .TagStudio is a file, or chat.json is invalid: init refuses and makes nothing.
- init killed at 24 random moments and cut off after 4 of its steps (e31, e32): a second init always completes it.
- Cut-off write whose backups folder is gone, or followed by a rebuilt library or a cleanly restored database (e27): finished correctly.
- chatlib never wrote to a damaged database: the check during the backup stopped it (e30).
- .TagStudio made by init, and the backup zips, are readable only for the owner, administrators and the system. That makes no difference inside your own user folder; not tested with a second Windows account.
