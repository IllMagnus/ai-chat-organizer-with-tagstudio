

# --------------------------------------------------------------------------- planning a write (M4)


class Unclear(Exception):
    """Something about one chat that only the user can decide."""


class Planner:
    """Compares the three sides of a write and says what to change and what to ask.

    Before the first change (`started` is False) all questions are collected, and the plan is made as
    if you agree to every one: so they all come at once, and with the right code the plan is ready.
    Nothing is done without that code. Once a write has started, nothing is asked any more: what was
    changed in TagStudio meanwhile is left as it is, and the next `sync` asks about it.
    """

    def __init__(self, write: Write, actual: Actual, *, started: bool = False) -> None:
        self.write = write
        self.actual = actual
        self.started = started
        self.plan = Plan()
        self.known: list[KnownTag] = []
        self.needed: dict[KnownTag, bool] = {}  # tags asked for so far -> whether they'll be there
        self.named = {tuple(n) for n in write.named}
        self._own_things = 0  # chats with tags or fields of the user's own in TagStudio
        self._paths_by_short_id: dict[str, list[str]] | None = None
        self._strays: dict[str, list[str]] | None = None
        self._short_id_counts: Counter[str] | None = None
        # which chat each file belongs to: only where chatlib itself put it counts, so a `file` that was
        # mixed up by hand in chat.json can't bring two chats together
        self.owners = {file_key(chat["file"]): chat_id for chat_id, chat in write.last.chats.items() if chat["file"]}
        titles = {chat_id: chat["title"] for chat_id, chat in write.last.chats.items()}
        titles.update({chat["id"]: chat["title"] for chat in write.target.chats})
        self._titles = Counter(map(file_key, titles.values()))

    def run(self) -> Plan:
        self.match_tags()
        for tag in self.known:
            if tag.target is not None and (self.write.everything or tag.form in self.write.tags):
                if tag.id is None:
                    self.need(tag)
                else:
                    self.compare_tag(tag)
        if self.write.everything:
            ids = [chat["id"] for chat in self.write.target.chats]
            ids += [chat_id for chat_id in self.write.last.chats if chat_id not in self.write.target.chat_by_id]
        else:
            ids = self.write.chats
        for chat_id in ids:
            try:
                self.plan_chat(chat_id)
            except Unclear as e:
                self.problem(str(e))
                self.plan.unwritten.add(chat_id)
        if self.write.everything:
            self.note_leftovers()
        return self.plan

    # ---- asking and noting

    def ask(self, conflict: Conflict) -> bool:
        """A difference that this write would overwrite: whether to do it."""
        if not self.started:
            self.plan.conflicts.setdefault(conflict.id, conflict)
            return True
        if conflict.id in self.write.approved:
            return True
        self.leave(conflict)
        return False

    def differs(self, conflict: Conflict, *named: str) -> bool:
        """A difference in something that is the same in our files as at the last write: `sync` asks
        about it, other commands leave it as it is and only mention it (W1). But when the user has
        named exactly this (`tag`, `untag` or `rename`), it's done: nothing gets lost by it."""
        if self.write.everything:
            return self.ask(conflict)
        if named in self.named:
            return True
        self.leave(conflict)
        return False

    def leave(self, conflict: Conflict) -> None:
        where = f"in {conflict.side}" if conflict.side == "TagStudio" else "on the disk"
        self.note(f"{conflict.what}: {conflict.there} {where}, but {conflict.here} here. Left as it is; `sync` asks about it")

    def problem(self, text: str) -> None:
        """Something only the user can solve: nothing is written, or, once the write has started, it's
        left as it is, and the next `sync` stops there."""
        if self.started:
            self.note(f"{text}. Left as it is")
        elif text not in self.plan.problems:
            self.plan.problems.append(text)

    def note(self, text: str) -> None:
        if text not in self.plan.notes:
            self.plan.notes.append(text)

    def line(self, kind: str, text: str) -> None:
        self.plan.lines.append((kind, text))

    def shown(self, chat_id: str, title: str) -> str:
        """A chat's title for messages; with its id if another chat has the same title."""
        return title if self._titles[file_key(title)] < 2 else f"{title} ({chat_id})"

    # ---- tags

    def numbers_put_right(self) -> list[int | None]:
        """The numbers (ts_id) in tags.json. If some were exchanged by hand, so that "Code" has the
        number of "Rift" and the other way round, the names count: chats name their tags, too."""
        last, target = self.write.last, self.write.target
        numbers = [tag["ts_id"] for tag in target.tags]
        before = {tag_key(last.shown(n)): n for n in last.tags}
        exchanged = {}  # position in tags.json -> the number that this name had at the last write
        for i, form in enumerate(target.forms):
            number = before.get(tag_key(form))
            if numbers[i] in last.tags and number not in (None, numbers[i]):
                exchanged[i] = number
        # only full circles: "Rift renamed to Code, and Code to Programming" is a real change of names
        while wrong := [i for i, n in exchanged.items() if n not in {numbers[j] for j in exchanged}]:
            for i in wrong:
                del exchanged[i]
        for i, number in exchanged.items():
            numbers[i] = number
        if exchanged:
            names = ", ".join(repr(target.forms[i]) for i in exchanged)
            self.note(f"the numbers (ts_id) of these tags were mixed up in {TAGS_FILE}, and are put right by name: {names}")
        return numbers

    def match_tags(self) -> None:
        """Find out which of TagStudio's tags is which tag of tags.json (F2).

        TagStudio never uses a number again in one library, so the number (ts_id) is normally right,
        also when the tag was renamed there. But in a rebuilt library, or when an older database was
        put back, the same numbers may belong to other tags, also to the user's own. So the number
        counts together with the name; then the name alone; and the number alone only when nothing
        speaks against it. When it's unclear, the tag counts as gone, and the question says why.
        """
        last, target, tags = self.write.last, self.write.target, self.actual.tags
        numbers = self.numbers_put_right()
        spare = {tag_key(last.shown(n)): n for n in last.tags if n not in numbers}
        for form, tag, number in zip(target.forms, target.tags, numbers):
            sure = number is not None
            if number is None:  # its ts_id was lost, e.g. while editing tags.json by hand
                number = spare.pop(tag_key(form), None)
            self.known.append(KnownTag(form, tag, last.tags.get(number), number, sure))
        used = {k.old_id for k in self.known}
        self.known += [KnownTag(last.shown(n), None, tag, n) for n, tag in last.tags.items() if n not in used]
        self.by_old_id = {k.old_id: k for k in self.known if k.old_id is not None}

        by_form: dict[str, list[int]] = {}
        for tag in tags.values():
            parent = tags.get(tag.disambiguation)
            form = f"{tag.name} ({parent.shorthand or parent.name})" if parent else tag.name
            if tag.id >= FIRST_FREE_TAG_ID:
                by_form.setdefault(tag_key(form), []).append(tag.id)
        taken: set[int] = set()

        def found(known: KnownTag, tag_id: int) -> None:
            known.id, known.state = tag_id, "found"
            taken.add(tag_id)
            if known.target is not None and known.old_id not in (None, tag_id):
                self.note(f"tag {known.form!r} found again by its name: number {known.old_id} -> {tag_id}")

        def names(known: KnownTag) -> list[tuple[str, int | None]]:
            """Its name and disambiguation, at the last write and now."""
            both = [known.last] if known.last else []
            both += [synced_tag(target, known.target)] if known.target else []
            return [(tag_key(t["name"]), t["disambiguation"]) for t in both]

        # 1. the number and the name fit
        for k in self.known:
            there = tags.get(k.old_id)
            if there is not None and (tag_key(there.name), not_built_in(there.disambiguation)) in names(k):
                found(k, k.old_id)
        # 2. the name alone: a new entry in tags.json, or a rebuilt library
        for shown in (lambda k: k.form, lambda k: k.last and last.shown(k.old_id)):
            for k in self.known:
                if k.id is None and k.target is not None and k.state == "new" and (form := shown(k)):
                    fitting = [i for i in by_form.get(tag_key(form), []) if i not in taken]
                    if len(fitting) == 1:
                        found(k, fitting[0])
                    elif fitting:
                        k.state = "unclear"
        # 3. the number alone: the tag was renamed or moved in TagStudio
        written = [k for k in self.known if k.last is not None]
        trust_numbers = 2 * sum(k.id == k.old_id for k in written) > len(written)
        for k in self.known:
            there = tags.get(k.old_id)
            if k.id is not None or k.target is None or k.state == "unclear" or there is None or there.id in taken:
                continue
            if k.last is None:
                right = k.old_id in self.write.made
            else:
                same_name = tag_key(there.name) in [name for name, _parent in names(k)]
                right = k.sure and (same_name or trust_numbers and not self.taken_off_every_chat(k))
            if right:
                found(k, k.old_id)
        for k in self.known:
            if k.state == "new" and (k.last is not None or k.old_id in self.write.made):
                k.state = "gone"

        self.by_id = {k.id: k for k in self.known if k.id is not None}
        self.by_form = self.plan.tags_by_form = {k.form: k for k in self.known if k.target is not None}
        gone = [k for k in written if k.target is not None and k.state == "gone"]
        if self.write.everything and len(gone) >= 3 and len(gone) == sum(k.target is not None for k in written):
            self.note(f"TagStudio has none of the tags in {TAGS_FILE}: its library looks new or rebuilt")
        dropped = [k.form for k in self.known if k.target is None and k.id is not None]
        if self.write.everything and dropped:
            self.note(f"no longer in {TAGS_FILE}, but TagStudio keeps the tag itself: {', '.join(sorted(dropped))}")

    def taken_off_every_chat(self, known: KnownTag) -> bool:
        """Whether chats had this tag at the last write, and none that is still there has its number now:
        then the number probably belongs to another tag."""
        had_it = False
        for chat in self.write.last.chats.values():
            if known.old_id in chat["tags"] and chat["file"]:
                for entry_id in self.actual.ids_at(chat["file"]):
                    entry = self.actual.entry(entry_id)
                    if entry is not None:
                        had_it = True
                        if known.old_id in entry.tags:
                            return False
        return had_it

    def need(self, tag: KnownTag) -> bool:
        """This tag must be in TagStudio: plan to make it, after its parents. False: it's left alone."""
        if tag.id is not None:
            return True
        if tag not in self.needed:
            self.needed[tag] = self._plan_new_tag(tag)
        return self.needed[tag]

    def _plan_new_tag(self, tag: KnownTag) -> bool:
        if tag.state == "unclear":
            self.problem(f"TagStudio has several tags shown as {tag.form!r}: rename or delete all but one there (Tag Manager)")
            return False
        if tag.state == "gone":
            there, keep = "deleted", f"remove it from {TAGS_FILE}, and from the chats in {CHATS_FILE}"
            other = self.actual.tags.get(tag.old_id)
            if other is not None and other.id not in self.by_id:
                there = f"deleted, or renamed: its number {other.id} is now the tag {other.name!r}"
                same = self.how_to_keep(tag, "name", other.name)
                keep = f"if {other.name!r} is this tag, {same}. If it was deleted, {keep}"
            if not self.ask(Conflict(f"tag {tag.form!r}", there, f"in {TAGS_FILE}", keep, unsure=other is not None)):
                return False
        if not all([self.need(self.by_form[parent]) for parent in tag.target["parents"]]):
            return False
        self.plan.new_tags.append(tag)
        self.line("tag made", tag.form)
        return True

    def sides(self, tag: KnownTag) -> tuple[dict, dict, dict | None]:
        """A tag's own properties as tags.json wants them, as TagStudio has them, and as chatlib last
        wrote them. Other tags are KnownTags, or plain numbers when chatlib doesn't know them. That a
        tag is under one of TagStudio's built-in tags is the user's own business, like C4."""
        there, t, last = self.actual.tags[tag.id], tag.target, tag.last
        want = {
            "name": t["name"],
            "shorthand": t["shorthand"],
            "aliases": frozenset(t["aliases"]),
            "parents": frozenset(self.by_form[p] for p in t["parents"]),
            "disambiguation": None if t["disambiguation"] is None else self.by_form[t["disambiguation"]],
            "category": t["category"],
        }
        shown_under = not_built_in(there.disambiguation)
        has = {
            "name": there.name,
            "shorthand": there.shorthand,
            "aliases": there.aliases,
            "parents": frozenset(self.by_id.get(p, p) for p in there.parents if not_built_in(p) is not None),
            "disambiguation": self.by_id.get(shown_under, shown_under),
            "category": there.category,
        }
        was = last and {
            "name": last["name"],
            "shorthand": last["shorthand"],
            "aliases": frozenset(last["aliases"]),
            "parents": frozenset(self.by_old_id.get(p, p) for p in last["parents"]),
            "disambiguation": self.by_old_id.get(last["disambiguation"], last["disambiguation"]),
            "category": last["category"],
        }
        return want, has, was

    def is_written(self, tag: KnownTag) -> bool:
        """Whether TagStudio has this tag exactly as tags.json wants it."""
        if tag.target is None or tag.id is None:
            return False
        want, has, _was = self.sides(tag)
        return want == has

    def name_of(self, ref: object) -> str:
        if isinstance(ref, KnownTag):
            return ref.form
        return self.actual.tags[ref].name if ref in self.actual.tags else f"tag number {ref}"

    def readable(self, key: str, value: object) -> str:
        if key == "aliases":
            return ", ".join(sorted(value)) or "none"
        if key == "parents":
            return ", ".join(sorted(map(self.name_of, value))) or "none"
        if key == "category":
            return "yes" if value else "no"
        if value is None:
            return "none"
        return self.name_of(value) if key == "disambiguation" else str(value)

    def how_to_keep(self, tag: KnownTag, key: str, value: object) -> str:
        """What to do to keep TagStudio's side of a tag's property."""
        refs = value if key == "parents" else [value] if key == "disambiguation" else []
        strangers = sorted(self.name_of(r) for r in refs if r is not None and not isinstance(r, KnownTag))
        if key == "parents":
            value = sorted(map(self.name_of, value))
        elif key == "aliases":
            value = sorted(value)
        elif key == "disambiguation" and value is not None:
            value = self.name_of(value)
        if self.write.command == "newtag" and tag.last is None:  # not in tags.json yet, so there's nothing to edit
            texts = value if isinstance(value, list) else [] if value in (None, False) else [str(value)]
            option = {"aliases": "--alias", "parents": "--parent"}.get(key, f"--{key}")
            words = "" if key == "category" else "".join(f" {quote_word(t)}" for t in texts)
            return f"run your command again with {option}{words}" if texts else f"run your command again without {option}"
        first = f"add {' and '.join(map(repr, strangers))} to {TAGS_FILE} first (`newtag`), then " if strangers else ""
        text = f'{first}in {TAGS_FILE}, give this tag "{key}": {json.dumps(value, ensure_ascii=False)}'
        if key in ("name", "shorthand"):  # both are part of how tags are shown, and chat.json names them that way
            new, shown = {**tag.target, key: value}, {}
            if key == "name":
                shown[tag.form] = value + tag.form[len(tag.target["name"]) :]
            for form, t in self.write.target.tag_by_form.items():
                if t["disambiguation"] == tag.form:
                    shown[form] = f"{t['name']} ({new['shorthand'] or new['name']})"
            lists = [c["tags"] for c in self.write.target.chats] + [t["parents"] for t in self.write.target.tags]
            in_use = {name for names in lists for name in names}
            changed = [f"{old!r} -> {now!r}" for old, now in shown.items() if old != now and old in in_use]
            if changed:
                text += f", and change its name wherever {CHATS_FILE} and {TAGS_FILE} use it: {', '.join(changed)}"
        return text

    def compare_tag(self, tag: KnownTag) -> None:
        """Plan the changes to a tag's own properties."""
        want, has, was = self.sides(tag)
        changes: dict[str, object] = {}
        for key, wanted in want.items():
            if has[key] == wanted:
                continue
            there, here = self.readable(key, has[key]), self.readable(key, wanted)
            only_ours = was is not None and has[key] == was[key]
            # a tag of the user's own that chatlib takes over: adding something to it loses nothing
            only_more = was is None and (not has[key] or isinstance(wanted, frozenset) and has[key] <= wanted)
            if not only_ours and not only_more:
                keep, renamed = self.how_to_keep(tag, key, has[key]), key == "name" and was is not None
                if renamed:
                    keep += f'. Or, if {there!r} is another tag of yours, give this one "ts_id": null'
                if not self.ask(Conflict(f"tag {tag.form!r}, {key}", there, here, keep, unsure=renamed)):
                    continue
            changes[key] = wanted
            self.line("tag changed", f"{tag.form}: {key} {there} -> {here}")
        if "parents" in changes:
            there = self.actual.tags[tag.id]
            if not all([self.need(parent) for parent in want["parents"]]):
                return
            changes["parents"] = want["parents"] | {p for p in there.parents if not_built_in(p) is None}
            # TagStudio clears the disambiguation when the parents change
            changes["disambiguation"] = want["disambiguation"]
            if want["disambiguation"] is None and not_built_in(there.disambiguation) is None:
                changes["disambiguation"] = there.disambiguation
        if changes:
            self.plan.change_tags.append((tag, changes))

    # ---- chats: files

    def plan_chat(self, chat_id: str) -> None:
        target = self.write.target.chat_by_id.get(chat_id)
        last = self.write.last.chats.get(chat_id)
        if target is None:
            if last is not None:
                self.plan_removal(chat_id, last)
            return
        title = self.shown(chat_id, target["title"])
        found = self.find_file(chat_id, {target["url"], last["url"]} if last else {target["url"]}, last)
        entry_ids = self.entry_ids(chat_id, found, last)
        if found is None and last is not None and not entry_ids:
            keep = f"run: remove {chat_id}"
            conflict = Conflict(f"chat {title}", "deleted (its file and its entry)", f"in {CHATS_FILE}", keep, chat=chat_id)
            if not self.ask(conflict):
                self.plan.unwritten.add(chat_id)
                return
        path = self.plan_file(target, last, found, bool(entry_ids))
        self.owners[file_key(path)] = chat_id
        if is_direct(path):
            self.plan.files[chat_id] = nfc(path)
        if entry_ids:
            self.plan_entry(target, last, path, entry_ids)
            return
        tags = [self.by_form[form] for form in target["tags"]]
        there = [tag for tag in tags if self.need(tag)]
        if len(there) == len(tags) or self.started:
            self.plan.new_entries.append((path, there, target["fields"]))
            self.line("chat added", title + (f"  [{', '.join(t.form for t in there)}]" if there else ""))
        if found is not None and last is not None:
            self.note(f"{title}: TagStudio had no entry for its file, so it's added again")

    def known_path(self, chat_id: str, last: dict | None) -> str | None:
        """Where chatlib last put a chat's file."""
        path = last and last["file"]
        return path if path and self.owners.get(file_key(path)) == chat_id else None

    def find_file(self, chat_id: str, links: set[str], last: dict | None, *, own_place: bool = False) -> str | None:
        """Where a chat's .url file is now; None: it's gone.

        Where chatlib last put it, or found by its link (G1): first among the files in chats/ whose
        name ends with the chat's short id. If chatlib had written it before, then also among all
        others that belong to no chat: renamed without the id, or moved to another folder.
        own_place: leave out this last step.
        """
        known = self.known_path(chat_id, last)
        if known and (there := self.actual.files.get(file_key(known))):
            return there.path
        steps = [self.paths_with_id(chat_id, links)]
        if last is not None and not own_place:
            strays = self.strays_with(links)
            steps += [[p for p in strays if is_direct(p)], [p for p in strays if not is_direct(p)]]
        for paths in steps:
            if len(paths) > 1:
                paths = [p for p in paths if self.actual.ids_at(p)] or paths
            if len(paths) > 1:
                names = ", ".join(map(in_chats, paths))
                chat = self.write.target.chat_by_id.get(chat_id) or last
                raise Unclear(f"several files hold the link of {self.shown(chat_id, chat['title'])}: {names}. Delete all but one")
            if paths:
                return paths[0]
        return None

    def paths_with_id(self, chat_id: str, links: set[str]) -> list[str]:
        """Files directly in chats/ with a chat's short id in the name and one of these links inside."""
        if self._paths_by_short_id is None:
            self._paths_by_short_id = {}
            for file in self.actual.files.values():
                for short in short_ids_in(file_name(file.path)) if is_direct(file.path) else ():
                    self._paths_by_short_id.setdefault(short, []).append(file.path)
        found: dict[str, None] = {}
        for short in id_prefixes(chat_id):
            found.update(dict.fromkeys(self._paths_by_short_id.get(file_key(short), ())))
        return [p for p in found if self.owners.get(file_key(p), chat_id) == chat_id and self.actual.link(p) in links]

    def strays_with(self, links: set[str]) -> list[str]:
        """All .url files with one of these links that belong to no chat, wherever they are."""
        if self._strays is None:
            self._strays = {}
            in_chats_dir = [f.path for key, f in self.actual.files.items() if key not in self.owners]
            for path in [*in_chats_dir, *self.actual.url_files_elsewhere()]:
                if link := self.actual.link(path):
                    self._strays.setdefault(link, []).append(path)
        return [p for link in sorted(links) for p in self._strays.get(link, ()) if file_key(p) not in self.owners]

    def entry_ids(self, chat_id: str, found: str | None, last: dict | None) -> list[int]:
        """A chat's entries in TagStudio. After a file was renamed outside chatlib, TagStudio may still
        have the entry at the old path, or have made a second one. An old path counts only if no file
        is there: a file that is there has its own entry."""
        paths = []
        known = self.known_path(chat_id, last)
        if known and file_key(known) not in self.actual.files:
            paths.append(known)
        if found:
            paths.append(found)
        for short in id_prefixes(chat_id):
            for path in self.actual.lost.get(file_key(short), ()):
                if self.owners.get(path, chat_id) == chat_id and self.is_only_one_with(short):
                    paths.append(path)
        ids: dict[int, None] = {}
        for path in paths:
            ids.update(dict.fromkeys(self.actual.ids_at(path)))
        return list(ids)

    def is_only_one_with(self, short: str) -> bool:
        """Whether no two chats share this short id: ids made of words often start alike."""
        if self._short_id_counts is None:
            ids = self.write.last.chats.keys() | self.write.target.chat_by_id.keys()
            self._short_id_counts = Counter(file_key(s) for chat_id in ids for s in id_prefixes(chat_id))
        return self._short_id_counts[file_key(short)] < 2

    def free_path(self, chat: dict, own: str | None) -> str:
        """The path for a chat's file: where it is now if the name still fits, or a new one."""
        chat_id = chat["id"]

        def taken(name: str) -> bool:
            key = file_key(f"{CHATS_DIR}/{name}")
            return (key in self.actual.files and key != (own and file_key(own))) or self.owners.get(key, chat_id) != chat_id

        names = [f"{file_title(chat['title'])}__{short}.url" for short in id_prefixes(chat_id)]
        path = f"{CHATS_DIR}/{chat_file_name(chat['title'], chat_id, {file_key(n) for n in names if taken(n)})}"
        whole = str(self.actual.lib.library_dir / path)
        if len(whole) > PATH_LIMIT and not _long_paths_work():
            raise Unclear(
                f"The path of {self.shown(chat_id, chat['title'])} is too long for Windows ({len(whole)} characters,"
                f" {PATH_LIMIT} at most): give it a shorter title, or move the library to a folder nearer to the top"
            )
        return path

    def plan_file(self, chat: dict, last: dict | None, found: str | None, has_entry: bool) -> str:
        """Make, rename or repair the chat's .url file; returns its path afterwards."""
        chat_id, url = chat["id"], chat["url"]
        title = self.shown(chat_id, chat["title"])
        if found is None:
            path = self.free_path(chat, None)
            self.plan.write_files.append((path, url))
            if has_entry:
                self.note(f"{title}: its file was missing, so it's made again")
                self.line("file made again", in_chats(path))
            return path
        path = found
        if not is_direct(found) or not name_fits(file_name(found), chat["title"], chat_id):
            wanted = self.free_path(chat, found)
            rename = True
            if last is not None and nfc(found) != last["file"]:  # renamed or moved outside chatlib
                keep = f"run: rename {chat_id} {quote_word(title_in(file_name(found), chat_id))}"
                if not is_direct(found):
                    keep = (
                        "chatlib keeps its files directly in chats/, so it can't stay there. To have it in that folder"
                        " too, put a copy there afterwards"
                    )
                conflict = Conflict(f"{title}, file name", in_chats(found), in_chats(wanted), keep, "the file", chat=chat_id)
                rename = self.differs(conflict, "title", chat_id)
                if not rename:
                    self.plan.left.setdefault(chat_id, {})["file"] = last["file"]
            if rename:
                path = wanted
                self.plan.rename_files.append((found, path))
                self.line("chat renamed", f"{in_chats(found)} -> {in_chats(path)}")
        link = self.actual.link(found)
        if link != url:
            if link == "":
                rewrite = True
                self.note(f"{title}: its file was empty, so it's written again")
            elif last is not None and link == last["url"]:
                rewrite = True
            else:
                keep = f"in {CHATS_FILE}, give this chat that url (or move the right file back)"
                shown = "no link that chatlib can read" if link is None else link
                rewrite = self.ask(Conflict(f"{title}, link in its file", shown, url, keep, "the file", chat=chat_id))
            if rewrite:
                self.plan.write_files.append((path, url))
                self.line("link written", f"{title}: {url}")
        return path

    # ---- chats: entries, tags, fields

    def plan_entry(self, chat: dict, last: dict | None, path: str, entry_ids: list[int]) -> None:
        main, *doubles = entry_ids
        entries = [e for e in map(self.actual.entry, entry_ids) if e is not None]
        if not entries:
            return  # removed this very moment: the next look at the library shows it
        for double in doubles:
            # TagStudio made a second entry when it met a renamed file before chatlib did
            self.plan.merges.append((double, main))
            self.note(f"{self.shown(chat['id'], chat['title'])}: TagStudio had two entries for it, now merged")
        if entries[0].path != nfc(path):
            self.plan.moves.append((main, path))
        elif entries[0].filename != nfc(file_name(path)):
            self.plan.file_columns.append((main, path))
        if any(written == path for written, _link in self.plan.write_files[-1:]):
            self.plan.new_dates.append((main, path))
        tags = frozenset().union(*(e.tags for e in entries))
        fields = [f for e in entries for f in e.fields]
        actions = [*self.compare_tags(chat, last, main, tags), *self.compare_fields(chat, last, main, fields)]
        if not doubles:  # after a merge the fields are new ones: the next look at the library handles them
            for action in actions:
                action()

    def compare_tags(self, chat: dict, last: dict | None, entry_id: int, there: frozenset[int]) -> Iterator[Callable[[], None]]:
        chat_id, plan = chat["id"], self.plan
        title = self.shown(chat_id, chat["title"])
        want = {self.by_form[form]: None for form in chat["tags"]}
        was = {self.by_old_id[n] for n in last["tags"] if n in self.by_old_id} if last else set()
        has = {self.by_id[n]: None for n in sorted(there) if n in self.by_id}
        if self.write.everything and any(n not in self.by_id for n in there):
            self._own_things += 1
        for tag in want:
            if tag in has:
                continue
            is_named = ("tag", chat_id, tag.form) in self.named
            if tag in was and tag.id is not None and not (self.started and tag.id != tag.old_id):
                keep = f"run: untag {chat_id} {quote_word(tag.form)}"
                conflict = Conflict(f"{title}, tag {tag.form!r}", "not tagged", "tagged", keep, chat=chat_id)
                add = self.differs(conflict, "tag", chat_id, tag.form)
            elif tag in was and tag.id is None and not self.write.everything and not is_named:
                self.note(f"tag {tag.form!r} was deleted in TagStudio; `sync` asks about it")
                add = False
            else:  # a new tag for this chat, or one that this very write has made again
                add = self.need(tag)
            if add:
                self.line("tag added to a chat", f"{title}: {tag.form}")
                yield lambda tag=tag: plan.tag_chats.setdefault(tag, []).append(entry_id)
        for tag in has:
            if tag in want or (tag.target is None and tag not in was):
                continue  # as it should be, or a tag chatlib no longer manages
            remove = tag in was
            if not remove:
                keep = f"run: tag {chat_id} {quote_word(tag.form)}"
                conflict = Conflict(f"{title}, tag {tag.form!r}", "tagged", "not tagged", keep, chat=chat_id)
                remove = self.differs(conflict, "tag", chat_id, tag.form)
            if remove:
                self.line("tag taken off a chat", f"{title}: {tag.form}")
                yield lambda tag=tag: plan.untag_chats.setdefault(tag, []).append(entry_id)

    def compare_fields(self, chat: dict, last: dict | None, entry_id: int, there: list[TsField]) -> Iterator[Callable[[], None]]:
        chat_id, plan = chat["id"], self.plan
        title = self.shown(chat_id, chat["title"])
        want, was = chat["fields"], last["fields"] if last else {}
        if self.write.everything and any(not f.is_text or f.name not in want for f in there):
            self._own_things += 1
        for name in [*want, *(n for n in was if n not in want)]:
            wanted, before = want.get(name), was.get(name)
            have = [f for f in there if f.is_text and f.name == name]
            if wanted is not None and any(same_text(f.value, wanted) for f in have):
                continue
            unchanged = [f for f in have if before is not None and same_text(f.value, before)]
            shown = [side_by_side(f.value, wanted or before or "") for f in have]
            conflict = Conflict(
                f"{title}, field {name!r}",
                " / ".join(text for text, _here in shown) or "no such field",
                "removed" if wanted is None else shown[0][1] if shown else repr(shorten(wanted)),
                self.keep_field(chat_id, have[0]) if have else f"run: field {chat_id} --remove {quote_word(name)}",
                chat=chat_id,
                whole="\n".join([wanted or "", *(f.value for f in have)]),
            )
            if wanted is None:  # taken out of chat.json
                gone = unchanged
                if have and not unchanged:
                    if self.ask(conflict):
                        gone = have
                    else:
                        plan.left.setdefault(chat_id, {}).setdefault("fields", {})[name] = before
                for f in gone:
                    self.line("field removed", f"{title}: {name}")
                    yield lambda f=f: plan.remove_fields.append((entry_id, f))
                continue
            is_named = ("field", chat_id, name) in self.named
            if before is not None and same_text(before, wanted) and not is_named:  # only TagStudio's side changed
                act = self.differs(conflict)
            elif unchanged or not have and (before is None or is_named):  # only our side changed
                act = True
            else:
                act = self.ask(conflict)
            if not act:
                continue
            old = (unchanged or have or [None])[0]
            if old is None:
                self.line("field added", f"{title}: {name} = {shorten(wanted)}")
                yield lambda name=name, wanted=wanted: plan.add_fields.append((entry_id, name, wanted))
            else:
                self.line("field changed", f"{title}: {name} = {shorten(wanted)}")
                yield lambda old=old, wanted=wanted: plan.change_fields.append((entry_id, old, wanted))

    def keep_field(self, chat_id: str, there: TsField) -> str:
        """How to take over TagStudio's text of a field."""
        if "\n" in there.value or len(there.value) > 200:
            return f"in {CHATS_FILE}, give this chat the field {json.dumps(there.name)} with TagStudio's text"
        return f"run: field {chat_id} {quote_word(f'{there.name}={there.value}')}"

    # ---- chats: removing

    def plan_removal(self, chat_id: str, last: dict) -> None:
        """The chat isn't in chat.json (any more): delete its file and its entry (C3). A file that was
        moved to another folder, or renamed without the chat's id, is left where it is."""
        title = self.shown(chat_id, last["title"])
        found = self.find_file(chat_id, {last["url"]}, last, own_place=True)
        entry_ids = self.entry_ids(chat_id, found, last)
        if found is None:
            elsewhere = ", ".join(map(in_chats, self.strays_with({last["url"]})))
            if elsewhere:
                self.note(f"{title}: there's another file with its link, which stays: {elsewhere}")
            if not entry_ids:
                return
        extras, whole = [], []
        for entry in filter(None, map(self.actual.entry, entry_ids)):
            own = [n for n in sorted(entry.tags) if n in self.actual.tags and self.tag_added_there(n, last)]
            extras += [f"tag {self.name_of(self.by_id.get(n, n))!r}" for n in own]
            for f in entry.fields:
                if not f.is_text or f.name not in last["fields"] or not same_text(f.value, last["fields"][f.name]):
                    extras.append(f"field {f.name!r}: {shorten(f.value, 60)!r}")
                    whole.append(f.value)
        there = f"has things added there: {', '.join(extras)}" if extras else "still there"
        agreed = True
        if self.write.everything or extras:
            here = f"not in {CHATS_FILE}" if self.write.everything else "to be removed"
            keep = self.how_to_add_again(chat_id, last) if self.write.everything else "don't remove the chat"
            whole_text = "\n".join(whole)
            agreed = self.ask(Conflict(f"chat {title}", there, here, keep, chat=chat_id, whole=whole_text, deletes_chat=True))
        if found is not None and self.actual.link(found) not in ("", last["url"]):
            link = self.actual.link(found) or "no link that chatlib can read"
            keep = "rename that file, so that it isn't taken for this chat"
            conflict = Conflict(f"{title}, link in its file", link, last["url"], keep, "the file", chat=chat_id)
            agreed = self.ask(conflict) and agreed
        if not agreed:
            self.plan.unwritten.add(chat_id)
            return
        if found is not None:
            self.plan.delete_files.append(found)
        self.plan.remove_entries += entry_ids
        self.line("chat removed", title)

    def how_to_add_again(self, chat_id: str, last: dict) -> str:
        """The command that brings a chat back: `add` takes its tags and fields from last-sync.json."""
        words = ["add", last["url"], last["title"]]
        words += ["--id", chat_id] if id_in_link(last["url"]) != chat_id else []
        words += ["--platform", last["platform"]] if last["platform"] not in (None, platform_of(last["url"])) else []
        return "run: " + " ".join(map(quote_word, words))

    def tag_added_there(self, number: int, last: dict) -> bool:
        known = self.by_id.get(number)
        return known is None or known.old_id not in last["tags"]

    # ---- the rest

    def note_leftovers(self) -> None:
        moving = {old for old, _new in self.plan.rename_files}
        strays = [f.path for key, f in self.actual.files.items() if is_direct(f.path) and key not in self.owners]
        strays = sorted(in_chats(p) for p in strays if p not in moving)
        if strays:
            shown = ", ".join(strays[:5]) + (", ..." if len(strays) > 5 else "")
            self.note(f"{len(strays)} .url file{'s' if len(strays) > 1 else ''} in {CHATS_DIR}/ in no chat of {CHATS_FILE}: {shown}")
        if self._own_things:
            self.note("tags and fields you added yourself in TagStudio stay as they are (chatlib doesn't manage them)")


def not_built_in(tag_id: int | None) -> int | None:
    """None for one of TagStudio's built-in tags."""
    return None if tag_id is None or tag_id < FIRST_FREE_TAG_ID else tag_id
