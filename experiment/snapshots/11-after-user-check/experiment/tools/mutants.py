"""Do the tests notice mistakes? Puts small mistakes into copies of chatlib.py, one at a time ("mutants"),
and runs the tests on each. A mistake that no test notices is a gap in the tests, or changes nothing.

    py -3.14 experiment/tools/mutants.py <new folder> <how many> [seed] [name of a function ...]

Each mistake is one of: a comparison turned around, `and` for `or`, a `not` left out, a condition that is
always true or never, True for False, a number one too high, a whole statement left out. They are drawn at
random (same seed, same mistakes) from the functions that decide something about the user's data.

First the whole suite runs once, to see which test runs which lines. Then each mistake gets only the tests
that run its lines, short ones first, for at most BUDGET seconds; WORKERS copies of the project work at the
same time. Prints the mistakes that weren't noticed: the ones to look at.
"""

import ast
import json
import random
import shutil
import subprocess
import sys
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from queue import Queue

from lines_of_tests import ROOT, USED_UP, Test, copy_of_project, environment, command_for_tests, record

WORKERS, BUDGET = 10, 240
FUNCTIONS = """
Synced.from_document Synced.catalog numbers_at_last_write synced_tag synced_chat load_last_sync synced_from follow_ids conflict_code
Actual.__init__ Actual.url_files_elsewhere Actual.has_file same_text side_by_side short_ids_in title_in
Planner.run Planner.ask Planner.differs Planner.problem Planner.match_tags Planner.taken_off_every_chat Planner.need
Planner._plan_new_tag Planner.still_there Planner.sides Planner.is_written Planner.how_to_keep Planner.compare_tag Planner.plan_chat
Planner.not_in_tags_json Planner.in_brackets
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


def mistakes(source: str, wanted: list[str]) -> list[tuple[str, range, str, tuple[int, int], str]]:
    """(function, its lines, what, (start, end) in the source, the new text) for every possible mistake."""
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
                found.append((name, range(at.lineno, at.end_lineno + 1), what, spot(at), new))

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


def tests_for(where: range, tests: list[Test]) -> list[str]:
    """The tests that run these lines, file by file: files with little to run first, and short tests first."""
    files: dict[str, list[Test]] = defaultdict(list)
    for test in tests:
        if not test.lines.isdisjoint(where):
            files[test.name.split("::")[0]].append(test)
    if not files:  # only while making the library for a test
        for test in tests:
            if not test.before.isdisjoint(where):
                files[test.name.split("::")[0]].append(test)
    in_order = sorted(files.values(), key=lambda group: sum(t.seconds for t in group))
    return [t.name for group in in_order for t in sorted(group, key=lambda t: t.seconds)]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    target, many = Path(sys.argv[1]).absolute(), int(sys.argv[2])
    seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    source = (ROOT / "chatlib.py").read_text(encoding="utf-8")
    raw = source.encode()
    every = mistakes(source, sys.argv[4:] or FUNCTIONS)
    chosen = random.Random(seed).sample(every, min(many, len(every)))
    print(f"{len(every)} possible mistakes in {len({m[0] for m in every})} functions; trying {len(chosen)}, seed {seed}", flush=True)
    copies: Queue[Path] = Queue()
    for n in range(WORKERS):
        copy_of_project(target / f"copy{n}")
        copies.put(target / f"copy{n}")
    tests = record(target / "copy0")  # ends here if a test fails: otherwise every mistake would count as noticed
    missed, started = [], time.monotonic()

    def notice(copy: Path, wanted: list[str]) -> bool:
        (copy / "tests.json").write_text(json.dumps(wanted), encoding="utf-8")
        command = command_for_tests("-x", "-n", "0", *dict.fromkeys(name.split("::")[0] for name in wanted))
        try:
            run = subprocess.run(
                command, cwd=copy, env=environment(ONLY=str(copy / "tests.json"), BUDGET=str(BUDGET)), capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=BUDGET + 120, check=False, creationflags=subprocess.BELOW_NORMAL_PRIORITY_CLASS,
            )  # fmt: skip
        except subprocess.TimeoutExpired:
            return True  # it hangs
        return run.returncode != 0 and USED_UP not in run.stdout

    def try_one(mistake: tuple) -> None:
        name, where, what, (start, end), new = mistake
        changed = raw[:start] + new.encode() + raw[end:]
        try:
            compile(changed, "x", "exec")
        except SyntaxError:
            return
        wanted = tests_for(where, tests)
        copy = copies.get()
        try:
            (copy / "chatlib.py").write_bytes(changed)
            if not wanted or not notice(copy, wanted):
                old = " ".join(raw[start:end].decode().split())
                missed.append(mistake)
                how = f"by {len(wanted)} tests" if wanted else "(no test gets there)"
                print(f"NOT NOTICED {how}: {name}, line {where.start}, {what}: {old[:150]}  ->  {' '.join(new.split())[:150]}", flush=True)
        finally:
            copies.put(copy)

    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(try_one, chosen))
    print(f"\n{len(chosen) - len(missed)} of {len(chosen)} noticed, in {time.monotonic() - started:.0f} s")
    for n in range(WORKERS):
        shutil.rmtree(target / f"copy{n}", ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
