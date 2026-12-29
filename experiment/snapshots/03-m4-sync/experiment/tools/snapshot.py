"""Plain copy of the project files after a milestone (experiment rule: no Git, so this is the undo).

Run from anywhere:  py -3.14 experiment/tools/snapshot.py <step>      e.g. m2-json-init
Writes experiment/snapshots/<NN>-<step>/ with a MANIFEST.txt (sha256 of every file), reads every copy
back and compares it. Never overwrites or deletes a snapshot. Leaves out what can be rebuilt or must
stay private: .venvs, tagstudio-src, "start context", scratch libraries, caches and .git.
"""

import hashlib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SNAPSHOTS = ROOT / "experiment" / "snapshots"
FILES = ["*.py", "*.json", "*.md", "*.txt", "*.ini", ".gitignore", "LICENSE"]  # in the project root
FOLDERS = ["docs", "tests", "experiment"]
SKIP_PARTS = {"scratch", "__pycache__", "snapshots", ".pytest_cache", ".chatlib", ".TagStudio", "chats"}


def wanted() -> list[Path]:
    found = {p for pattern in FILES for p in ROOT.glob(pattern) if p.is_file()}
    for folder in FOLDERS:
        for p in (ROOT / folder).rglob("*"):
            parts = p.relative_to(ROOT).parts
            if p.is_file() and not any(x in SKIP_PARTS or x.startswith(("p2-scratch-", "lib-")) for x in parts):
                found.add(p)
    return sorted(found)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    if len(sys.argv) != 2 or not sys.argv[1].strip():
        print(__doc__)
        return 2
    numbers = [int(p.name[:2]) for p in SNAPSHOTS.glob("[0-9][0-9]-*") if p.is_dir()]
    target = SNAPSHOTS / f"{max(numbers, default=-1) + 1:02d}-{sys.argv[1].strip()}"
    target.mkdir(parents=True)  # fails if it exists: a snapshot is never overwritten
    lines = []
    for source in wanted():
        rel = source.relative_to(ROOT)
        copy = target / rel
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, copy)
        if digest(copy) != digest(source):
            print(f"FAILED: {rel} differs from its copy")
            return 1
        lines.append(f"{digest(copy)}  {rel.as_posix()}")
    (target / "MANIFEST.txt").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    print(f"{target.relative_to(ROOT).as_posix()}: {len(lines)} files, all read back and equal")
    return 0


if __name__ == "__main__":
    sys.exit(main())
