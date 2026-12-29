"""A private copy of the project for a reviewer: code, tests and docs, without anything private.

    py -3.14 experiment/tools/review_copy.py <target folder>

The copy uses the original TagStudio source copies and venvs (read-only by agreement); its own tests
write only into its own tests/scratch/. Refuses a target that exists.
"""

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = ["chatlib.py", "compat.json", "settings.example.json", "pytest.ini", "requirements.txt", "README.md"]


def main() -> int:
    target = Path(sys.argv[1])
    target.mkdir(parents=True)
    for name in FILES:
        shutil.copy2(ROOT / name, target / name)
    shutil.copytree(ROOT / "docs", target / "docs")
    (target / "tests").mkdir()
    for path in (ROOT / "tests").glob("*.py"):
        shutil.copy2(path, target / "tests" / path.name)
    (target / "experiment" / "tools").mkdir(parents=True)
    shutil.copy2(ROOT / "experiment" / "tools" / "random_many.py", target / "experiment" / "tools" / "random_many.py")
    helpers = target / "tests" / "helpers.py"
    text = helpers.read_text(encoding="utf-8")
    for name, folder in (("SOURCE_ROOT", "tagstudio-src"), ("VENV_ROOT", ".venvs")):
        old = f'{name} = REPO / "{folder}"'
        assert text.count(old) == 1, old
        text = text.replace(old, f'{name} = Path({str(ROOT / folder)!r})')
    helpers.write_text(text, encoding="utf-8", newline="\n")
    settings = (ROOT / "settings.json").read_text(encoding="utf-8")
    settings = settings.replace('"tagstudio-src"', f'"{(ROOT / "tagstudio-src").as_posix()}"').replace('".venvs"', f'"{(ROOT / ".venvs").as_posix()}"')
    (target / "settings.json").write_text(settings, encoding="utf-8", newline="\n")
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
