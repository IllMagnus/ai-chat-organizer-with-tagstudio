# What became of the review findings

Checked against the program of 2026-12-24. "EE…" are entries in [report.md](../report.md). Every fix has a test that failed before it.

## Reviewer 1: ways to lose data ([m4-1-dataloss.md](m4-1-dataloss.md))

| Finding | Became |
| --- | --- |
| DL1 | Fixed. A cut-off write is always finished, also when `chat.json` was edited since: the edit wins (EE67). The message for an unreadable record names the full path of that one file |
| DL2 | Fixed. Deletions come first; more than 30 differences are all in `.chatlib\differences.txt` |
| DL3, DL4 | Fixed. The code covers each chat by its id and the whole texts; long texts are shown where they differ |
| DL5 | Fixed. Only chatlib's own record says which file belongs to which chat, not `file` in `chat.json` |
| DL6 | Fixed. `init` makes lost files again as they were (EE68); the question says how many chats would be deleted; `add` brings a chat back with tags and fields (EE69) |
| DL7 | Fixed. Ids that start alike never lead to another chat's entry |
| DL8, DL15, DL22 | Fixed. Which tag is which: EE71 and EE85 |
| DL9 | **Accepted, explained in the README:** go back only with `restore`. Copying files out of a backup by hand leaves chatlib's record of the last write behind |
| DL10 | Fixed. A corrected id is the same chat, found by its link |
| DL11 | Fixed. Numbers that were exchanged by hand are put right by name, with a note |
| DL12 | Fixed. A code works only until the next write (EE70) |
| DL13 | Fixed (EE73), except for the last milliseconds between the look and the change |
| DL14 | Fixed (EE78) |
| DL16 | Fixed, all three cases |
| DL17 | Fixed before (EEM9) |
| DL18, DL19 | Fixed. Files are recognised by their link, in every folder of the library (EE72); copies stay |
| DL20 | Fixed. All questions come at once, with one code |
| DL21 | Fixed. Aliases may differ in capitals (EE79); TagStudio's built-in parents are left alone |
| DL23 | Fixed. Temp files are only in `.chatlib\tmp\` |
| DL24 | Fixed. The message says "rename that folder" and names the backups |

## Reviewer 2: crashes and other programs ([m4-2-robust.md](m4-2-robust.md))

| Finding | Became |
| --- | --- |
| RB1, RB2, RB4, RB8, RB11, RB16 | As DL1, DL6, DL3 and DL4, DL17, DL23, DL2 |
| RB3 | As DL13. **Accepted:** an edit saved in TagStudio in the very milliseconds of the change |
| RB5 | Fixed. The record is complete from the start, and a held file never leads to a crash |
| RB6 | Fixed by `restore` (EE53) |
| RB7 | Fixed by `restore --without-edits` (EE77) |
| RB9 | Fixed for tags (their numbers are in the record) and for everything after TagStudio's part is done. **Accepted:** undoing by hand, right after a crash, exactly what the cut-off write had just done: that looks like "not done yet", and is done again |
| RB10 | Fixed. chatlib looks again at the file before every single try |
| RB12 | Fixed. Too long paths stop the command before anything changes |
| RB13 | Fixed. A missing `chats\` is made again; a file of that name stops with a message |
| RB14, RB15 | Fixed |
| RB17, RB18 | Fixed |

## Reviewer of the documents ([m7-docs.md](m7-docs.md))

| Finding | Became |
| --- | --- |
| DF1, DF2 | As DL1, DL23 |
| DF3 | Fixed. The message says how to go back to a backup of another TagStudio version; the README mentions it |
| DF4 to DF7, DF9, DF10, DF13 to DF19, DF21 to DF33 | Corrected in the documents, and in the program where the message was wrong |
| DF8, DF12 | Corrected at the very end (AI-NOTES; the fingerprint comes with the last run of `chatlib.py test`) |
| DF11 | `sync` now notes tags that TagStudio's search doesn't find by their shown name (EE80), and the README says it |
| DF20 | One line at the top of `RULES.md` and `tagstudio-facts.md` says that their labels are their own. No renaming |
| DF34 | **Left to the user** (EE91): it's a statement about them |

## The reviewer "user", stopped by the plan's limit ([../wip/notes-user.md](../wip/notes-user.md))

Its notes were worked through on 2026-12-24: EE88 to EE90. Not solved: Windows PowerShell removes quotes inside a title before chatlib sees them.

## Review of the new core, 2026-12-24 ([new-1-core.md](new-1-core.md), [new-2-robust.md](new-2-robust.md))

| Finding | Became |
| --- | --- |
| NC1 | Fixed: id, link, title and file together decide which chat is which (EEM13) |
| NC2, NC3, NR9 | Fixed: printed commands work with odd texts, ids that start with `-`, and curly quotes (EEM14, EEM20) |
| NC4, NC6 | Fixed: lists made again name the right tags and keep the edits of a cut-off write (EEM17) |
| NC5, NC7 | Fixed (EEM18) |
| NC8, NC9 | Fixed: an entry renamed twice, a tag renamed in TagStudio before `newtag` (EEM19) |
| NC10, NR1 | Fixed: chatlib never writes a `file` that it refuses itself (EEM16) |
| NC11, NC12 | Fixed: own tags shown with brackets, a copied line in `tags.json` (EEM20) |
| NC13, NR10 | Fixed (EEM21) |
| NR2 to NR5, NR7 | Fixed (EEM18) |
| NR6 | Fixed: everything is read again right before it's changed (EEM15). **Accepted:** about 0.05 s remain |
| NR8 | Fixed: backups made of an incomplete library are called that, and no advice names them (EEM19) |
| NR11 | Fixed: a new backup always sorts after the newest one, also if the clock was ahead once |
| NC14 | Fixed: the number counts before the old name (three edits at once) |

## A newcomer with the README, 2026-12-24 ([new-3-user.md](new-3-user.md))

| Finding | Became |
| --- | --- |
| NU1 | **Not built:** a "keep all" for many changes made in TagStudio is the planned L1 (after 1.0). The README now says how to tag many chats at once |
| NU2 | Fixed: a question about deleted chats says "delete" and "keep the chat"; the README explains it |
| NU3, NU4, NU6 | Fixed: hints about quotes and Excel files |
| NU5 | Fixed: no command hits the wrong chat when only a link was corrected, and `sync` says that the id must follow |
| NU7 | Fixed: the full list of files without a chat is in `.chatlib\files-of-no-chat.txt` |
| NU8, NU9 | Fixed: the advice for a broken file, and for a backup that has one |
| NU10 | Fixed in the README |
| NU11 | Fixed: `restore` says that what was done in TagStudio since then goes, too, and prints the command to get it back |
| NU12, NU13, NU14 | Fixed: hints for a file in another encoding, for `remove` on a chat with own things, and for `newtag "Mods (VS)"` |
