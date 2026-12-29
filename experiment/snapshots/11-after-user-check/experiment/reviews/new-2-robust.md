# Review of the new core, reviewer "robust": crashes, other programs, odd conditions

Independent agent (2026-12-24), working on a private copy of snapshot `08-core-rewritten`; line numbers are that snapshot's. These are its own working notes; the scripts it names were in a temp folder. What became of each finding: [m4-status.md](m4-status.md).

## NR1 (stuck) chatlib writes a chat.json that it refuses itself: every later command stops (exit 3)
- e01_invalid_chatjson.py. execute() line 3413 takes plan.files into `file` and finish_files() writes it without checking.
- A: Explorer rename to a name starting with a no-break space (pasted title), then `tag` -> file: "chats/\xa0my own name__14444444.url" -> all commands: "'file' must be null or a file directly in chats/"
- B: `file` of two chats exchanged by hand, then `field` on one -> both have the same `file` -> all commands: "has the same file as chat ..."
- fix: before finish_files writes (or in execute after 3414): drop own keys that aren't valid (`file` not _is_chat_file or twice -> None), or problems() check of the target before any write.

## NR2 (stuck) A file date before 1980 (or after 2107) on chat.json, tags.json or last-sync.json: every command that writes, and `restore` too, ends in "an error chatlib didn't expect: ValueError: ZIP does not support timestamps before 1980"
- e03_old_dates.py. zip_files() line 1471 (zipfile's strict timestamps). The message names no file, so the user can't know what to do. After 2107: "error: 'H' format requires 0 <= number <= 65535".
- fix: ZipFile(..., strict_timestamps=False), one word (line 1469).

## NR3 (confusing) After a rebuilt TagStudio library, a cut-off `tag`/`field`/... leaves a record that chatlib can't read
- e02_record.py: rebuilt library, `tag` with its code, killed after the new tags were made: the record has two tags with number 1001 -> "can't be read: unexpected content"
- tags_made() line 3389 saves new numbers without clearing the same old numbers of other tags (finish_files does it, 3464).

## NR4 (stuck, only hand-damaged last-sync.json) values of the wrong kind in last-sync.json give "an error chatlib didn't expect" at every command, and last-sync.json isn't named
- e04_last_sync.py: "parents": null, "tags": null, "fields": [], "file": 5, "name": null

## NR5 (stuck/confusing) A restore that fails in the middle leaves the library half restored, or without any database, and the message doesn't say so
- e05_restore.py. A: line 4384 os.replace(new db -> db) is tried only once (no use_file), just when the old database is away already: a scanner holding the new file 0.3 s -> "[WinError 32] ... .chatlib\tmp\restore-..." and .TagStudio has no database any more. TagStudio then opens a new, empty library.
- B: chat.json write-protected -> database is back, chat.json/tags.json/last-sync.json aren't; message: "chat.json is in use by another program, or write-protected". No word that half is done, that running the same restore again finishes it, or which backup holds the state before.
- fix: use_file() around 4384, put old.sqlite back if anything fails before that, and add to every error after the first move: "The restore isn't finished: run it again. How it was before is in <backup>".

## NR6 (data-loss, RB3 only partly fixed) An edit saved in TagStudio while a longer write runs is silently overwritten if this write changes the same thing
- e06_lost_edit.py 1500 (+ e06_window.py as TagStudio's window in another process): sync adds 1,500 chats and changes one field; 4.3 s pass between the look and the field's change; the user's text saved in between is gone, not in the report, not in any backup; next sync: "nothing to do". Report EE66/EE73 promise: "left alone, and the next sync asks", "a gap of milliseconds".
- cause: changed_outside() is asked only before the first change (3379) and after the file part (3191); then tags, entries, tag/untag, fields are done from the old look. Fields come last.
- fix: re-read a field/tag/entry right before changing or removing it and skip it if it isn't as planned (the next round then leaves it and sync asks); or do the changes of existing things before adding new entries.
- F1 also: e08_names.py: any name Windows allows but _is_chat_file refuses (other blanks first, U+0080-9F, U+2028, DEL). 
## NR7 (crash, rare) a .url file whose name has half an emoji (lone surrogate): every `sync` ends in UnicodeEncodeError (conflict_code line 2223; save line 3282), and the file isn't named. e08_names.py
## checked: last-sync.json and unfinished.json of the old version (e07): old last-sync works, old unfinished.json -> clear message, following it works (5 kill points)

## NR8 (minor) After a restore that was cut off, the printed advice "restore <newest>" can be a dead end: a `_restore` backup made while chat.json or the database was missing can't be restored ("There is no item named 'chat.json' in the archive"); older backups work. fuzz.py seed 119. newest_backup() should mean the newest that can be restored; make_backup() on a missing database makes an empty one (sqlite3.connect creates the file).
## checked (e10_folders.py): chats/, .chatlib/, .TagStudio as junctions on the same drive; tmp/backups/last-sync/unfinished/chat.json/.TagStudio as wrong kind (file/folder); read-only lock, last-sync, database, .url: messages name the right path, nothing lost, next command finishes

## NR9 (confusing) Printed commands break in PowerShell when a title, tag or field text has curly double quotes (they can't be typed as " in a file name, so people use them)
- e12_quotes.py runs the printed words through real PowerShell 5.1: rename 04444444 "He said “hello” to me" arrives as ["He said ", "hello to me"] -> chatlib: unrecognized arguments. PowerShell takes “ ” „ as ". quote_word() line 4606 (and quote_path 4588).
- fix: treat “ ” „ like $ and `: use '...', and in it double every one of ' ‘ ’ ‚ ‛. An empty word is dropped by PowerShell 5.1 (never printed, harmless).
## checked: speed (e09): 2,000 chats: first sync 11 s, nothing to do 1.2 s, one command 0.7 s, all titles changed 13.5 s, restore 0.3 s; linear
## checked: real kills (e11) 9 rounds x 4 kills of import/sync/restore/--without-edits/init with edits in between; in-process fuzz (fuzz.py) ~100 seeds: always back in step, no silent loss of texts

## NR10 (minor) `import` into a library that has chats already is quadratic: 500+500 0.9 s, 1000+1000 4.8 s, 2000+2000 22.9 s (e14_import_speed.py): new_chat() -> field_name(catalog, None, name) line 3883 walks through every field of every chat, for every field of every new chat. All while holding the lock. Fix: count the spellings once per import.
## checked: two commands at once as real processes (e13, e15): 23 pairs of sync/add/remove/restore/init: exit 0 or 5, in step afterwards
- NR6 more cases, deterministic (e17_lost_edits2.py): (a) a note added in TagStudio, while new chats are added, to a chat whose removal was agreed before: entry and note are deleted, not mentioned, not in the backup; (b) a field removed here, changed there meanwhile: gone; (c) a field changed on both sides: overwritten. All: exit 0 "done", next sync "nothing to do".
- NR6 fix tried in fixed/chatlib.py (make_fixes.py): before change_field/remove_field read the field again, skip if it isn't the text chatlib saw; then the edit is left, noted and asked about by the next sync (e06 with FIXED=1, 1500 chats). A gap of milliseconds stays: an update with "where value = the old one" would close it.
- F1, F2, F3, F5(first part), NR9 fixes tried too: make_fixes.py, scripts run with FIXED=1: all fine.
- NR5 more (e19_broken_backup.py): disk full while chat.json is put back: TagStudio's side is old, chat.json new, the message only says "No space left on device"; the next `sync` says "done" and has turned TagStudio's side back again. run_restore() never calls check_disk_space().
- NR8 more (e19): if the backup before a restore can't be made (chat.json held by a program), backup_as_it_is() leaves a half-made ..._damaged.zip in backups/, which is then "the newest": list shows it, `init` recommends exactly it, and restoring it fails ("There is no item named 'chat.json' in the archive"). Fix: make the zip in tmp and move it, and let newest_backup() skip zips without chat.json, tags.json and the database.
- load_catalog()'s hint (line 1296) says "`init` makes a missing file (empty)" also when init refuses because there are backups (4473).
## checked: TagStudio's window (another process) syncing 644 times during 25 syncs with 20 renames and 5 Explorer renames each (e18): in step, own tag on all 60

## NR11 (minor) After the clock was ahead once, "the newest backup" stays that one until the date is reached: an --overwrite code works again after a write (7556 twice, against EE70), and `init` recommends an old state as "the newest" (e20_clock.py). newest_backup()/list_backups() line 1399 sort by the date in the name only. Fix: new_backup_path() takes a stamp later than the newest one there.
