"""Which tests check the same thing in the same way? Runs the whole suite once on a private copy, records which
lines of chatlib.py each test runs, and lists different tests that run (nearly) the same lines.

    py -3.14 experiment/tools/overlap.py <new folder>

The same lines don't prove that two tests are doubles: the data may differ. They're the ones worth a look.
"""

import re
import sys
from collections import defaultdict
from pathlib import Path

from lines_of_tests import copy_of_project, record


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    target = Path(sys.argv[1]).absolute()
    copy_of_project(target)
    seen = record(target)
    by_test: dict[str, set[int]] = defaultdict(set)  # all variants of one test function together
    variants: dict[str, int] = defaultdict(int)
    for test in seen:
        function = re.sub(r"\[.*", "", test.name, flags=re.DOTALL)
        by_test[function] |= test.lines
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
