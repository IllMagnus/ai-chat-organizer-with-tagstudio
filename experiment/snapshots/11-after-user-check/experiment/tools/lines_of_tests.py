"""Which lines of chatlib.py does each test run, and how long does it take? For overlap.py and mutants.py.

Used in two ways: `record(copy)` runs the whole suite on a private copy, and pytest loads this file as a
plugin there, which does the recording. For mutants.py the plugin also picks the tests that the file ONLY
lists, and stops after BUDGET seconds.
Lines that run in another process aren't seen (some tests of test_crash.py and test_tagstudio.py).
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / ".venvs" / "v9.7.0-pr1" / "Scripts" / "python.exe"
USED_UP = "the time for this mistake is used up"


class Test(NamedTuple):
    name: str
    lines: frozenset[int]  # of the test itself
    before: frozenset[int]  # of its fixtures: what makes its library
    seconds: float


def command_for_tests(*options: str) -> list[str]:
    return [str(PYTHON), "-m", "pytest", "-q", "-p", "lines_of_tests", "-p", "no:cacheprovider", *options]


def environment(**more: str) -> dict[str, str]:
    return {**os.environ, "PYTHONPATH": str(Path(__file__).parent), "PYTHONDONTWRITEBYTECODE": "1", **more}


def copy_of_project(target: Path) -> None:
    subprocess.run([sys.executable, str(ROOT / "experiment" / "tools" / "review_copy.py"), str(target)], check=True, stdout=subprocess.DEVNULL)


def record(copy: Path) -> list[Test]:
    """Run the whole suite in a copy; ends the program if a test fails."""
    folder = copy / "lines"
    folder.mkdir()
    run = subprocess.run(
        command_for_tests(), cwd=copy, env=environment(LINES_DIR=str(folder)), capture_output=True, text=True, encoding="utf-8", errors="replace", check=False
    )
    print(run.stdout.strip().split("\n")[-1], flush=True)
    if run.returncode:
        sys.exit(run.stdout[-3000:])
    seen = [json.loads(line) for file in folder.glob("*.jsonl") for line in file.read_text("utf-8").splitlines()]
    return [Test(name, frozenset(lines), frozenset(before), seconds) for name, lines, before, seconds in seen]


# ---- the plugin

if "pytest" in sys.modules:
    import pytest

    MONITORING, TOOL = sys.monitoring, 3
    LINE = MONITORING.events.LINE
    folder, budget, started = os.environ.get("LINES_DIR"), float(os.environ.get("BUDGET", "inf")), time.monotonic()
    lines: set[int] = set()

    def on_line(code, line: int) -> object:
        if code.co_filename.endswith("chatlib.py"):
            lines.add(line)
        return MONITORING.DISABLE  # once per test is enough, and fast

    if folder:
        MONITORING.use_tool_id(TOOL, "lines of tests")
        MONITORING.register_callback(TOOL, LINE, on_line)

    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
        if only := os.environ.get("ONLY"):  # these tests, in this order
            place = {name: n for n, name in enumerate(json.loads(Path(only).read_text("utf-8")))}
            items[:] = sorted((item for item in items if item.nodeid in place), key=lambda item: place[item.nodeid])

    def watched(item: pytest.Item, phase: str):
        lines.clear()
        if folder:
            MONITORING.set_events(TOOL, LINE)
            MONITORING.restart_events()
        start = time.perf_counter()
        try:
            return (yield)
        finally:
            if folder:
                MONITORING.set_events(TOOL, 0)
            item.stash[phase] = (sorted(lines), time.perf_counter() - start)

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_setup(item: pytest.Item):
        return (yield from watched(item, "before"))

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_call(item: pytest.Item):
        return (yield from watched(item, "test"))

    def pytest_runtest_teardown(item: pytest.Item) -> None:
        if folder:
            (before, setup), (test, call) = item.stash.get("before", ([], 0.0)), item.stash.get("test", ([], 0.0))
            with open(Path(folder) / f"{os.getpid()}.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps([item.nodeid, test, before, round(setup + call, 3)]) + "\n")
        if time.monotonic() - started > budget:
            item.session.shouldstop = USED_UP
