"""Which tests check the same thing in the same way? Runs the whole suite once on a private copy, records which
lines of chatlib.py each test runs, and lists different tests that run (nearly) the same lines.

    py -3.14 experiment/tools/overlap.py <new folder>

The same lines don't prove that two tests are doubles: the data may differ. They're the ones worth a look.
"""

import json
import os
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = """
import json, os, sys
import pytest

mon, TOOL = sys.monitoring, 3
mon.use_tool_id(TOOL, "overlap")
lines = set()

def on_line(code, line):
    if code.co_filename.endswith("chatlib.py"):
        lines.add(line)
    return mon.DISABLE

mon.register_callback(TOOL, mon.events.LINE, on_line)

@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    lines.clear()
    mon.set_events(TOOL, mon.events.LINE)
    mon.restart_events()
    try:
        return (yield)
    finally:
        mon.set_events(TOOL, 0)
        with open(os.path.join(os.environ["OVERLAP_DIR"], f"{os.getpid()}.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps([item.nodeid, sorted(lines)]) + "\\n")
"""


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    target = Path(sys.argv[1]).absolute()
    subprocess.run([sys.executable, str(ROOT / "experiment" / "tools" / "review_copy.py"), str(target)], check=True, stdout=subprocess.DEVNULL)
    (target / "tests" / "overlap_plugin.py").write_text(PLUGIN, encoding="utf-8")
    results = target / "overlap"
    results.mkdir()
    python = ROOT / ".venvs" / "v9.7.0-pr1" / "Scripts" / "python.exe"
    env = {**os.environ, "PYTHONPATH": str(target / "tests"), "OVERLAP_DIR": str(results)}
    run = subprocess.run([str(python), "-m", "pytest", "-q", "-p", "overlap_plugin"], cwd=target, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    print(run.stdout.strip().split("\n")[-1])
    seen = [json.loads(line) for file in results.glob("*.jsonl") for line in file.read_text("utf-8").splitlines()]
    by_test: dict[str, set[int]] = defaultdict(set)  # all variants of one test function together
    variants: dict[str, int] = defaultdict(int)
    for name, lines in seen:
        function = re.sub(r"\[.*", "", name, flags=re.DOTALL)
        by_test[function] |= set(lines)
        variants[function] += 1
    masks = {name: sum(1 << n for n in lines) for name, lines in by_test.items() if len(lines) > 40}
    names = sorted(masks)
    print(f"{len(seen)} tests from {len(by_test)} functions; {len(masks)} of them run more than 40 lines of chatlib.py")
    pairs = []
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            both, either = (masks[a] & masks[b]).bit_count(), (masks[a] | masks[b]).bit_count()
            if both / either >= 0.985:
                pairs.append((both / either, a, b))
    for share, a, b in sorted(pairs, reverse=True):
        print(f"{share:.1%}  {a.removeprefix('tests/')}  =  {b.removeprefix('tests/')}")
    print(f"{len(pairs)} pairs with at least 98.5 % the same lines")
    print("most variants:", ", ".join(f"{n.split('::')[1]} {v}" for n, v in sorted(variants.items(), key=lambda x: -x[1])[:12]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
