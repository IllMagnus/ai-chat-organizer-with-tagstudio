# Review of the new core, reviewer "core": logic and lost data

Independent agent (2026-12-24), working on a private copy of snapshot `08-core-rewritten`; line numbers are that snapshot's. These are its own working notes; the scripts it names were in a temp folder. What became of each finding: [m4-status.md](m4-status.md).

## NC1. A link corrected by hand counts for more than id + title + file: chatlib mixes up two chats
- where: follow_ids (step "old_by_url" comes before "the id stayed"), how_to_add_again
- script: exp/s1_links.py (A, B, C)
- C: links of two chats swapped in chat.json, ids/titles/files stay -> exit 0, no question: the user's own notes and tags in
  TagStudio change places; the NOTE says "its id was changed", which is not true.
- A/B: chat 0 gets the link chat 1 had (chat 1 deleted, or given a new link) -> sync asks to DELETE chat 0 "(before)", "not in chat.json",
  although it is there with the same id, title and file; the printed "to keep the first" command ends in exit 2 (id with a space);
  --overwrite deletes chat 0's own note and moves chat 1's own note to it.
- (F1 c) Two .url files swapped in Explorer: advice "in chat.json, give this chat that url" for both -> the same two questions come back the
  other way round, for ever (exp/s2_circles.py c). Same cause: follow_ids swaps the two records.

## NC2. "to keep the first" for a field ends in a circle or an error
- where: Planner.keep_field, field_pairs (strips), compare_fields
- script: exp/s2_circles.py a, b
- a: TagStudio's text ends in a space: printed `field ... "Language=C# and Lua "` -> strips -> asks (exit 4) with the same command again, for ever.
- b: text cleared in TagStudio: printed `field ... Language=` -> exit 2 "must be NAME=TEXT".

## NC3. An id that starts with "-" (Character.AI ids: 1 in 64) can't be used in any printed command
- where: quote_word / build_parser; script exp/s2_circles.py d: `untag -aB3... Code` -> exit 2 "arguments are required: TAG"

## NC4. chatlib's record is turned back into chat.json by number only: a tag whose ts_id is null (or exchanged) in tags.json is dropped (or replaced)
- where: Synced.catalog (forms = {ts_id: form}), used by init (files_to_make) and by take_over (Catalog.forgotten)
- script exp/s3_more.py a, a2, b
- b: chat.json lost, one tag has "ts_id": null -> init says "as it was after the last write" -> sync takes that tag off EVERY chat, exit 0, no question.
- a: chat deleted by hand and `add`ed again: "it gets its tags and fields back", but the tag is taken off. a2: ts_ids exchanged -> gets the wrong tag.

## NC5. `remove` right after a chat's id was corrected by hand says "done", but file and entry stay
- where: run_write: follow_ids(last, target) runs after the edit, so the chat is not in target any more -> plan_chat finds nothing
- script exp/s3_more.py c. The next sync asks about the chat again (code needed).

## NC6. init after a cut-off write makes the OLD chat.json; the finished write then keeps it as "your edit" and the same sync silently undoes the hand edits
- where: files_to_make / run_init (don't look at unfinished.json); script exp/s3_more.py d. exit 0, title/fields typed by hand are gone (backup has them).

## NC7. "disambiguation": null advice lacks the "change its name wherever ..." part -> next command exit 3 (exp/s3_more.py f)
- (NC7 more) random follower exp/follow.py: seeds 5005, 5018, 6012, 6030 (disambiguation set/taken off in TagStudio -> advice -> exit 3 in every command);
  seed 6036 (name AND shorthand changed: two lines each give half of the new shown name -> exit 3); seed 6009 (new parent there is a tag that was
  taken out of tags.json: advice doesn't say "add it first" -> exit 3)
- (NC2 more) a field name with "=" in it: the printed command makes a junk field and never ends (seeds 5013, 5020, 5022, 6026)

## NC8. File renamed (without the id) twice, TagStudio looked only in between: the entry with the user's own tags and notes is left behind
- seed 6006 of exp/follow.py; NOTE "TagStudio had no entry for its file, so it's added again". TagStudio's own refresh would have found it (size + time).
  directed: exp/s4_between.py c (own note + Favorite left on an entry without a file after --overwrite), c2 (right after a TagStudio refresh: fine),
  c3 (moved on from one folder outside chats/ to another: "deleted (its file and its entry)", both are still there; overwrite makes a bare second one)

## NC9. A command in between makes chatlib forget that a tag is gone/renamed in TagStudio (record dropped, ts_id -> null) when another tag has its number
- where: next_last_sync.now()/known_numbers, finish_files (ts_id = None); script exp/s4_between.py a (sync asks "tag 'Code' deleted") vs b (after `field` on
  another chat: that question is gone, the sync makes the tag again silently)
- worse and very natural (exp/s5_newtag.py): rename 'Code' to 'Programming' in TagStudio; `tag X Programming` -> "There is no tag 'Programming'... `newtag` makes
  one"; `newtag Programming` -> "done", without a word; the record of 'Code' is gone and its ts_id null. The next sync never mentions the rename: it asks
  about every chat that has the tag ("recommended" to overwrite), and that makes a NEW tag 'Code', puts it on all chats and takes 'Programming' off.

## NC10. A command writes a chat.json that chatlib itself refuses: two chats with the same `file`
- where: execute (chat["file"] = plan.files...) / finish_files: only the scope's chats get their right `file`, nothing checks the result
- script exp/s6_mix.py a, a2 (found by exp/follow.py seed 17040): `file` exchanged or half copied by hand, `tag` on one chat -> "done", then every command: exit 3

## NC11. A chatlib tag put under an own tag that TagStudio shows with brackets ("Lore (Own World)"): advice makes a useless new tag and never ends
- where: how_to_keep (strangers), name_of; script exp/s6_mix.py c (question shows "TagStudio: Lore / chatlib: Lore"), c2 (newtag refused)

## NC12. A copied line in tags.json: after the ts_id is taken out of the line chatlib's message names, sync silently renames the tag in TagStudio
- where: match_tags step 1 / numbers_put_right (only full circles), validate_tags (message names the later line, here the original)
- script exp/s7_copy.py: 'Code' copied above itself as 'Programming' -> message "tag 'Code': ts_id 1003 is also the id of 'Programming'" -> Code: null ->
  exit 0: TagStudio's 'Code' (number, colour, the user's own files) is now 'Programming', a new 'Code' is made for the chats. (old finding DL11, other form)

## NC13. ts_id (or names) of two tags exchanged by hand AND one of them deleted in TagStudio: sync --overwrite takes the other tag off the chats
- where: numbers_put_right is asked again at every look; tags_made() has changed one number of the circle meanwhile, so the 2nd look trusts the wrong number
- script exp/s8_swapdel.py (found by exp/pairs.py, o_swap_ids x t_delete): --dry-run shows 3 lines; the real run also "tag taken off a chat: ...: RiftLauncher",
  "done", exit 0, although chat.json has that tag; NOTE says RiftLauncher was "deleted in TagStudio" (it wasn't). The next sync asks a nonsense question.
