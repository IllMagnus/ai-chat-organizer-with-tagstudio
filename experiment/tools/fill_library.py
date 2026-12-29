"""Fills the stand-in library experiment/AI Chats/ (finish line A2) with the made-up data, only through
chatlib's own commands, typed as a user would, and by editing chat.json and tags.json by hand.

    py -3.14 experiment/tools/fill_library.py

settings.json -> library_dir must point to experiment/AI Chats. Every command and its output goes into
experiment/library-log.md. Stops at the first command that doesn't do what it should.
"""

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "experiment" / "data"
LIBRARY = ROOT / "experiment" / "AI Chats"
LOG = ROOT / "experiment" / "library-log.md"
sys.stdout.reconfigure(encoding="utf-8")
steps = 0


def note(text: str) -> None:
    with LOG.open("a", encoding="utf-8", newline="\n") as f:
        f.write(text + "\n")


def chatlib(*words: str, expect: int = 0) -> str:
    """One command, exactly as typed (settings.json chooses the library)."""
    global steps
    steps += 1
    started = time.perf_counter()
    result = subprocess.run(["py", "-3.14", str(ROOT / "chatlib.py"), *words], capture_output=True, cwd=ROOT, check=False)
    seconds = time.perf_counter() - started
    out = (result.stdout + result.stderr).decode("utf-8").replace("\r\n", "\n").rstrip()
    shown = " ".join(f'"{w}"' if " " in w or not w else w for w in words)
    lines = out.split("\n")
    note(f"\n`chatlib.py {shown}`  ({seconds:.1f} s, exit {result.returncode})\n\n```text\n" + "\n".join(lines[:60]) + ("\n..." if len(lines) > 60 else "") + "\n```")
    print(f"{steps:3} {seconds:5.1f} s  exit {result.returncode}  {shown[:110]}")
    if result.returncode != expect:
        sys.exit(f"expected exit {expect}:\n{out}")
    return out


def edit(name: str, change) -> None:
    """Edit chat.json or tags.json by hand, as in an editor."""
    path = LIBRARY / name
    data = json.loads(path.read_text(encoding="utf-8"))
    change(data)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    settings = json.loads((ROOT / "settings.json").read_text(encoding="utf-8"))
    assert settings["library_dir"] == "experiment/AI Chats", "settings.json -> library_dir must be experiment/AI Chats"
    if (LIBRARY / "chat.json").exists():
        sys.exit(f"{LIBRARY} is filled already")
    LOG.write_text("# How the stand-in library was filled\n\nEvery command with its output, in order (finish line A2). All data is made up.\n", encoding="utf-8")
    plan = json.loads((DATA / "plan.json").read_text(encoding="utf-8"))
    chatlib("init")
    for t in plan["newtag"]:
        words = ["newtag", t["name"]]
        words += ["--shorthand", t["shorthand"]] if t["shorthand"] else []
        words += ["--alias", *t["aliases"]] if t["aliases"] else []
        words += ["--parent", *t["parents"]] if t["parents"] else []
        words += ["--category"] if t["category"] else []
        words += ["--disambiguation", t["disambiguation"]] if t["disambiguation"] else []
        chatlib(*words)
    note(f"\nEdited by hand: {len(json.loads((DATA / 'tags.json').read_text(encoding='utf-8')))} more tags written into tags.json.")
    edit("tags.json", lambda data: data["tags"].extend(json.loads((DATA / "tags.json").read_text(encoding="utf-8"))))
    chatlib("sync")
    chatlib("import", str(DATA / "chats.csv"), "--dry-run")
    chatlib("import", str(DATA / "chats.csv"))
    chatlib("import", str(DATA / "list.json"))
    chatlib("import", str(DATA / "list.json"))  # again: nothing may happen
    note("\nEdited by hand: 33 chats written into chat.json.")
    edit("chat.json", lambda data: data["chats"].extend(json.loads((DATA / "by-hand.json").read_text(encoding="utf-8"))))
    chatlib("sync")
    for chat_id, title, tags, fields in plan["add"]:
        chatlib("add", f"https://claude.ai/chat/{chat_id}", title, "--tag", *tags, *(["--field", *fields] if fields else []))
    # a user's changes afterwards
    chatlib("rename", "04444444", "[Vintage Story] KeyLock fork cleanup and speed")
    chatlib("rename", "00000003", "CON.sole: another title Windows wouldn't like?")
    chatlib("tag", "https://claude.ai/chat/14444444-4444-4444-4444-444444444444", "a, b; c", 'say "hi"', "MC")
    chatlib("untag", "00000001", *json.loads((LIBRARY / "chat.json").read_text(encoding="utf-8"))["chats"][0]["tags"][:1])
    chatlib("field", "24444444", "Rating=5 of 5", "--remove", "notes")
    chatlib("remove", "00000280")
    chatlib("tag", "44444444", "no such tag", expect=2)  # refused, nothing changes
    note("\nEdited by hand: the tag `Crossroads` renamed to `Meeting point`, in tags.json and in every chat; one alias added.")
    edit("tags.json", lambda data: [t.update(name="Meeting point", aliases=["Crossroads"]) for t in data["tags"] if t["name"] == "Crossroads"])
    edit("chat.json", lambda data: [c.update(tags=["Meeting point" if t == "Crossroads" else t for t in c["tags"]]) for c in data["chats"]])
    chatlib("sync")
    assert "nothing to do" in chatlib("sync")
    chatlib("check", "--offline")
    data = json.loads((LIBRARY / "chat.json").read_text(encoding="utf-8"))["chats"]
    print(f"done: {len(data)} chats, {len(json.loads((LIBRARY / 'tags.json').read_text(encoding='utf-8'))['tags'])} tags, {steps} commands")


main()
