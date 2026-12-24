"""The interpreter running AI Project Lab wins over the PATH for RTK commands and for ruff/mypy/pip-audit."""

import os
import shutil
import subprocess
import sys

import pytest

from ai_lab.execution import CommandPolicy, Sandbox, TerminalExecutor, Workspace
from ai_lab.execution.sandbox import find_tool, interpreter_dirs
from ai_lab.integrations.rtk import RtkOptimizer
from ai_lab.validation import TestRunner

EXE = ".exe" if os.name == "nt" else ""


def _fake_tool(folder, name):
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{name}{EXE}"
    path.write_text("")
    path.chmod(0o755)
    return str(path)


@pytest.fixture
def python_without_pytest(tmp_path_factory):
    """A real Python (venv without pip) that cannot import pytest."""
    target = tmp_path_factory.mktemp("nopytest")
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(target)], check=True, capture_output=True)
    scripts = target / ("Scripts" if os.name == "nt" else "bin")
    probe = subprocess.run([str(scripts / f"python{EXE}"), "-c", "import pytest"], capture_output=True, check=False)
    assert probe.returncode != 0
    return scripts


def test_rtk_prepare_puts_interpreter_first_only_for_that_subprocess(tmp_path):
    path_before = os.environ["PATH"]
    _, _, env = Sandbox().prepare(["rtk", "pytest", "-q"], tmp_path, resolved=True)
    assert env["PATH"].split(os.pathsep)[: len(interpreter_dirs())] == interpreter_dirs()
    assert os.environ["PATH"] == path_before  # the process PATH is untouched
    # Without RTK the environment is exactly the scrubbed one, as before.
    _, _, plain = Sandbox().prepare(["python", "-V"], tmp_path)
    assert plain == Sandbox().env() and plain.get("PATH") == os.environ.get("PATH")


@pytest.mark.skipif(shutil.which("rtk") is None, reason="rtk not installed")
def test_rtk_uses_this_interpreter_even_with_a_pytest_less_python_first_on_path(tmp_path, monkeypatch,
                                                                                python_without_pytest):
    # The PATH has only the pytest-less python: every other folder with a python or pytest is removed.
    def has_python_or_pytest(folder):
        return any(shutil.which(name, path=folder) for name in ("python", "python3", "pytest"))
    rest = [d for d in os.environ["PATH"].split(os.pathsep) if d and not has_python_or_pytest(d)]
    monkeypatch.setenv("PATH", os.pathsep.join([str(python_without_pytest), *rest]))
    ws = Workspace(tmp_path)
    ws.write_file("test_x.py", "def test_ok():\n    assert True\n\ndef test_bad():\n    assert 1 == 2\n")
    rtk = RtkOptimizer()
    terminal = TerminalExecutor(ws, CommandPolicy(ws.root), Sandbox(), mode="autonomous", rtk=rtk)
    assert rtk.wrap(["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", "."])  # RTK really wraps it
    report = TestRunner(ws, terminal).run()
    assert "No module named pytest" not in report.output
    assert report.passed is False and any("test_bad" in f for f in report.failures)


@pytest.mark.parametrize("tool", ["ruff", "mypy", "pip-audit"])
def test_interpreter_folder_wins_over_path_for_python_tools(tmp_path, monkeypatch, tool):
    interp, elsewhere = tmp_path / "venv" / "Scripts", tmp_path / "elsewhere"
    mine, other = _fake_tool(interp, tool), _fake_tool(elsewhere, tool)
    monkeypatch.setattr(sys, "executable", str(interp / f"python{EXE}"))
    monkeypatch.setenv("PATH", str(elsewhere))
    assert os.path.normcase(find_tool(tool)) == os.path.normcase(mine)
    argv, _, _ = Sandbox().prepare([tool, "--version"], tmp_path)
    assert os.path.normcase(argv[0]) == os.path.normcase(mine)
    os.remove(mine)  # not installed with the interpreter -> falls back to the PATH
    assert os.path.normcase(find_tool(tool)) == os.path.normcase(other)


def test_other_programs_still_come_from_path_only(tmp_path, monkeypatch):
    interp, elsewhere = tmp_path / "venv" / "Scripts", tmp_path / "elsewhere"
    _fake_tool(interp, "npm")
    other = _fake_tool(elsewhere, "npm")
    monkeypatch.setattr(sys, "executable", str(interp / f"python{EXE}"))
    monkeypatch.setenv("PATH", str(elsewhere))
    assert os.path.normcase(find_tool("npm")) == os.path.normcase(other)
