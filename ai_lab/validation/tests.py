"""Deterministic test/lint runner: detects the stack and runs its commands.

No LLM involved - test execution must be reproducible and cheap.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import asdict, dataclass, field

from ..errors import AILabError
from ..execution.sandbox import find_tool
from ..execution.terminal import CommandResult, TerminalExecutor
from ..execution.workspace import Workspace
from ..integrations.rtk import is_rtk_output_failure_line
from ..observability import EventLog

PYTEST_NO_TESTS = 5
FAILURE_LINE = re.compile(r"^(FAILED|ERROR)\s.+$", re.M)


@dataclass
class TestReport:
    __test__ = False

    passed: bool | None  # None = no tests found
    commands: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    output: str = ""
    frameworks: list[str] = field(default_factory=list)
    checks: list[dict] = field(default_factory=list)  # lint / typecheck: {name, command, passed, output}

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> TestReport:
        return cls(**{k: data.get(k) for k in ("passed", "commands", "failures", "output", "frameworks", "checks")
                      if k in data})

    def summary(self) -> str:
        if self.passed is None:
            return "no tests found"
        state = "passed" if self.passed else f"FAILED ({len(self.failures)} failures)"
        text = f"{state} via {', '.join(self.commands)}"
        failed = [c["name"] for c in self.checks if c.get("passed") is False]
        if self.checks:
            text += f"; checks: {', '.join(c['name'] for c in self.checks)}" + (f" (failing: {', '.join(failed)})" if failed else " (ok)")
        return text


class TestRunner:
    __test__ = False

    def __init__(self, workspace: Workspace, terminal: TerminalExecutor, log: EventLog | None = None):
        self.workspace = workspace
        self.terminal = terminal
        self.log = log

    def detect(self) -> list[tuple[str, str]]:
        files = self.workspace.list_files()
        names = set(files)
        found: list[tuple[str, str]] = []
        basenames = [f.rsplit("/", 1)[-1] for f in files]
        if any(re.match(r"(test_.*|.*_test)\.py$", b) for b in basenames) or "pytest.ini" in names or "conftest.py" in names:
            found.append(("pytest", "python -m pytest -q -p no:cacheprovider --rootdir ."))
        if "package.json" in names:
            try:
                scripts = json.loads(self.workspace.read_file("package.json") or "{}").get("scripts", {})
            except (json.JSONDecodeError, AttributeError):
                scripts = {}
            test_script = scripts.get("test", "")
            if test_script and "no test specified" not in test_script:
                runner = "pnpm" if "pnpm-lock.yaml" in names else "yarn" if "yarn.lock" in names else "npm"
                found.append((runner, f"{runner} test"))
        if "Cargo.toml" in names:
            found.append(("cargo", "cargo test"))
        if "go.mod" in names:
            found.append(("go", "go test ./..."))
        return found

    def run(self) -> TestReport:
        detected = self.detect()
        report = TestReport(passed=None, frameworks=[f for f, _ in detected])
        outputs: list[str] = []
        results: list[bool] = []
        for framework, command in detected:
            report.commands.append(command)
            try:
                result = self.terminal.run(command, origin="tester")
            except AILabError as exc:
                results.append(False)
                report.failures.append(f"{command}: could not run: {exc}")
                continue
            outputs.append(f"$ {command}\n{result.output}")
            if result.skipped:
                continue
            if framework == "pytest" and result.exit_code == PYTEST_NO_TESTS:
                continue
            results.append(result.ok)
            if not result.ok:
                report.failures.extend(self._failures(framework, result))
        if results:
            report.passed = all(results)
        report.output = "\n\n".join(outputs)[-8000:]
        report.checks = self.run_checks()
        if self.log:
            self.log.event("tests", "test_run", result=report.passed, commands=report.commands,
                           failures=report.failures[:20], checks=report.checks)
        return report

    def _failures(self, framework: str, result: CommandResult) -> list[str]:
        if result.timed_out:
            return [f"{result.command}: timed out"]
        if framework == "pytest":
            lines = [m.group(0) for m in FAILURE_LINE.finditer(result.output)]
            lines += [line.strip() for line in result.output.splitlines() if is_rtk_output_failure_line(line)]
            if lines:
                return lines[:30]
        tail = [line for line in result.output.splitlines() if line.strip()][-15:]
        return [f"{result.command} exited {result.exit_code}", *tail]

    def detect_checks(self) -> list[tuple[str, str]]:
        """Lint / typecheck tools that are installed AND configured (or conventional) for this project."""
        files = self.workspace.list_files()
        names = {f.rsplit("/", 1)[-1] for f in files}
        pyproject = self.workspace.read_file("pyproject.toml") or "" if "pyproject.toml" in names else ""
        checks: list[tuple[str, str]] = []
        has_py = any(f.endswith(".py") for f in files)
        has_ts = any(f.endswith((".ts", ".tsx")) for f in files)
        if has_py and find_tool("ruff"):
            checks.append(("lint:ruff", "ruff check . --output-format concise"))
        if has_py and find_tool("mypy") and ("mypy.ini" in names or "[tool.mypy]" in pyproject):
            checks.append(("typecheck:mypy", "mypy ."))
        if has_ts and "tsconfig.json" in names and shutil.which("tsc"):
            checks.append(("typecheck:tsc", "tsc --noEmit"))
        if shutil.which("eslint") and any(n.startswith(("eslint.config.", ".eslintrc")) for n in names):
            checks.append(("lint:eslint", "eslint ."))
        return checks

    def run_checks(self) -> list[dict]:
        results = []
        for name, command in self.detect_checks():
            try:
                result = self.terminal.run(command, origin="tester")
            except AILabError as exc:
                results.append({"name": name, "command": command, "passed": None, "output": str(exc)})
                continue
            results.append({"name": name, "command": command, "passed": None if result.skipped else result.ok,
                            "output": result.output[-3000:]})
        return results
