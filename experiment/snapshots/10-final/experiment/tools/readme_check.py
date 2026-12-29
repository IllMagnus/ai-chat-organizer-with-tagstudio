"""Finish line A10: every command in the README works exactly as it's written.

    py -3.14 experiment/tools/readme_check.py <empty folder>

Plays a new user: makes a fresh copy of the project in that folder (without this computer's
environment and library), follows the setup, then runs every ```powershell block of README.md in
order, in Windows PowerShell, from the repo folder. Checks the library after every command with
`check`. Writes experiment/readme-log.md. Needs the internet (it downloads the Python packages).
"""

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOG = ROOT / "experiment" / "readme-log.md"
RELEASE = "v9.7.0-pr1"
sys.stdout.reconfigure(encoding="utf-8")


def main() -> int:
    target = Path(sys.argv[1]).absolute()
    repo = target / "organizing-ai-chats"
    repo.mkdir(parents=True)
    for name in ("chatlib.py", "compat.json", "settings.example.json", "pytest.ini", "requirements.txt", "README.md", "LICENSE", "settings.json"):
        shutil.copy2(ROOT / name, repo / name)
    shutil.copytree(ROOT / "docs", repo / "docs")
    (repo / "tests").mkdir()
    for path in (ROOT / "tests").glob("*.py"):
        shutil.copy2(path, repo / "tests" / path.name)
    # setup step 1: the source copy; step 2: the paths in settings.json
    shutil.copytree(ROOT / "tagstudio-src" / RELEASE, repo / "tagstudio-src" / RELEASE, ignore=shutil.ignore_patterns("__pycache__"))
    settings = json.loads((repo / "settings.example.json").read_text(encoding="utf-8"))
    mine = json.loads((ROOT / "settings.json").read_text(encoding="utf-8"))
    settings["app_install_dir"] = mine["app_install_dir"]
    settings["library_dir"] = (target / "AI Chats").as_posix()
    (repo / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")

    readme = (repo / "README.md").read_text(encoding="utf-8")
    log = ["# Every command of the README, run in a fresh copy (finish line A10)", ""]
    failed = 0
    table = re.search(r"```text\n(url,title.*?)```", readme, re.DOTALL)[1]
    (repo / "chats.csv").write_text(table, encoding="utf-8")
    blocks = [re.sub(r"(?m)^ {3}", "", b).strip() for b in re.findall(r"```powershell\n(.*?)```", readme, re.DOTALL)]
    for n, block in enumerate(blocks, 1):
        started = time.perf_counter()
        command = f"[Console]::OutputEncoding = [Text.Encoding]::UTF8; {block}; exit $LASTEXITCODE"
        result = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", command], capture_output=True, cwd=repo, check=False)
        out = (result.stdout + result.stderr).decode("utf-8", errors="replace").replace("\r\n", "\n").strip()
        seconds = time.perf_counter() - started
        ok = result.returncode == 0
        if ok and "chatlib.py init" in "\n".join(blocks[:n]):
            state = subprocess.run(["py", "-3.14", str(repo / "chatlib.py"), "check", "--offline"], capture_output=True, check=False)
            ok = state.returncode == 0
            out += "" if ok else "\n--- check afterwards:\n" + state.stdout.decode("utf-8", errors="replace")
        failed += not ok
        print(f"{'ok    ' if ok else 'FAILED'} {seconds:6.1f} s  {block}")
        lines = out.split("\n")
        log += [f"{n}. `{block}` ({seconds:.1f} s, exit {result.returncode})", "", "```text", *lines[:40], *(["..."] if len(lines) > 40 else []), "```", ""]
    log.append(f"{len(blocks) - failed} of {len(blocks)} commands worked as written.")
    LOG.write_text("\n".join(log) + "\n", encoding="utf-8", newline="\n")
    print(log[-1])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
