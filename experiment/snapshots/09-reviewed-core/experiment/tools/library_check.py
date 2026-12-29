"""Finish line A2: is everything in the stand-in library as chat.json and tags.json say?

    <venv python> experiment/tools/library_check.py

Reads TagStudio's database with plain SQL and the .url files directly (tests/helpers.py), not with
chatlib's own reading. Also looks at the library as TagStudio's own refresh sees it, on a copy.
"""

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]
sys.stdout.reconfigure(encoding="utf-8")

import chatlib  # noqa: E402
from helpers import RELEASE, SOURCE_ROOT, assert_in_step, tagstudio_refresh  # noqa: E402

LIBRARY = ROOT / "experiment" / "AI Chats"

actual = assert_in_step(LIBRARY)
catalog = chatlib.load_catalog(LIBRARY)
links = sum(len(c["tags"]) for c in catalog.chats)
fields = sum(len(c["fields"]) for c in catalog.chats)
print(f"{len(catalog.chats)} chats: each has exactly one .url file with its link and one entry with the right tags and fields")
print(f"{len(catalog.tags)} tags with the right names, parents, aliases; {links} tags on chats; {fields} fields")
with tempfile.TemporaryDirectory() as tmp:
    copy = Path(tmp) / "copy"
    shutil.copytree(LIBRARY, copy)
    chatlib.load_tagstudio(SOURCE_ROOT / RELEASE, "9.7.0rc1", 502)
    engine = tagstudio_refresh(copy)
    seen = (engine.new_file_count, engine.relinked_entries_count, engine.unlinked_entries_count)
    assert seen == (0, 0, 0), seen
print("TagStudio's own refresh (on a copy) finds no new, moved or missing files")
longest = max((len(str(LIBRARY / c["file"])) for c in catalog.chats))
print(f"longest path: {longest} characters (Windows' usual limit: 259)")
