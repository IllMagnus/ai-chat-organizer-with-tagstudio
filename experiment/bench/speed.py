"""Speed tests for finish line A8: whole commands, from start to exit, with 4,000 chats.

    .venvs/v9.7.0-pr1/Scripts/python experiment/bench/speed.py [number of chats]

Works only in experiment/bench/lib-speed/ (marker-file rule) on made-up chats: 4 tags and 2 fields
each, 120 tags. Every measurement: one uncounted warm-up, then 3 runs; the median counts (A8f). Before
each one it waits up to 5 minutes for the computer to calm down, and if the 3 runs differ by more
than 30% it measures again, at most twice (A8g). Every result is kept in speed-results.txt, also the
bad ones. Exit code 1 if a limit is broken.
"""

import datetime as dt
import json
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

import psutil

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FOLDER = HERE / "lib-speed"
MARKER = "BENCH_LIBRARY.txt"
RESULTS = HERE / "speed-results.txt"
LIMITS = {"import": 90.0, "sync": 15.0, "add": 5.0, "tag": 5.0, "rename": 5.0}  # seconds, set by the user (A8a-A8c)
CALM_CPU, CALM_DISK, FREE_MEMORY = 25.0, 20e6, 1.5e9  # percent, bytes per second, bytes


def say(text: str) -> None:
    print(text, flush=True)
    with RESULTS.open("a", encoding="utf-8") as f:
        f.write(text + "\n")


def load() -> tuple[float, float, float]:
    """Processor use, disk traffic per second, free memory; over one second."""
    before = psutil.disk_io_counters()
    cpu = psutil.cpu_percent(interval=1.0)
    after = psutil.disk_io_counters()
    disk = after.read_bytes + after.write_bytes - before.read_bytes - before.write_bytes
    return cpu, disk, psutil.virtual_memory().available


def wait_for_calm(limit: float = 300.0) -> None:
    started, calm = time.monotonic(), 0
    while calm < 3:
        cpu, disk, memory = load()
        calm = calm + 1 if cpu < CALM_CPU and disk < CALM_DISK and memory > FREE_MEMORY else 0
        if time.monotonic() - started > limit:
            say(f"  (still busy after {limit:.0f} s: processor {cpu:.0f}%, disk {disk / 1e6:.0f} MB/s, {memory / 1e9:.1f} GB free; measuring anyway)")
            return


def chatlib(library: Path, *words: str) -> float:
    """One whole command as you type it; returns the seconds from start to exit."""
    command = ["py", "-3.14", str(ROOT / "chatlib.py"), *words, "--library", str(library)]
    started = time.perf_counter()
    result = subprocess.run(command, capture_output=True, check=False)
    seconds = time.perf_counter() - started
    if result.returncode != 0:
        sys.exit(f"{' '.join(words[:3])} failed:\n{result.stdout.decode()}{result.stderr.decode()}")
    return seconds


def made_up(count: int) -> tuple[list[dict], list[dict]]:
    tags = [
        {"name": f"Tag {n}", "aliases": [f"t{n}"], "parents": [f"Tag {n // 3}"] if n > 5 else [], "category": n < 3}
        for n in range(120)
    ]
    chats = [
        {
            "id": f"{n:08d}-4444-4444-4444-444444444444",
            "url": f"https://claude.ai/chat/{n:08d}-4444-4444-4444-444444444444",
            "title": f"[Topic {n % 40}] made-up chat number {n}, with a title of normal length",
            "tags": [f"Tag {(n * 7 + j * 13) % 120}" for j in range(4)],
            "fields": {"Language": f"Language {n % 9}", "Date": f"2026-{n % 12 + 1:02}-{n % 28 + 1:02}"},
        }
        for n in range(count)
    ]
    return tags, chats


def measure(name: str, run) -> bool:
    """Median of 3 runs against the limit; `run(n)` prepares and does run n and returns its seconds."""
    for attempt in range(3):
        wait_for_calm()
        run(0)  # warm-up, not counted
        seconds = [run(n) for n in range(1, 4)]
        middle = statistics.median(seconds)
        spread = (max(seconds) - min(seconds)) / middle
        steady = spread <= 0.30
        say(f"{name:<8} {', '.join(f'{s:.2f}' for s in seconds)} s  median {middle:.2f} s  spread {spread:.0%}{'' if steady else '  -> not steady'}")
        if steady or attempt == 2:
            ok = middle < LIMITS[name]
            say(f"{name:<8} {'PASSED' if ok else 'FAILED'}: {middle:.2f} s, limit {LIMITS[name]:.0f} s")
            return ok
    raise AssertionError


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    count = int(sys.argv[1]) if len(sys.argv) > 1 else 4000
    if FOLDER.exists():
        if not (FOLDER / MARKER).exists():
            sys.exit(f"Refusing to delete {FOLDER}: no {MARKER}")
        shutil.rmtree(FOLDER)
    FOLDER.mkdir()
    (FOLDER / MARKER).write_text("Made by speed.py. Safe to delete.\n")
    tags, chats = made_up(count)
    say(f"\n== {dt.datetime.now():%Y-%m-%d %H:%M}, {count} chats, {psutil.cpu_count()} processor threads, {psutil.virtual_memory().total / 1e9:.0f} GB memory")
    first = chatlib(FOLDER / "tags-only", "init")
    say(f"first command of this run (init): {first:.2f} s, not counted")
    (FOLDER / "tags-only" / "tags.json").write_text(json.dumps({"format": 1, "tags": tags}), encoding="utf-8")
    chatlib(FOLDER / "tags-only", "sync")
    (FOLDER / "list.json").write_text(json.dumps(chats), encoding="utf-8")
    full = FOLDER / "full"

    def do_import(n: int) -> float:
        shutil.rmtree(full, ignore_errors=True)
        shutil.copytree(FOLDER / "tags-only", full)
        return chatlib(full, "import", str(FOLDER / "list.json"))

    def do_add(n: int) -> float:
        chat_id = f"{90_000_000 + n}-4444-4444-4444-444444444444"
        return chatlib(full, "add", f"https://claude.ai/chat/{chat_id}", f"[Speed] new chat {n}", "--tag", "Tag 5", "Tag 50", "--field", "Date=2026-12-23")

    results = {
        "import": measure("import", do_import),
        "sync": measure("sync", lambda n: chatlib(full, "sync")),
        "add": measure("add", do_add_again(do_add)),
        "tag": measure("tag", lambda n: chatlib(full, "tag", f"{100 + n:08d}", f"Tag {next(COUNTER) % 110}", "Tag 119")),
        "rename": measure("rename", lambda n: chatlib(full, "rename", f"{200 + n:08d}", f"[Speed] renamed {next(COUNTER)}")),
    }
    more = [{**c, "id": c["id"].replace("-4444-", "-5555-", 1), "url": c["url"].replace("-4444-", "-5555-", 1)} for c in chats[:1000]]
    (FOLDER / "more.json").write_text(json.dumps(more), encoding="utf-8")
    say(f"a second import, {len(more)} chats into these {count} (one run, no limit set): {chatlib(full, 'import', str(FOLDER / 'more.json')):.2f} s")
    chats_now = len(json.loads((full / "chat.json").read_text(encoding="utf-8"))["chats"])
    say(f"afterwards the library has {chats_now} chats; checking it once more with sync: {chatlib(full, 'sync'):.2f} s")
    shutil.rmtree(FOLDER)
    say("ALL PASSED" if all(results.values()) else f"FAILED: {[k for k, ok in results.items() if not ok]}")
    return 0 if all(results.values()) else 1


def do_add_again(do_add):
    """`add` needs a new chat each time, also when it's measured again."""
    return lambda n: do_add(next(COUNTER))


COUNTER = iter(range(1, 10**6))

if __name__ == "__main__":
    sys.exit(main())
