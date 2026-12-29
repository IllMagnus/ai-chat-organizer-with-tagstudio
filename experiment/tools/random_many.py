"""The random test of tests/test_random.py with many more seeds, spread over processes.

Run in the release's venv, from the project folder:
    .venvs/v9.7.0-pr1/Scripts/python experiment/tools/random_many.py <first seed> <how many> [rounds | commands]
"commands": random commands between the edits, instead of rounds of edits and `sync`.
Works only in tests/scratch/random-many/ (marker-file rule). Prints every seed that fails.
"""

import shutil
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

import pytest  # noqa: E402

import chatlib  # noqa: E402
from helpers import CHATS, MARKER, SCRATCH, TAGS, Library, make_real  # noqa: E402
from test_random import play, test_random_commands_between_edits_on_both_sides  # noqa: E402

FOLDER = SCRATCH / "random-many"


def one(seed: int, rounds: int) -> tuple[int, dict | None, str]:
    folder = FOLDER / str(seed)
    folder.mkdir()
    patch = pytest.MonkeyPatch()
    try:
        setup = make_real(folder)
        shutil.copytree(FOLDER / "empty" / "lib", setup.library)
        library = Library(setup)
        library.put(TAGS, CHATS)
        library.sync_ok()
        if rounds:
            seen = play(library, seed, rounds, patch)
        else:
            test_random_commands_between_edits_on_both_sides(setup, library, seed)
            seen = {"command runs": 1}
        shutil.rmtree(folder, ignore_errors=True)
        return seed, seen, ""
    except BaseException:  # noqa: BLE001  (every failure is reported, with its folder left for a look)
        return seed, None, traceback.format_exc()[-2500:]
    finally:
        patch.undo()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    first, many = int(sys.argv[1]), int(sys.argv[2])
    rounds = 0 if "commands" in sys.argv else int(sys.argv[3]) if len(sys.argv) > 3 else 5
    if FOLDER.exists():
        assert (FOLDER / MARKER).exists(), f"{FOLDER} has no marker"
        shutil.rmtree(FOLDER)
    (FOLDER / "empty").mkdir(parents=True)
    (FOLDER / MARKER).write_text("Safe to delete.\n")
    empty = make_real(FOLDER / "empty")
    assert chatlib.run_init(empty.base, library=empty.library).exit_code == 0
    started, totals, failed = time.monotonic(), {}, []
    with ProcessPoolExecutor(max_workers=12) as pool:
        for seed, seen, error in pool.map(one, range(first, first + many), [rounds] * many):
            if error:
                failed.append(seed)
                if len(failed) <= 3:
                    print(f"--- seed {seed}\n{error}")
            else:
                for key, n in seen.items():
                    totals[key] = totals.get(key, 0) + n
    print(f"{many - len(failed)}/{many} seeds passed in {time.monotonic() - started:.0f} s; rounds: {totals}; failed: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
