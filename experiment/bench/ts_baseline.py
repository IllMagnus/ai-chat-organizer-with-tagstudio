"""Times TagStudio's own calls on a throwaway library of N made-up chats (basis for A8).

It measures only TagStudio and the disk, not chatlib, which doesn't exist beyond `check` yet.
Builds experiment/bench/lib-<N>/ and deletes only that folder, only if it carries the marker file.
Run:  .venvs\\v9.7.0-pr1\\Scripts\\python experiment\\bench\\ts_baseline.py [N] [single-chat samples]
"""

import json
import logging
import shutil
import statistics
import sys
import time
from datetime import datetime as dt
from pathlib import Path

T0 = time.perf_counter()
import PySide6.QtGui  # noqa: E402, F401
import PySide6.QtWidgets  # noqa: E402, F401
import structlog  # noqa: E402

structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.ERROR))
from tagstudio.core.library.alchemy.library import Library  # noqa: E402, I001
from tagstudio.core.library.alchemy.fields import TextField  # noqa: E402
from tagstudio.core.library.alchemy.models import Entry, Tag  # noqa: E402
from tagstudio.core.utils.stat import get_date_created, get_date_modified, get_file_size  # noqa: E402

IMPORT = time.perf_counter() - T0
N = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
SAMPLES = int(sys.argv[2]) if len(sys.argv) > 2 else 200
TAGS, TAGS_PER_CHAT, FIELDS_PER_CHAT = 120, 4, 2
LIB = Path(__file__).resolve().parent / f"lib-{N}"
MARKER = "BENCH_LIBRARY.txt"
out: dict[str, float] = {"import TagStudio + Qt": IMPORT}


class timed:
    def __init__(self, name): self.name = name
    def __enter__(self): self.t = time.perf_counter()
    def __exit__(self, *exc): out[self.name] = time.perf_counter() - self.t


if LIB.exists():
    if not (LIB / MARKER).exists():
        sys.exit(f"Refusing to delete {LIB}: no {MARKER}")
    shutil.rmtree(LIB)
(LIB / "chats").mkdir(parents=True)
(LIB / MARKER).write_text("Made by ts_baseline.py. Safe to delete.\n")


def chat_file(i: int) -> Path:
    cid = f"{i:08d}-4444-4444-4444-444444444444"
    rel = Path("chats") / f"[Topic {i % 40}] made-up chat number {i}__{cid[:8]}.url"
    (LIB / rel).write_bytes(f"[InternetShortcut]\r\nURL=https://claude.ai/chat/{cid}\r\n".encode())
    return rel


def entry(rel: Path) -> Entry:
    st = (LIB / rel).stat()
    return Entry(path=rel, fields=[], date_created=get_date_created(st), date_modified=get_date_modified(st),
                 file_size=get_file_size(st), date_added=dt.now())


with timed(f"write {N} .url files"):
    rels = [chat_file(i) for i in range(N)]
lib = Library()
with timed("create library"):
    assert lib.open_library(LIB).success
with timed(f"add {TAGS} tags"):
    tags = []
    for i in range(TAGS):
        parents = {tags[i // 3]} if i > 5 else None
        tags.append(lib.add_tag(Tag(name=f"Tag {i}"), parent_ids=parents).id)
with timed(f"add {N} entries, one call"):
    ids = lib.add_entries([entry(r) for r in rels])
assert len(ids) == N
wanted = {e: [tags[(k * 7 + j * 13) % TAGS] for j in range(TAGS_PER_CHAT)] for k, e in enumerate(ids)}

s = ids[:SAMPLES]
with timed("tag, one call per chat (sample)"):
    for e in s:
        lib.add_tags_to_entries(e, wanted[e])
with timed("fields, one call per field (sample)"):
    for e in s:
        for f in range(FIELDS_PER_CHAT):
            assert lib.add_field_to_entries(e, TextField(name=f"Field {f}", value=f"value {e}"))
with timed("tag the rest, one call per tag"):
    by_tag: dict[int, list[int]] = {}
    for e in ids[SAMPLES:]:
        for t in wanted[e]:
            by_tag.setdefault(t, []).append(e)
    for t, es in by_tag.items():
        lib.add_tags_to_entries(es, t)
with timed("read every entry with tags and fields"):
    full = {e.id: {t.id for t in e.tags} for e in lib.get_entries_full(ids)}
assert all(full[e] == set(wanted[e]) for e in ids), "tags read back differ"
lib.close()

lib = Library()
with timed("reopen library"):
    assert lib.open_library(LIB).success
with timed("backup database"):
    Library.save_library_backup_to_disk(LIB)
one = []
for e in ids[-20:]:
    t = time.perf_counter()
    lib.add_tags_to_entries(e, tags[0])
    one.append(time.perf_counter() - t)
out["tag one chat (median of 20)"] = statistics.median(one)
lib.close()

chats = [{"id": str(i), "title": r.name, "file": r.as_posix(), "tags": ["Tag 1"] * 4, "fields": {}} for i, r in enumerate(rels)]
with timed("write + read chat.json"):
    p = LIB / "chat.json"
    p.write_text(json.dumps({"format": 1, "chats": chats}, indent=2), encoding="utf-8")
    json.loads(p.read_text(encoding="utf-8"))

tag1 = out["tag, one call per chat (sample)"] / SAMPLES
field1 = out["fields, one call per field (sample)"] / (SAMPLES * FIELDS_PER_CHAT)
out[f"=> projected: tag {N} chats one by one"] = tag1 * N
out[f"=> projected: {N * FIELDS_PER_CHAT} fields one by one"] = field1 * N * FIELDS_PER_CHAT
for k, v in out.items():
    print(f"{v:9.3f} s  {k}")
