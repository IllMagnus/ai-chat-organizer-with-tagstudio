@dataclass
class Synced:
    """What chatlib last wrote into TagStudio, with TagStudio's own tag numbers."""

    tags: dict[int, dict] = field(default_factory=dict)  # name, shorthand, aliases, parents, disambiguation, category
    chats: dict[str, dict] = field(default_factory=dict)  # platform, title, url, file, tags (numbers), fields

    def document(self) -> dict:
        return {
            "format": FORMAT,
            "tags": [{"id": tag_id, **tag} for tag_id, tag in self.tags.items()],
            "chats": [{"id": chat_id, **chat} for chat_id, chat in self.chats.items()],
        }

    @classmethod
    def from_document(cls, data: dict) -> Synced:
        def split(entries: list[dict]) -> dict:
            return {e["id"]: {k: v for k, v in e.items() if k != "id"} for e in entries}

        if data["format"] != FORMAT:
            raise ValueError(f"format {data['format']}")
        synced = cls(split(data["tags"]), split(data["chats"]))
        for tag in synced.tags.values():
            _ = tag["name"], tag["shorthand"], tag["aliases"], tag["parents"], tag["disambiguation"], tag["category"]
        for chat in synced.chats.values():
            _ = chat["title"], chat["url"], chat["file"], chat["tags"], chat["fields"]
            chat.setdefault("platform", None)
        return synced

    def shown(self, tag_id: int) -> str:
        """How TagStudio showed a tag at that time (F3)."""
        tag = self.tags[tag_id]
        parent = self.tags.get(tag["disambiguation"])
        return f"{tag['name']} ({parent['shorthand'] or parent['name']})" if parent else tag["name"]

    def catalog(self, tags: list[dict] | None = None) -> Catalog:
        """chat.json and tags.json as they were after that write. tags: the ones in tags.json now, if
        only chat.json is wanted; a chat's tag that isn't there any more is left out."""
        if tags is None:
            tags = [
                {
                    **tag,
                    "parents": [self.shown(p) for p in tag["parents"] if p in self.tags],
                    "disambiguation": self.shown(tag["disambiguation"]) if tag["disambiguation"] in self.tags else None,
                    "ts_id": number,
                }
                for number, tag in self.tags.items()
            ]
        forms = {tag["ts_id"]: form for form, tag in Catalog(tags=tags).tag_by_form.items()}
        chats = [
            {
                **chat,
                "id": chat_id,
                "platform": chat["platform"] or platform_of(chat["url"]) or "Other",
                "tags": [forms[n] for n in chat["tags"] if n in forms],
            }
            for chat_id, chat in self.chats.items()
        ]
        return Catalog(chats, tags)


def synced_tag(catalog: Catalog, tag: dict) -> dict:
    """An entry of tags.json in the terms of last-sync.json."""

    def number(form: str) -> int | None:
        return catalog.tag_by_form[form]["ts_id"]

    return {
        "name": tag["name"],
        "shorthand": tag["shorthand"],
        "aliases": list(tag["aliases"]),
        "parents": [number(p) for p in tag["parents"]],
        "disambiguation": None if tag["disambiguation"] is None else number(tag["disambiguation"]),
        "category": tag["category"],
    }


def synced_chat(catalog: Catalog, chat: dict) -> dict:
    """An entry of chat.json in the terms of last-sync.json."""
    return {
        "platform": chat["platform"],
        "title": chat["title"],
        "url": chat["url"],
        "file": chat["file"],
        "tags": [n for form in chat["tags"] if (n := catalog.tag_by_form[form]["ts_id"]) is not None],
        "fields": dict(chat["fields"]),
    }


def load_last_sync(library_dir: Path) -> tuple[Synced | None, str | None]:
    """last-sync.json; None if it's missing or can't be used, with a note about it in the second case."""
    path = library_dir / CHATLIB_DIR / LAST_SYNC_FILE
    if not path.exists():
        return None, None
    try:
        return Synced.from_document(read_json(path)), None
    except (CheckStop, KeyError, TypeError, ValueError, AttributeError) as e:
        return None, f"{CHATLIB_DIR}/{LAST_SYNC_FILE} can't be used ({e}): differences will be asked about"


def synced_from(catalog: Catalog) -> Synced:
    """What to go by without last-sync.json: a tag with a number and a chat with a file were written at
    some time, so chat.json and tags.json are taken at their word. A difference in TagStudio then
    counts as made there: chatlib asks more often, but never overwrites more."""
    tags = {t["ts_id"]: synced_tag(catalog, t) for t in catalog.tags if t["ts_id"] is not None}
    chats = {c["id"]: synced_chat(catalog, c) for c in catalog.chats if c["file"]}
    for chat_id, chat in chats.items():
        if not name_fits(file_name(chat["file"]), chat["title"], chat_id):  # who renamed it isn't known: ask
            chat["file"] = f"{CHATS_DIR}/{chat_file_name(chat['title'], chat_id)}"
    return Synced(tags, chats)


def follow_ids(last: Synced, target: Catalog, report: Report) -> Synced:
    """A chat whose `id` was corrected in chat.json is still the same chat, if it has the same link, or
    chatlib's own `file` and the same title: what chatlib knows about it follows to the new id."""
    old_by_url = {chat["url"]: chat_id for chat_id, chat in last.chats.items()}
    old_by_file = {file_key(chat["file"]): chat_id for chat_id, chat in last.chats.items() if chat["file"]}
    rest = [c for c in target.chats if c["id"] not in last.chats or last.chats[c["id"]]["url"] != c["url"]]
    free = last.chats.keys() - {c["id"] for c in target.chats} | {c["id"] for c in rest if c["id"] in last.chats}
    new_ids: dict[str, str] = {}  # old id -> new id

    def same(chat: dict, old: str | None) -> bool:
        if old not in free:
            return False
        free.discard(old)
        new_ids[old] = chat["id"]
        return True

    rest = [c for c in rest if not same(c, old_by_url.get(c["url"]))]
    rest = [c for c in rest if not same(c, c["id"])]  # the id stayed, and the link was changed
    for chat in rest:
        old = old_by_file.get(file_key(chat["file"])) if chat["file"] else None
        if old is not None and last.chats[old]["title"] == chat["title"]:
            same(chat, old)
    changed = {old: new for old, new in new_ids.items() if old != new}
    if not changed:
        return last
    for old, new in changed.items():
        report.add("NOTE", f"{last.chats[old]['title']}: its id was changed in {CHATS_FILE}, from {old} to {new}")
    chats = {}
    for chat_id, chat in last.chats.items():
        new_id = changed.get(chat_id, chat_id)
        if new_id == chat_id and chat_id in changed.values():
            new_id = f"{chat_id} (before)"  # another chat has this id now, and this one is gone from chat.json
        chats[new_id] = chat
    return Synced(last.tags, chats)


@dataclass
class Write:
    """One write, complete enough to run it again after a crash."""

    command: str
    last: Synced
    target: Catalog
    chats: list[str] | None = None  # the chats it's about; None: everything (`sync`)
    tags: list[str] = field(default_factory=list)  # tags whose own properties it sets (`newtag`)
    named: list[list[str]] = field(default_factory=list)  # what the user named: see Scope
    approved: set[str] = field(default_factory=set)  # differences the user agreed to overwrite
    started: str = ""
    request: str = ""  # the command line, to recognise the same command after a crash
    made: set[int] = field(default_factory=set)  # numbers of the tags it has made so far

    @property
    def everything(self) -> bool:
        return self.chats is None


@dataclass(frozen=True)
class Conflict:
    """Something changed in TagStudio, or to a file, that this write would overwrite (W1)."""

    what: str
    there: str  # as it is in TagStudio or on the disk
    here: str  # as chat.json or tags.json has it
    keep: str  # how to keep it as it is there
    side: str = "TagStudio"  # or "the file"
    chat: str = ""  # the chat's id
    whole: str = ""  # the whole texts, if `there` and `here` are shortened
    deletes_chat: bool = False  # overwriting would delete a chat's file and entry
    unsure: bool = False  # chatlib may have mixed something up: overwriting is never recommended

    @property
    def id(self) -> str:
        return "\n".join([self.what, self.there, self.here, self.chat, self.whole])


def conflict_code(conflicts: Iterable[Conflict], newest_backup: str = "") -> str:
    """A short code for exactly these differences: `--overwrite <code>` can't overwrite others. Every
    write makes a backup, and the newest one's name is part of the code: so it works only until the
    next write, and not again when the same difference comes back some day."""
    return hashlib.sha256("\n\n".join([newest_backup, *sorted(c.id for c in conflicts)]).encode()).hexdigest()[:4]


@dataclass(eq=False)
class KnownTag:
    """A tag chatlib knows, on all three sides."""

    form: str  # how it's shown (F3)
    target: dict | None  # its entry in tags.json; None: it was deleted there
    last: dict | None  # as chatlib last wrote it
    old_id: int | None  # its number in tags.json (ts_id)
    sure: bool = True  # False: tags.json has no number for it, and this one is from the last write
    id: int | None = None  # its number in TagStudio now; None: it isn't there
    state: str = "new"  # "found", "new" (never written yet), "gone" (deleted there), "unclear" (several fit)


@dataclass
class Plan:
    """What a write has to change, in the order it's done, and what must be asked first."""

    conflicts: dict[str, Conflict] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)  # chatlib can't solve these: nothing is written
    notes: list[str] = field(default_factory=list)
    lines: list[tuple[str, str]] = field(default_factory=list)  # (kind, text) for the report
    files: dict[str, str] = field(default_factory=dict)  # chat id -> `file` for chat.json
    tags_by_form: dict[str, KnownTag] = field(default_factory=dict)
    # What was left different on purpose. last-sync.json keeps the old state of it, so the next `sync` asks:
    unwritten: set[str] = field(default_factory=set)  # chats that were left alone altogether
    left: dict[str, dict] = field(default_factory=dict)  # chat id -> its old {"file": ...} and {"fields": {...}}

    # paths are relative to the library, like "chats/x.url"
    delete_files: list[str] = field(default_factory=list)
    rename_files: list[tuple[str, str]] = field(default_factory=list)
    write_files: list[tuple[str, str]] = field(default_factory=list)  # path, link
    new_tags: list[KnownTag] = field(default_factory=list)  # parents first
    change_tags: list[tuple[KnownTag, dict]] = field(default_factory=list)
    merges: list[tuple[int, int]] = field(default_factory=list)  # entry, into entry
    moves: list[tuple[int, str]] = field(default_factory=list)
    file_columns: list[tuple[int, str]] = field(default_factory=list)
    new_entries: list[tuple[str, list[KnownTag], dict]] = field(default_factory=list)
    remove_entries: list[int] = field(default_factory=list)
    tag_chats: dict[KnownTag, list[int]] = field(default_factory=dict)
    untag_chats: dict[KnownTag, list[int]] = field(default_factory=dict)
    change_fields: list[tuple[int, TsField, str]] = field(default_factory=list)
    add_fields: list[tuple[int, str, str]] = field(default_factory=list)
    remove_fields: list[tuple[int, TsField]] = field(default_factory=list)
    new_dates: list[tuple[int, str]] = field(default_factory=list)

    FILE_ACTIONS = ("delete_files", "rename_files", "write_files")
    ACTIONS = (
        *FILE_ACTIONS, "new_tags", "change_tags", "merges", "moves", "file_columns",
        "new_entries", "remove_entries", "tag_chats", "untag_chats", "change_fields", "add_fields", "remove_fields",
    )  # fmt: skip

    def changes_something(self) -> bool:
        return any(getattr(self, name) for name in self.ACTIONS)


def file_name(path: str) -> str:
    return path.rsplit("/", 1)[-1]


def is_direct(path: str) -> bool:
    """Whether a file is directly in chats/, where chatlib keeps its own."""
    return path.count("/") == 1 and file_key(path).startswith(CHATS_DIR + "/")


def in_chats(path: str) -> str:
    """A path for messages: as seen from chats/."""
    return path[len(CHATS_DIR) + 1 :] if file_key(path).startswith(CHATS_DIR + "/") else f"../{path}"


def short_ids_in(name: str) -> list[str]:
    """What could be a chat's short id in a file name: everything after each "__". There can be more
    than one: titles and ids may have underscores too ("What now?" gives What now___04444444.url)."""
    stem = file_key(name).removesuffix(".url")
    return [stem[n + 2 :] for n in range(len(stem) - 1) if stem.startswith("__", n)]


def title_in(name: str, chat_id: str) -> str:
    """The title part of a file name that someone else gave to a chat's file."""
    stem = re.sub(r"\.url$", "", name, flags=re.IGNORECASE)
    for short in reversed(id_prefixes(chat_id)):
        if file_key(stem).endswith(file_key(f"__{short}")):
            return stem[: -len(short) - 2]
    return stem


class Actual:
    """TagStudio's side and the files on disk; entries and links are read when they're needed."""

    def __init__(self, lib: OpenLibrary, read_all: bool) -> None:
        self.lib = lib
        self.files = list_chat_files(lib.library_dir)
        self.tags = lib.tags()
        self.paths = lib.entry_paths()
        self.ids_by_path: dict[str, list[int]] = {}
        for entry_id, path in sorted(self.paths.items()):
            self.ids_by_path.setdefault(file_key(path), []).append(entry_id)
        in_chats_dir = [i for path, ids in self.ids_by_path.items() if path.startswith(CHATS_DIR + "/") for i in ids]
        self._entries = lib.entries(in_chats_dir) if read_all else {}
        self._links: dict[str, str | None] = {}
        if read_all:
            # Windows: the virus scanner looks at every new file when it's first read, which takes
            # milliseconds each; several at once make a big import three times as fast (measured)
            paths = [f.path for f in self.files.values()]
            with ThreadPoolExecutor(16) as pool:
                self._links = dict(zip(paths, pool.map(self._read_link, paths)))
        self.lost: dict[str, list[str]] = {}  # short id -> paths of entries in chats/ whose file is gone
        for path in self.ids_by_path:
            if path.startswith(CHATS_DIR + "/") and path not in self.files:
                for short in short_ids_in(file_name(path)):
                    self.lost.setdefault(short, []).append(path)

    def entry(self, entry_id: int) -> TsEntry | None:
        if entry_id not in self._entries:
            self._entries.update(self.lib.entries([entry_id]))
        return self._entries.get(entry_id)

    def ids_at(self, path: str) -> list[int]:
        return self.ids_by_path.get(file_key(path), [])

    def url_files_elsewhere(self) -> list[str]:
        """.url files outside chats/, as far as TagStudio knows them."""
        paths = (p for p in self.paths.values() if p.lower().endswith(".url") and not file_key(p).startswith(CHATS_DIR + "/"))
        return [p for p in paths if (self.lib.library_dir / p).is_file()]

    def _read_link(self, path: str) -> str | None:
        return read_url_file(self.lib.library_dir / path)

    def link(self, path: str) -> str | None:
        """The link in a .url file, as read_url_file() gives it."""
        if path not in self._links:
            self._links[path] = self._read_link(path)
        return self._links[path]


def same_text(a: str, b: str) -> bool:
    """Whether two field texts are the same for a reader: TagStudio's window changes line ends and
    no-break spaces when it saves a text (tested), which is no edit."""

    def plain(text: str) -> str:
        return re.sub(r"\r\n?|\u2028|\u2029", "\n", text).replace("\u00a0", " ")

    return a == b or plain(a) == plain(b)


def shorten(text: str, limit: int = 100) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def side_by_side(a: str, b: str, limit: int = 100) -> tuple[str, str]:
    """Two texts for a question: line breaks can be seen, and long texts are shown where they differ."""
    start = 0
    if max(len(a), len(b)) > limit:
        same = next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        start = max(0, same - limit // 3)

    def part(text: str) -> str:
        return repr(("…" if start else "") + text[start : start + limit] + ("…" if start + limit < len(text) else ""))

    return part(a), part(b)
