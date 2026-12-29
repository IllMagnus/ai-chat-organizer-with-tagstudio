"""Tests for `chatlib.py test` (M6), with small stand-ins for the P2 scripts and for pip.

The real thing (downloading an environment, running the real scripts) takes minutes and needs the
internet, so it isn't part of the automatic tests.
"""

import datetime as dt
import json
import subprocess
import sys
from pathlib import Path

import pytest

import chatlib
from helpers import RELEASE, SOURCE_ROOT, TODAY, Fake, Real, compat_entry, lines, make_real, make_source, make_venv

GOOD = """\
import os
stand_in = os.environ.get("P2_FORCE_STANDIN") == "1"
print("Qt mode: " + ("stand-in helper (no PySide6)" if stand_in else "real Qt (PySide6)"))
print("[PASS] 1 fine - è")
print()
print("{passed}/{total} passed")
"""


@pytest.fixture
def base(scratch: Path) -> Real:
    """chatlib's folder with this repo's real source copy and venv, and tiny P2 scripts."""
    setup = make_real(scratch)
    (setup.base / "tests").mkdir()
    for n, name in enumerate(name for group in chatlib.P2_SCRIPTS for name in group):
        script(setup, name, GOOD.format(passed=n + 1, total=n + 1))
    return setup


def script(setup: Real, name: str, text: str) -> None:
    (setup.base / "tests" / name).write_text(text, encoding="utf-8")


def compat(setup: Real) -> dict:
    return json.loads((setup.base / "compat.json").read_text("utf-8"))


def test_a_release_that_passes_is_recorded(base: Real) -> None:
    report = chatlib.run_test(base.base, today=TODAY)
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert "10/10 checks passed with real Qt" in report.render() and "10/10 checks passed with the stand-in" in report.render()
    assert "the release in use" in report.result
    entry = compat(base)["tested"][0]
    os_name = chatlib.windows_name()
    assert entry["runs"][:2] == [
        {"os": os_name, "date": "2026-12-17", "qt": "real", "p2": "10/10"},
        {"os": os_name, "date": "2026-12-17", "qt": "stand-in", "p2": "10/10"},
    ]
    assert chatlib.validate_compat(compat(base)) == []


def test_runs_on_other_systems_stay(base: Real) -> None:
    data = compat(base)
    linux = {"os": "Linux", "date": "2026-12-14", "qt": "real", "p2": "44/44"}
    data["tested"][0]["runs"].append(linux)
    chatlib.write_json(base.base / "compat.json", data)
    chatlib.run_test(base.base, today=TODAY)
    chatlib.run_test(base.base, today=TODAY + dt.timedelta(days=1))
    runs = compat(base)["tested"][0]["runs"]
    assert linux in runs and [r["date"] for r in runs if r["os"] != "Linux"] == ["2026-12-18", "2026-12-18"]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (GOOD.format(passed=2, total=3) + 'print("[FAIL] 2 tags - broken")', "p2_test3.py: [FAIL] 2 tags - broken"),
        ("raise ImportError('No module named new_package')", "ImportError: No module named new_package"),
        ("", "p2_test3.py: it ended without a result"),
        (GOOD.format(passed=1, total=1).replace("not_there", "").replace('"real Qt (PySide6)"', '"stand-in helper (no PySide6)"'),
         "it ran with stand-in Qt instead of real: is PySide6 installed?"),
    ],
)  # fmt: skip
def test_anything_wrong_records_nothing(base: Real, text: str, expected: str) -> None:
    script(base, "p2_test3.py", text)
    before = (base.base / "compat.json").read_bytes()
    report = chatlib.run_test(base.base)
    assert report.exit_code == chatlib.EXIT_ERROR
    assert expected in report.render(), report.render()
    assert (base.base / "compat.json").read_bytes() == before


def test_a_new_release_is_added_first_and_not_switched_to(base: Real, monkeypatch: pytest.MonkeyPatch) -> None:
    root = base.root / "sources"
    source = make_source(root / "v9.8.0", version="9.8.0", db=503)
    make_source(root / RELEASE)
    make_venv(base.root / "venvs" / "v9.8.0", source, version="9.8.0")
    settings = json.loads((base.base / "settings.json").read_text("utf-8"))
    chatlib.write_json(base.base / "settings.json", {**settings, "source_root": root.as_posix(), "venv_root": (base.root / "venvs").as_posix()})
    monkeypatch.setattr(chatlib, "venv_python", lambda venv_dir: Path(sys.executable))
    report = chatlib.run_test(base.base, "v9.8.0")
    assert report.exit_code == chatlib.EXIT_OK, report.render()
    assert "check --set-active v9.8.0" in report.result
    tested = compat(base)["tested"]
    assert [e["release_tag"] for e in tested] == ["v9.8.0", RELEASE]
    assert (tested[0]["app_version"], tested[0]["db_version"], tested[0]["source_dir"]) == ("9.8.0", 503, "v9.8.0")
    assert json.loads((base.base / "settings.json").read_text("utf-8"))["active"] == RELEASE


def test_another_copy_with_the_same_version_is_noticed(fake: Fake) -> None:
    """X12: e.g. a copy of the main branch, unzipped into the tested release's folder."""
    source = fake.base / "tagstudio-src" / RELEASE
    code = source / "src" / "tagstudio" / "core" / "library.py"
    code.write_bytes(b"x = 1\ny = 2\n")
    data = fake.read("compat.json")
    data["tested"][0]["fingerprint"] = chatlib.source_fingerprint(source)
    fake.write("compat.json", data)
    assert fake.check().exit_code == chatlib.EXIT_OK
    code.write_bytes(b"x = 1\r\ny = 2\r\n")  # only other line ends
    (source / "README.md").write_text("changed")  # and files chatlib doesn't load
    assert fake.check().exit_code == chatlib.EXIT_OK
    code.write_bytes(b"x = 1\ny = 3\n")
    stop = lines(fake.check(), "STOP")[0]
    assert "isn't the code that was tested, although its version is the same" in stop and f"test {RELEASE}" in stop


def test_the_fingerprint_is_recorded_and_checked(base: Real) -> None:
    chatlib.run_test(base.base, today=TODAY)
    entry = compat(base)["tested"][0]
    assert entry["fingerprint"] == chatlib.source_fingerprint(SOURCE_ROOT / RELEASE)
    entry["fingerprint"] = "0" * 32
    chatlib.write_json(base.base / "compat.json", {"format": 1, "tested": [entry]})
    assert "isn't the code that was tested" in chatlib.run_check(base.base, offline=True).render()
    assert chatlib.run_test(base.base, today=TODAY).exit_code == chatlib.EXIT_OK  # a new test puts it right
    assert chatlib.run_check(base.base, offline=True).exit_code == chatlib.EXIT_OK


# --------------------------------------------------------------------------- which release


def test_the_installed_apps_release_is_chosen(fake: Fake) -> None:
    files = chatlib.load_files(fake.base)
    assert chatlib.choose_release(files, None) == RELEASE
    make_source(fake.base / "tagstudio-src" / "TagStudio-main", version="9.7.0rc1")  # not named like a release: left out
    make_source(fake.base / "tagstudio-src" / "v9.8.0", version="9.8.0")
    assert chatlib.choose_release(files, None) == RELEASE
    assert chatlib.choose_release(files, "v9.8.0") == "v9.8.0"
    fake.install_app("9.9.0")
    with pytest.raises(chatlib.CheckStop, match="TagStudio 9.9.0 is installed, and there is no source copy. Get it from https://github.com"):
        chatlib.choose_release(files, None)
    with pytest.raises(chatlib.CheckStop, match="No source copy of TagStudio v1.0.0 in .* There: v9.7.0-pr1, v9.8.0"):
        chatlib.choose_release(files, "v1.0.0")


def test_a_folder_with_another_version_is_refused(fake: Fake) -> None:
    make_source(fake.base / "tagstudio-src" / "v9.8.0", version="9.7.1")
    with pytest.raises(chatlib.CheckStop, match="its name must be that release's tag"):
        chatlib.run_test(fake.base, "v9.8.0")
    make_source(fake.base / "tagstudio-src" / "9.7.0-rc1", version="9.7.0-rc1")
    with pytest.raises(chatlib.CheckStop, match="lists TagStudio 9.7.0-rc1 already, as release v9.7.0-pr1"):
        chatlib.run_test(fake.base, "9.7.0-rc1")


@pytest.mark.parametrize(
    ("requires", "fits"),
    [(">=3.14,<3.15", True), (">=3.15", False), ("==3.14.*", True), ("~=3.14.0", True), ("~=3.13", True), ("<3.14", False), ("", True), ("!=2", True)],
)
def test_python_fits(requires: str, fits: bool) -> None:
    assert chatlib.python_fits(requires) is fits


def test_only_the_packages_chatlib_needs() -> None:
    needed = chatlib.core_requirements(SOURCE_ROOT / RELEASE)
    assert len(needed) == len(chatlib.CORE_PACKAGES) == 11
    assert "SQLAlchemy~=2.0.0" in needed and "PySide6==6.11.2" in needed and not any("Pillow" in n for n in needed)


# --------------------------------------------------------------------------- making the environment


class FakeRun:
    """Stands in for subprocess.run: "makes" the venv and "installs" TagStudio."""

    def __init__(self, fake: Fake, fail_at: str = "") -> None:
        self.fake, self.fail_at, self.commands = fake, fail_at, []

    def __call__(self, command: list[str], stdout=None, stderr=None, check=False) -> subprocess.CompletedProcess:
        self.commands.append(command)
        text = " ".join(command)
        if self.fail_at and self.fail_at in text:
            stdout.write("ERROR: no internet\n")
            return subprocess.CompletedProcess(command, 1)
        if "--no-deps" in command:
            venv = self.fake.base / ".venvs" / RELEASE
            make_venv(self.fake.root / "made", self.fake.base / "tagstudio-src" / RELEASE)
            for item in (self.fake.root / "made").iterdir():
                item.rename(venv / item.name)
        return subprocess.CompletedProcess(command, 0)


@pytest.fixture
def new_computer(fake: Fake) -> Fake:
    import shutil

    shutil.rmtree(fake.base / ".venvs" / RELEASE)
    pyproject = fake.base / "tagstudio-src" / RELEASE / "pyproject.toml"
    pyproject.write_text(pyproject.read_text("utf-8") + 'requires-python = ">=3.14"\ndependencies = ["SQLAlchemy~=2.0.0", "Pillow>=13", "typing-extensions"]\n', "utf-8")
    return fake


def build(fake: Fake, monkeypatch: pytest.MonkeyPatch, fail_at: str = "") -> tuple[FakeRun, list[str]]:
    run, said = FakeRun(fake, fail_at), []
    monkeypatch.setattr(chatlib.subprocess, "run", run)
    chatlib.build_venv(fake.base / ".venvs" / RELEASE, fake.base / "tagstudio-src" / RELEASE, said.append)
    return run, said


def test_build_venv(new_computer: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    run, said = build(new_computer, monkeypatch)
    venv = new_computer.base / ".venvs" / RELEASE
    assert run.commands[0] == [sys.executable, "-m", "venv", str(venv)]
    assert run.commands[1][-2:] == ["SQLAlchemy~=2.0.0", "typing-extensions"]
    assert run.commands[2][-3:] == ["--no-deps", "-e", str(new_computer.base / "tagstudio-src" / RELEASE)]
    assert "Complete" in (venv / chatlib.VENV_MARKER).read_text() and said[1].startswith("installing 2 packages")
    assert new_computer.check().exit_code == chatlib.EXIT_OK


def test_a_failed_or_cut_off_build_is_made_again(new_computer: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(chatlib.ChatlibError, match="installing 2 packages .* failed(.|\n)*ERROR: no internet"):
        build(new_computer, monkeypatch, fail_at="SQLAlchemy")
    assert new_computer.check().exit_code == chatlib.EXIT_CHECK  # half an environment isn't used
    _run, said = build(new_computer, monkeypatch)
    assert said[0] == f"removing the unfinished {RELEASE}"
    assert new_computer.check().exit_code == chatlib.EXIT_OK


def test_an_environment_made_by_hand_is_never_deleted(new_computer: Fake, monkeypatch: pytest.MonkeyPatch) -> None:
    own = new_computer.base / ".venvs" / RELEASE / "mine.txt"
    own.parent.mkdir(parents=True)
    own.write_text("x")
    with pytest.raises(chatlib.CheckStop, match="chatlib didn't make it: delete or repair it yourself"):
        build(new_computer, monkeypatch)
    assert own.exists()


def test_check_and_test_name_each_other(new_computer: Fake) -> None:
    stop = next(t for t in lines(new_computer.check(), "STOP") if "venv not found" in t)
    assert f"`chatlib.py test {RELEASE}` makes it" in stop
    new_computer.install_app("9.7.1")
    note = lines(new_computer.check(), "NOTE")[0]
    assert "chatlib.py\" test <release tag>" in note.replace('"<release tag>"', "<release tag>")


def test_main_test(base: Real, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture) -> None:
    monkeypatch.setattr(chatlib, "SCRIPT_DIR", base.base)
    assert chatlib.main(["test"]) == chatlib.EXIT_OK
    out = capsys.readouterr().out
    assert "  ...   testing with real Qt" in out and out.rstrip().endswith("the release in use")
    assert compat_entry()["release_tag"] == compat(base)["tested"][0]["release_tag"]
    (base.base / "tests" / "p2_test2.py").unlink()
    assert chatlib.main(["test", RELEASE]) == chatlib.EXIT_CHECK
    assert "The test scripts are missing: p2_test2.py" in capsys.readouterr().err
