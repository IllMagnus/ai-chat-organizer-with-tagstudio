"""Do the tests notice mistakes? Puts small mistakes into copies of chatlib.py, one at a time ("mutants"),
and runs the tests on each. A mistake that no test notices is a gap in the tests, or changes nothing.

    py -3.14 experiment/tools/mutants.py <new folder> <how many> [seed] [name of a function ...]

Each mistake is one of: a comparison turned around, `and` for `or`, a `not` left out, a condition that is
always true or never, True for False, a number one too high, a whole statement left out. They are drawn at
random (same seed, same mistakes) from the functions that decide something about the user's data. Works on
four copies of the project at the same time. Prints the mistakes that no test noticed.
"""

import ast
import random
import shutil
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / ".venvs" / "v9.7.0-pr1" / "Scripts" / "python.exe"
WORKERS, PROCESSES = 4, 3
FIRST = ["test_catalog.py", "test_conflicts.py", "test_files.py", "test_meanwhile.py", "test_sync.py", "test_tag_numbers.py"]
REST = ["test_commands.py", "test_safety.py", "test_tagstudio.py", "test_crash.py", "test_random.py", "test_release.py", "test_chatlib.py"]
FUNCTIONS = """
Synced.from_document Synced.catalog numbers_at_last_write synced_tag synced_chat load_last_sync synced_from follow_ids conflict_code
Actual.__init__ Actual.url_files_elsewhere Actual.has_file same_text side_by_side short_ids_in title_in
Planner.run Planner.ask Planner.differs Planner.problem Planner.match_tags Planner.taken_off_every_chat Planner.need
Planner._plan_new_tag Planner.still_there Planner.sides Planner.is_written Planner.how_to_keep Planner.compare_tag Planner.plan_chat
Planner.known_path Planner.find_file Planner.paths_with_id Planner.strays_with Planner.entry_ids Planner.is_only_one_with Planner.free_path
Planner.plan_file Planner.plan_entry Planner.compare_tags Planner.compare_fields Planner.keep_field Planner.typed Planner.plan_removal
Planner.how_to_add_again Planner.tag_added_there Planner.note_leftovers
apply_plan Unfinished.load Unfinished.was_edited set_files set_number execute finish_files next_last_sync report_conflicts run_write
refuse_files_as_folders take_over edit_add edit_tag edit_untag edit_rename edit_field edit_remove edit_import find_chat
run_restore edits_since backup_as_it_is swap_in files_to_make run_init check_init_folder add_ts_ignore_line
library_lock work_dir check_disk_space list_backups newest_backup make_backup zip_files list_chat_files read_url_file write_file use_file
OpenLibrary.changed_outside OpenLibrary.change_tag OpenLibrary.add_entries OpenLibrary.move_entry OpenLibrary.entries
""".split()
TURNED = {
    ast.Eq: "!=", ast.NotEq: "==", ast.Lt: "<=", ast.LtE: "<", ast.Gt: ">=", ast.GtE: ">",
    ast.In: "not in", ast.NotIn: "in", ast.Is: "is not", ast.IsNot: "is",
}  # fmt: skip


def mistakes(source: str, wanted: list[str]) -> list[tuple[str, int, str, tuple[int, int], str]]:
    """(function, line, what, (start, end) in the source, the new text) for every possible mistake."""
    lines = [0]
    for line in source.encode().split(b"\n"):
        lines.append(lines[-1] + len(line) + 1)

    def spot(node: ast.AST) -> tuple[int, int]:
        return lines[node.lineno - 1] + node.col_offset, lines[node.end_lineno - 1] + node.end_col_offset

    raw = source.encode()
    text = lambda node: raw[slice(*spot(node))].decode()  # noqa: E731
    found = []

    def look(name: str, function: ast.AST) -> None:
        docstring = function.body[0] if isinstance(function.body[0], ast.Expr) and isinstance(function.body[0].value, ast.Constant) else None
        for node in ast.walk(function):
            def add(what: str, new: str, at: ast.AST = node) -> None:
                found.append((name, at.lineno, what, spot(at), new))

            if isinstance(node, ast.Compare) and len(node.ops) == 1:
                turned = TURNED[type(node.ops[0])]
                add("turned around", f"({text(node.left)} {turned} {text(node.comparators[0])})")
            elif isinstance(node, ast.BoolOp):
                other = " or " if isinstance(node.op, ast.And) else " and "
                add("and/or", "(" + other.join(f"({text(v)})" for v in node.values) + ")")
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                add("not left out", f"bool({text(node.operand)})")
            elif isinstance(node, (ast.If, ast.IfExp, ast.While)):
                add("always", "True", node.test) if not isinstance(node, ast.While) else None
                add("never", "False", node.test)
            elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
                add("True/False", str(not node.value))
            elif isinstance(node, ast.Constant) and type(node.value) is int and node.value < 1000:
                add("one more", str(node.value + 1))
            elif isinstance(node, (ast.Expr, ast.AugAssign)) and node is not docstring and not isinstance(getattr(node, "value", None), (ast.Constant, ast.Yield)):
                add("left out", "pass")
            elif isinstance(node, ast.comprehension):
                for condition in node.ifs:
                    add("filter left out", "True", condition)

    for node in ast.parse(source).body:
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            look(node.name, node)
        elif isinstance(node, ast.ClassDef):
            for method in node.body:
                if isinstance(method, ast.FunctionDef) and f"{node.name}.{method.name}" in wanted:
                    look(f"{node.name}.{method.name}", method)
    return found


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    target, many = Path(sys.argv[1]).absolute(), int(sys.argv[2])
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    wanted = sys.argv[4:] or FUNCTIONS
    source = (ROOT / "chatlib.py").read_text(encoding="utf-8")
    every = mistakes(source, wanted)
    chosen = random.Random(seed).sample(every, min(many, len(every)))
    print(f"{len(every)} possible mistakes in {len({m[0] for m in every})} functions; trying {len(chosen)}, seed {seed}", flush=True)
    copies: Queue[Path] = Queue()
    for n in range(WORKERS):
        subprocess.run([sys.executable, str(ROOT / "experiment" / "tools" / "review_copy.py"), str(target / f"copy{n}")], check=True, stdout=subprocess.DEVNULL)
        copies.put(target / f"copy{n}")

    def run(copy: Path, files: list[str]) -> bool:
        """Whether all these tests pass."""
        command = [str(PYTHON), "-m", "pytest", "-q", "-x", "-n", str(PROCESSES), "-p", "no:cacheprovider", *(f"tests/{f}" for f in files)]
        try:
            return subprocess.run(command, cwd=copy, capture_output=True, timeout=400, check=False).returncode == 0
        except subprocess.TimeoutExpired:
            return False  # it hangs: that's noticed, too

    survivors, started = [], time.monotonic()

    def try_one(mistake: tuple) -> None:
        name, line, what, (start, end), new = mistake
        raw = source.encode()
        changed = raw[:start] + new.encode() + raw[end:]
        try:
            compile(changed, "x", "exec")
        except SyntaxError:
            return
        copy = copies.get()
        try:
            (copy / "chatlib.py").write_bytes(changed)
            if run(copy, FIRST) and run(copy, REST):
                old = " ".join(raw[start:end].decode().split())
                survivors.append((line, f"{name}, line {line}, {what}: {old[:150]}  ->  {' '.join(new.split())[:150]}"))
                print("NOT NOTICED  " + survivors[-1][1], flush=True)
        finally:
            copies.put(copy)

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(try_one, chosen))
    print(f"\n{len(chosen) - len(survivors)} of {len(chosen)} noticed, in {time.monotonic() - started:.0f} s")
    for n in range(WORKERS):
        shutil.rmtree(target / f"copy{n}", ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
