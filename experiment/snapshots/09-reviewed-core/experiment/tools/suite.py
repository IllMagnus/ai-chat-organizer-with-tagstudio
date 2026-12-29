"""The whole test suite on a private copy, so that work on the project can go on meanwhile.

    py -3.14 experiment/tools/suite.py <new folder> [pytest options]

Prints only what matters: failures, their reasons, and the summary. The copy stays there for a look.
"""

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def main() -> int:
    target = Path(sys.argv[1]).absolute()
    subprocess.run([sys.executable, str(ROOT / "experiment" / "tools" / "review_copy.py"), str(target)], check=True, stdout=subprocess.DEVNULL)
    python = ROOT / ".venvs" / "v9.7.0-pr1" / "Scripts" / "python.exe"
    run = subprocess.run([str(python), "-m", "pytest", "-q", *sys.argv[2:]], cwd=target, capture_output=True, text=True, encoding="utf-8", errors="replace")
    (target / "result.txt").write_text(run.stdout + run.stderr, encoding="utf-8")
    shown = [line[:300] for line in run.stdout.splitlines() if re.match(r"(FAILED|ERROR|SKIPPED|E  )|.*\\d (passed|failed)", line)]
    print("\n".join(shown[-60:]) or run.stdout[-2000:] + run.stderr[-2000:])
    print(f"everything: {target / 'result.txt'}")
    return run.returncode


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
