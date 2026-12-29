# Review of the finished program, reviewer "user": a newcomer with the README

Independent agent (2026-12-24), on a private copy, following every printed advice literally. Its own working notes. What became of each finding: [m4-status.md](m4-status.md).

## NU1 (dead-end?) Tagging many chats at once in TagStudio's window (60 selected, one click): sync stops, and "A. keep them"
   means copying 60 commands one after the other (30 shown, 60 in differences.txt, mixed with other text). `tag` takes one chat.
   No "keep all". B (recommended if you don't know them) throws the work away. README doesn't warn.
## NU2 (confusing) I delete a chat's block in chat.json by hand (README: "You can edit ... chat.json"), sync stops:
   "`sync` would overwrite 1 change made outside chatlib ... A. keep them ... B. overwrite them". My only change is the deletion,
   so "keep them" reads as "keep my deletion", but A brings the chat back. README says nothing about deleting a chat in chat.json.
## NU3 (minor) forgotten quotes in JSON ("library_dir": C:/..., "parents": [Garden]): only "Expecting value", no hint about quotes.
## NU4 (minor) title/name without quotes: "error: unrecognized arguments: roses in winter", no hint "put it in quotes".

Worked: keep-commands bring tags and fields back; restore, --without-edits; hand renames of tags; csv report by line.

## NU5 (lost-something/wrong chat) add a chat with a wrong link, then correct ONLY its "url" line in chat.json, sync: "link written", no word
   that "id" still holds the old link's id. Then `add <old link> "[Garden] plums"` -> "This chat is in chat.json already: [Garden] apples"
   (untrue), `import` skips plums silently ("1 chat of 2 in the list already"), and `field <plums link> "Mood=plum"` changes apples ("DONE").
## NU6 (wrong-text) import chats.xlsx -> "is a zip file: unzip it, and import the .json or .csv file in it". There is no csv in an Excel file.
## NU7 (confusing) after `restore` to before an import: "140 .url files in chats/ in no chat ...: (5 names), .... if not, you can delete them":
   the full list is nowhere, so I can't tell the 135 others from my good files. README: restore/sync "names the files".
## NU8 (lost-something) a comma lost in chat.json after my last command. Advice: "Earlier copies ... `restore` lists them". I restore the newest:
   that is the state BEFORE my last command, so my last chat (tag, field) is gone from the list. For an emptied file chatlib prints the
   right way (rename it, run init = as after the last write), for a broken one it doesn't.
## NU9 (dead-end) then I undo that restore, as README promises ("A restore can itself be undone"): refused, because the backup holds the broken
   chat.json: "..._restore.zip can't be restored ... chat.json is not valid JSON (line 143 ...)" + again "Earlier copies ... restore". 
   My present chat.json is fine, so I look at line 143 in the wrong file. Way out: `--without-edits` (nothing says so).
## NU10 (minor) title with $100 in README style quotes: saved as "[Shop]  budget"; README should say: single quotes for $ and ".
F9 correction: `--without-edits` on that `_restore` backup is refused in the same way: no way back with chatlib at all (repeated in clean Lib4).
## NU11 (lost-something) an evening in TagStudio (3 Favorites, field Mood, own tag ToRead on a chat), next day `restore <last rename>` to undo a typo:
   all of it is gone; restore and the sync after it don't say a word (sync even says "tags and fields you added yourself in TagStudio stay
   as they are"). README: "Nothing you change in TagStudio is overwritten without asking", "Favorite, are yours and stay". Undo with the
   `_restore` backup works, but only if I notice.
## NU12 (minor) programmer texts: chat.json saved as UTF-16: "'utf-8' codec can't decode byte 0xff in position 0: invalid start byte";
   "Expecting value"; "'parents' must be a list, not "Garden"".
## NU13 (minor) remove on a chat with my Favorite: "to keep the first: don't remove the chat" + "A. ... then run the command again" = circle.
## NU14 (minor) `newtag "Mods (BG3)"` (README: "you use that name for it everywhere") makes a tag literally named so, without disambiguation.
Worked: swap ids, delete all files, emptied chat.json + init, Ctrl+C + next command, window open during restore, deleted parent tag in TagStudio.
