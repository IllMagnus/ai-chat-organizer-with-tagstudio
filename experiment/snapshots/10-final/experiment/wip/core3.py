

# --------------------------------------------------------------------------- doing a write (M4)


def use_file(action: Callable[[], None], path: Path) -> None:
    """Change a file; again for a few seconds while another program holds it."""
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        try:
            return action()
        except PermissionError as e:
            if time.monotonic() >= deadline:
                raise LockedError(f"{path} is in use by another program, or write-protected ({e.strerror})") from None
            time.sleep(WAIT_PAUSE)


def apply_plan(plan: Plan, lib: OpenLibrary, actual: Actual, tags_made: Callable[[], None], *, careful: bool = True) -> bool:
    """Do everything in a plan: files first, then TagStudio (S4).

    tags_made: called right after the new tags are made. careful: stop before TagStudio's part if
    something was saved there since chatlib looked; the answer is then False, and it has to look again.
    """
    folder = lib.library_dir
    times = FileTimes(f.modified_ns for f in actual.files.values())

    def step(text: str, action: Callable[..., object], *args: object) -> None:
        checkpoint(text)
        action(*args)

    if plan.rename_files or plan.write_files:
        (folder / CHATS_DIR).mkdir(exist_ok=True)
    for path in plan.delete_files:
        step("delete a file", use_file, lambda path=path: (folder / path).unlink(missing_ok=True), folder / path)
    for old, new in plan.rename_files:
        # Windows: os.rename refuses to replace another file
        step("rename a file", use_file, lambda old=old, new=new: os.rename(folder / old, folder / new), folder / old)
    for path, link in plan.write_files:
        write = lambda path=path, link=link: write_url_file(folder, file_name(path), link, times)  # noqa: E731
        step("write a file", use_file, write, folder / path)
    if careful and any(getattr(plan, name) for name in Plan.FILE_ACTIONS) and lib.changed_outside():
        return False

    def number(tag: KnownTag | int | None) -> int | None:
        return tag.id if isinstance(tag, KnownTag) else tag

    def make_tag(tag: KnownTag) -> None:
        t, by_form = tag.target, plan.tags_by_form
        tag.id = lib.add_tag(
            t["name"],
            shorthand=t["shorthand"],
            aliases=t["aliases"],
            parents=[number(by_form[p]) for p in t["parents"]],
            disambiguation=number(by_form[t["disambiguation"]]) if t["disambiguation"] else None,
            category=t["category"],
        )

    for tag in plan.new_tags:
        step("make a tag", make_tag, tag)
    if plan.new_tags:
        tags_made()
    for tag, changes in plan.change_tags:
        changes = dict(changes)
        if "parents" in changes:
            changes["parents"] = {number(p) for p in changes["parents"]}
        if "disambiguation" in changes:
            changes["disambiguation"] = number(changes["disambiguation"])
        if "aliases" in changes:
            changes["aliases"] = sorted(changes["aliases"])
        step("change a tag", lib.change_tag, tag.id, changes)
    for double, main in plan.merges:
        step("merge entries", lib.merge_entries, double, main)
    for entry_id, path in plan.moves:
        step("move an entry", lib.move_entry, entry_id, path)
    for entry_id, path in plan.file_columns:
        step("set a file name", lib.fix_filename, entry_id, path)
    new = [NewEntry(path, frozenset(number(t) for t in tags), fields) for path, tags, fields in plan.new_entries]
    for start in range(0, len(new), ENTRY_BATCH):
        step("add entries", lib.add_entries, new[start : start + ENTRY_BATCH])
    if plan.remove_entries:
        step("remove entries", lib.remove_entries, plan.remove_entries)
    for tag, entry_ids in plan.tag_chats.items():
        step("tag chats", lib.tag_entries, tag.id, entry_ids)
    for tag, entry_ids in plan.untag_chats.items():
        step("untag chats", lib.untag_entries, tag.id, entry_ids)
    for entry_id, old, value in plan.change_fields:
        step("change a field", lib.change_field, entry_id, old, value)
    for entry_id, name, value in plan.add_fields:
        step("add a field", lib.add_field, entry_id, name, value)
    for entry_id, old in plan.remove_fields:
        step("remove a field", lib.remove_field, entry_id, old)
    if plan.new_dates:
        step("read file dates", lib.refresh_file_dates, plan.new_dates)
    return True


def file_hash(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None


class Unfinished:
    """.chatlib/unfinished.json: the write that is being done, so a cut-off one can be finished."""

    def __init__(self, library_dir: Path) -> None:
        self.library_dir = library_dir
        self.path = library_dir / CHATLIB_DIR / UNFINISHED_FILE
        self.before: dict[str, str | None] = {}  # chat.json and tags.json as they were when chatlib read them
        self.backup = ""

    def look_at_files(self) -> None:
        """Remember chat.json and tags.json as they are now, just before they're read."""
        self.before = {name: file_hash(self.library_dir / name) for name in (CHATS_FILE, TAGS_FILE)}

    def save(self, write: Write) -> None:
        data = {
            "format": FORMAT,
            "command": write.command,
            "request": write.request,
            "started": write.started,
            "backup": self.backup,
            "before": self.before,
            "chats": write.chats,
            "tags": write.tags,
            "named": write.named,
            "approved": sorted(write.approved),
            "made": sorted(write.made),
            "last": write.last.document(),
            "target": {"tags": write.target.tags, "chats": write.target.chats},
        }
        checkpoint("save unfinished.json")
        content = json.dumps(data, ensure_ascii=False).encode("utf-8")
        use_file(lambda: write_file(self.path, content, work_dir(self.library_dir)), self.path)

    def load(self) -> Write | None:
        """The cut-off write; None if the last write was finished."""
        if not self.path.exists():
            return None
        try:
            data = read_json(self.path)
            target = Catalog(data["target"]["chats"], data["target"]["tags"])
            if data["format"] != FORMAT or target.problems():
                raise ValueError("unexpected content")
            last = Synced.from_document(data["last"])
            write = Write(
                data["command"], last, target, data["chats"], data["tags"], data["named"], set(data["approved"]),
                data["started"], data["request"], set(data["made"]),
            )  # fmt: skip
            self.before = {name: data["before"][name] for name in (CHATS_FILE, TAGS_FILE)}
            self.backup = data["backup"]
        except (CheckStop, KeyError, TypeError, ValueError, AttributeError) as e:
            raise CheckStop(f"The record of a write that was cut off can't be read: {e}.\n{self.way_out()}") from None
        return write

    def way_out(self) -> str:
        return (
            f"To go on without finishing that write, delete this file and nothing else: {self.path}\n"
            f"Then run `sync`: it compares {CHATS_FILE} and {TAGS_FILE} with TagStudio and asks about every difference."
            " Or go back to how it was before that write: `restore` lists the backups."
        )

    def was_edited(self, name: str, document: dict) -> bool:
        """Whether someone else changed chat.json or tags.json since chatlib read it for this write.
        `document`: what chatlib is going to write; its own keys don't count."""

        def without_own_keys(data: object) -> object:
            if not isinstance(data, dict):
                return data
            return {
                key: [{k: v for k, v in e.items() if k not in ("ts_id", "file")} if isinstance(e, dict) else e for e in value]
                if isinstance(value, list)
                else value
                for key, value in data.items()
            }

        path = self.library_dir / name
        if not path.exists() or file_hash(path) == self.before.get(name):
            return False
        try:
            there = read_json(path)
        except CheckStop:
            return True
        return without_own_keys(there) != without_own_keys(document)

    def remove(self) -> None:
        checkpoint("remove unfinished.json")
        use_file(lambda: self.path.unlink(missing_ok=True), self.path)


MAX_ROUNDS = 4  # looks at the library for one write: normally two, one to plan and one to make sure
MAX_DISTURBED = 5  # how often to look again because something was saved in TagStudio at that moment


def execute(
    code: TagStudioCode,
    library_dir: Path,
    write: Write,
    report: Report,
    unfinished: Unfinished,
    *,
    overwrite: str | None = None,
    dry_run: bool = False,
    resumed: bool = False,
) -> bool:
    """Do one write: compare, ask if needed, back up, change, look again until nothing is left to do.

    Looking again with a freshly opened library is also the proof that the write worked: several of
    TagStudio's functions don't say when they fail. False: something has to be asked or solved first,
    and nothing was changed; the report says what. resumed: a write that was cut off and is finished
    now; like any write that has started, it asks nothing any more (see Planner).
    """
    write.started = write.started or f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}"
    newest = newest_backup(library_dir)
    secured = False
    rounds = disturbed = 0

    def secure(lib: OpenLibrary, new_files: int = 0) -> bool:
        """Before the first change: disk space, a backup, and the record of this write. False: something
        was saved in TagStudio since chatlib looked, so nothing was done yet: look again."""
        nonlocal secured
        if secured:
            return True
        check_disk_space(library_dir, new_files)
        checkpoint("make a backup")
        backup = make_backup(library_dir, "finish" if resumed else write.command)
        if lib.changed_outside() and disturbed < MAX_DISTURBED:
            backup.unlink()
            return False
        if not resumed:
            unfinished.backup = backup.name
            unfinished.save(write)
        secured = True
        return True

    def tags_made() -> None:
        """TagStudio's numbers of new tags belong in the record: later their names may have changed."""
        for tag in plan.new_tags:
            tag.target["ts_id"] = tag.id
            write.made.add(tag.id)
        unfinished.save(write)

    while rounds < MAX_ROUNDS:
        with OpenLibrary(code, library_dir) as lib:
            actual = Actual(lib, read_all=write.everything or len(write.chats) > 20)
            planner = Planner(write, actual, started=resumed or secured)
            plan = planner.run()
            if plan.problems or plan.conflicts:
                right_code = conflict_code(plan.conflicts.values(), newest)
                if plan.problems or overwrite != right_code:
                    report_plan(report, plan, None)
                    if plan.problems:
                        report.stop(problem_list("chatlib can't solve this by itself", plan.problems))
                        report.result = f"{CheckReport.verdict(report)}. Nothing was changed."
                    else:
                        report_conflicts(report, plan, write, overwrite, right_code, library_dir)
                    return False
                write.approved = set(plan.conflicts)
            for chat in write.target.chats:
                chat["file"] = plan.files.get(chat["id"], chat["file"])
            if dry_run:
                report_plan(report, plan, "WOULD")
                report.changed = plan.changes_something()
                return True
            if plan.changes_something():
                if not secure(lib, len(plan.write_files)):
                    disturbed += 1
                    continue
                if rounds == disturbed == 0 and plan.conflicts:
                    differences = count(len(plan.conflicts), "difference")
                    report.add("NOTE", f"overwriting {differences} made outside chatlib, as confirmed with the code {overwrite}")
                report_plan(report, plan, "DONE")
                report.changed = True
                if apply_plan(plan, lib, actual, tags_made, careful=disturbed < MAX_DISTURBED):
                    rounds += 1
                else:
                    disturbed += 1
            elif finish_files(library_dir, write, planner, unfinished, report, lambda: secure(lib)):
                report_plan(report, plan, "DONE")
                return True
            else:
                disturbed += 1
    raise TagStudioError(
        "TagStudio still doesn't show everything chatlib wrote"
        + (f" (its last message: {TAGSTUDIO_LOG[-1][:200]})" if TAGSTUDIO_LOG else "")
    )


def finish_files(
    library_dir: Path,
    write: Write,
    planner: Planner,
    unfinished: Unfinished,
    report: Report,
    secure: Callable[[], bool],
) -> bool:
    """TagStudio shows what it should: now write tags.json, chat.json and last-sync.json, each only
    if it changes, and forget unfinished.json. A file that was edited meanwhile stays as it was
    edited. False: look at the library again first (see execute)."""
    numbers = {tag.id for tag in planner.known if tag.id is not None}
    for tag in planner.known:
        if tag.target is not None and tag.id is not None:
            tag.target["ts_id"] = tag.id
        elif tag.target is not None and tag.target["ts_id"] in numbers:
            tag.target["ts_id"] = None  # in a rebuilt library, another tag has this number now
    last = next_last_sync(write, planner)
    documents = write.target.documents()
    contents = {name: catalog_text(document).encode("utf-8") for name, document in documents.items()}
    contents[f"{CHATLIB_DIR}/{LAST_SYNC_FILE}"] = (json.dumps(last.document(), ensure_ascii=False) + "\n").encode("utf-8")

    def differs(name: str) -> bool:
        path = library_dir / name
        return not path.exists() or path.read_bytes() != contents[name]

    def replace(name: str) -> None:
        # Asked again at every try: an editor may hold the file because it's saving a new version
        if name in documents and unfinished.was_edited(name, documents[name]):
            report.kept.append(name)
        else:
            write_file(library_dir / name, contents[name], work_dir(library_dir))
            report.changed = report.changed or name in documents

    to_write = [name for name in contents if differs(name)]
    if any(name not in documents or not unfinished.was_edited(name, documents[name]) for name in to_write):
        if not secure():
            return False
        # From here on TagStudio's part is done: if this is cut off, later edits there are yours, not half a write
        write.last = last
        unfinished.save(write)
    for name in to_write:
        checkpoint(f"write {name}")
        use_file(lambda name=name: replace(name), library_dir / name)
    if unfinished.path.exists():
        unfinished.remove()
    for name in report.kept:
        text = f"{name} was edited while chatlib was working, or after the write was cut off, so it stays as you saved it."
        if write.command == "sync":
            text += " Run `sync` (again) to bring your edit into TagStudio"
        else:
            text += f" What `{write.request or write.command}` changed isn't in it: if you still want that, run it again"
        report.add("NOTE", text)
    return True


def next_last_sync(write: Write, planner: Planner) -> Synced:
    """What chatlib has now written into TagStudio. What was left different keeps its old record: edits
    that are still waiting for a `sync` stay different, and `sync` goes on asking about the others."""
    plan, everything = planner.plan, write.everything
    numbers = {k.old_id: k.id for k in planner.known if k.old_id is not None and k.id is not None}
    in_use = {k.id for k in planner.known if k.id is not None}

    def now(number: int | None) -> int | None:
        """A tag's number may be another one than at the last write; None if it's another tag's now."""
        return numbers.get(number, None if number in in_use else number)

    def known_numbers(old: Iterable[int]) -> list[int]:
        return [n for n in map(now, old) if n is not None]

    tags: dict[int, dict] = {}
    for tag in planner.known:
        if planner.is_written(tag) or tag.target is not None and tag.last is None and tag.old_id in write.made:
            tags[tag.id or tag.old_id] = synced_tag(write.target, tag.target)
        elif tag.last is not None and not (everything and tag.target is None) and now(tag.old_id) is not None:
            parents, told_apart = known_numbers(tag.last["parents"]), now(tag.last["disambiguation"])
            tags[now(tag.old_id)] = {**tag.last, "parents": parents, "disambiguation": told_apart}

    def old_record(chat_id: str) -> dict:
        chat = write.last.chats[chat_id]
        return {**chat, "tags": known_numbers(chat["tags"])}

    chats: dict[str, dict] = {}
    if not everything:
        chats = {chat_id: old_record(chat_id) for chat_id in write.last.chats if chat_id not in write.chats}
    for chat_id in [*(write.target.chat_by_id if everything else write.chats), *plan.unwritten]:
        if chat_id in plan.unwritten:
            if chat_id in write.last.chats:
                chats[chat_id] = old_record(chat_id)
        elif chat_id in write.target.chat_by_id:
            chat, left = synced_chat(write.target, write.target.chat_by_id[chat_id]), plan.left.get(chat_id, {})
            chats[chat_id] = {**chat, "file": left.get("file", chat["file"]), "fields": {**chat["fields"], **left.get("fields", {})}}
    return Synced(tags, chats)


# --------------------------------------------------------------------------- what the user sees of a write (M4)


def count(n: int, thing: str) -> str:
    return f"{n} {thing}" if n == 1 else f"{n} {thing}s"


LINES_SHOWN = 30


def report_plan(report: Report, plan: Plan, status: str | None) -> None:
    """The notes, and what was (or would be) done: line by line, or as numbers when it's a lot. Called
    after every look at the library, so only what's new is added. status None: only the notes."""

    def add(status: str, text: str) -> None:
        if (status, text) not in report.lines:
            report.add(status, text)

    for note in plan.notes[:LINES_SHOWN]:
        add("NOTE", note)
    if len(plan.notes) > LINES_SHOWN:
        add("NOTE", f"... and {len(plan.notes) - LINES_SHOWN} more notes")
    if status is None:
        return
    kinds: dict[str, list[str]] = {}
    for kind, text in plan.lines:
        kinds.setdefault(kind, []).append(text)
    for kind, texts in kinds.items():
        if len(plan.lines) <= LINES_SHOWN or len(texts) <= 3:
            for text in texts:
                add(status, f"{kind}: {text}")
        else:
            add(status, f"{kind}: {len(texts)}, e.g. {texts[0]}")


DIFFERENCES_FILE = "differences.txt"


def report_conflicts(
    report: Report, plan: Plan, write: Write, overwrite: str | None, right_code: str, library_dir: Path
) -> None:
    """W1: show both sides of every difference, how to keep TagStudio's, and how to overwrite it."""
    conflicts = sorted(plan.conflicts.values(), key=lambda c: not c.deletes_chat)  # what would be deleted comes first
    if overwrite is not None:
        text = f"--overwrite {overwrite} was for other differences than there are now, so nothing was overwritten"
        report.add("NOTE", f"{text} (a code counts only for what was shown with it, and only until the next write)")
    texts = []
    for c in conflicts:
        width = max(len(c.side), len("chatlib")) + 1
        there, here = f"{c.side}:".ljust(width), "chatlib:".ljust(width)
        keep = report.tool(c.keep.removeprefix("run: ")) if c.keep.startswith("run: ") else c.keep
        texts.append(f"{c.what}\n{there} {c.there}\n{here} {c.here}\nto keep the first: {keep}")
    for text in texts[:LINES_SHOWN]:
        report.add("ASK", text)
    if len(texts) > LINES_SHOWN:
        # nobody should agree to something that wasn't shown
        path = library_dir / CHATLIB_DIR / DIFFERENCES_FILE
        write_file(path, ("\n\n".join(texts) + "\n").encode("utf-8"))
        report.add("ASK", f"... and {len(texts) - LINES_SHOWN} more. All {len(texts)} are in {path}")
    deleted = sum(c.deletes_chat for c in conflicts)
    advice = " (recommended if you don't know them)"
    if deleted:
        advice = f". THIS DELETES {count(deleted, 'chat').upper()} FROM TAGSTUDIO AND {CHATS_DIR}/"
    elif any(c.unsure for c in conflicts):
        advice = ""
    lost = (
        f"\n  If {CHATS_FILE} was emptied or damaged by mistake: rename it, then run {report.tool('init')}\n"
        "  That makes it again as it was after the last write"
        if deleted > 1
        else ""
    )
    report.exit_code = EXIT_CONFLICT
    report.result = (
        f"STOPPED (exit {EXIT_CONFLICT}): `{write.command}` would overwrite {count(len(conflicts), 'change')} made outside"
        f" chatlib, so {'nothing else' if report.changed else 'nothing'} was changed.\n"
        "  A. keep them: do what the ASK lines say, then run the command again\n"
        f"  B. overwrite them with {TAGS_FILE} and {CHATS_FILE}{advice}:\n"
        f"     {report.again(f'--overwrite {right_code}')}\n"
        f"  C. leave everything as it is: do nothing{lost}"
    )


REOPEN = (
    "TagStudio seems to have this library open: reopen it there (File > Open Recent) to see the changes. A sync"
    " (Ctrl+R) isn't enough, and a tag window that is open there now should be closed without saving"
)


# --------------------------------------------------------------------------- running a command that writes (M4)


@dataclass
class Scope:
    """What a command is about."""

    chats: list[str] | None = field(default_factory=list)  # ids; None: everything
    tags: list[str] = field(default_factory=list)  # tags whose own properties it sets
    # What the user named: ["tag", chat, tag], ["field", chat, field] or ["title", chat]
    named: list[list[str]] = field(default_factory=list)


Edit = Callable[[Catalog, Report], Scope]


def run_write(
    command: str,
    edit: Edit,
    base_dir: Path = SCRIPT_DIR,
    *,
    dev: bool = False,
    library: str | os.PathLike | None = None,
    overwrite: str | None = None,
    dry_run: bool = False,
    again: Callable[[str], str] | None = None,
    request: str = "",
) -> Report:
    """The frame of every command that writes (S4).

    `edit` gets a copy of the library's files and changes it as the command wants; it returns what
    the command is about. `again` gives the command to print for a re-run with one more option;
    `request` is the command line itself.
    """
    report = Report(again=again or (lambda option: f"{command} {option}"))
    files = load_files(base_dir)
    library_dir = resolve_library(files, dev=dev, library=library, for_write=True)
    report.tool = lambda words: files.command(words + rerun_flags(dev, library_dir, library is not None))
    if not check_first(report, base_dir, dev=dev, library=library, leave_out=("catalog",)):
        return report
    active = find_release(files.compat, files.settings["active"])
    refuse_files_as_folders(library_dir)

    def tagstudio() -> TagStudioCode:
        code = load_tagstudio(source_dir_of(files, active), active["app_version"], active["db_version"])
        if code.qt != "real" and ("NOTE", STAND_IN) not in report.lines:
            report.add("NOTE", STAND_IN)
        return code

    unfinished = Unfinished(library_dir)
    with library_lock(library_dir, command):
        window_open = tagstudio_seems_open(library_dir)
        try:
            cut_off = unfinished.load()
            if cut_off is not None:
                what = f"The last write (`{cut_off.command}`, {cut_off.started}) was cut off"
                if dry_run:
                    report.add("NOTE", f"{what}. The next command that writes finishes it first; --dry-run doesn't")
                    report.result = "nothing was changed (--dry-run)"
                    return report
                report.add("NOTE", f"{what}: finishing it first")
                execute(tagstudio(), library_dir, cut_off, report, unfinished, resumed=True)
                if request and request == cut_off.request and not report.kept:
                    report.result = "done: this command was cut off before, and is finished now"
                    if window_open:
                        report.add("NOTE", REOPEN)
                    return report
            unfinished.look_at_files()
            disk = load_catalog(library_dir)
            last, note = load_last_sync(library_dir)
            if note:
                report.add("NOTE", note)
            if last is None:
                last = synced_from(disk)
            target = disk.copy()
            target.forgotten = {i: c for i, c in last.catalog(target.tags).chat_by_id.items() if i not in target.chat_by_id}
            scope = edit(target, report)
            target.reindex()
            problems = target.problems()
            if problems:
                raise UsageError(problem_list("That isn't possible, so nothing was changed", problems))
            write = Write(command, follow_ids(last, target, report), target, scope.chats, scope.tags, scope.named, request=request)
            done = execute(tagstudio(), library_dir, write, report, unfinished, overwrite=overwrite, dry_run=dry_run)
        except (ChatlibError, OSError) as e:
            if unfinished.path.exists() and not isinstance(e, CheckStop):
                hint = "\nThis write isn't finished: the next command that writes finishes it first."
                if isinstance(e, TagStudioError):
                    hint += f" If that fails again and again: {unfinished.way_out()}"
                if isinstance(e, ChatlibError):
                    e.args = (f"{e}{hint}",)
                    raise
                raise ChatlibError(f"A file or folder can't be used: {e}{hint}") from e
            raise
    if done and dry_run:
        report.result = "nothing was changed (--dry-run)" if report.changed else "nothing to do"
    elif done:
        report.result = "done" if report.changed else "nothing to do"
        if report.changed and window_open:
            report.add("NOTE", REOPEN)
    return report


STAND_IN = "Qt can't be loaded here, so chatlib uses its small stand-in for it (tested, no difference for your library)"


def refuse_files_as_folders(library_dir: Path) -> None:
    for name in (CHATS_DIR, CHATLIB_DIR):
        if (library_dir / name).is_file():
            raise CheckStop(f"{library_dir / name} is a file, not a folder: move or rename it. Nothing was changed.")


def run_sync(base_dir: Path = SCRIPT_DIR, **options: object) -> Report:
    """`chatlib.py sync`: make TagStudio and the .url files match chat.json and tags.json."""
    report = run_write("sync", lambda catalog, report: Scope(chats=None), base_dir, **options)
    if report.result == "nothing to do":
        report.result = f"nothing to do: TagStudio and {CHATS_DIR}/ match {CHATS_FILE} and {TAGS_FILE}"
    return report


