"""RTK integration: compress command output before it reaches a model's context.

Agent -> TerminalExecutor -> (RTK) -> process. RTK is asked for its own rewrite
of a command (`rtk rewrite`), and the rewrite is accepted only if it keeps the
original arguments intact - RTK may swap the entry point (`python -m pytest` ->
`rtk pytest`) but can never add, drop or change what the policy approved.
Unsupported commands, a missing binary or any RTK error fall back to normal
execution unless RTK_REQUIRED=true.
"""

from __future__ import annotations

import shutil
import subprocess

from ..errors import ConfigurationError

# RTK subcommands that are pure output filters around the same tool.
FILTER_SUBCOMMANDS = {
    "git", "pytest", "cargo", "go", "ruff", "mypy", "npm", "pnpm", "tsc", "jest", "vitest", "lint", "prettier",
    "ls", "tree", "grep", "rg", "find", "pip", "uv", "dotnet", "mvn", "gradlew", "next", "prisma", "playwright",
    "deno", "bun", "wc",
}


class RtkOptimizer:
    def __init__(self, enabled: bool = True, required: bool = False, command: str = "rtk"):
        self.executable = shutil.which(command) if enabled else None
        self.enabled = enabled and self.executable is not None
        if required and not self.enabled:
            raise ConfigurationError("RTK_REQUIRED=true but RTK is disabled or not installed (https://github.com/rtk-ai/rtk)")
        self._cache: dict[tuple[str, ...], list[str] | None] = {}

    @property
    def status(self) -> str:
        return f"enabled ({self.executable})" if self.enabled else "disabled"

    def wrap(self, argv: list[str]) -> list[str] | None:
        """RTK argv for this command, or None to run it unchanged."""
        if not self.enabled or not argv:
            return None
        key = tuple(argv)
        if key not in self._cache:
            self._cache[key] = self._rewrite(argv)
        return self._cache[key]

    def _rewrite(self, argv: list[str]) -> list[str] | None:
        try:
            proc = subprocess.run([self.executable, "rewrite", subprocess.list2cmdline(argv)], capture_output=True,
                                  text=True, encoding="utf-8", errors="replace", timeout=10,
                                  stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            return None
        rewritten = proc.stdout.strip().split()
        if len(rewritten) < 2 or rewritten[0] != "rtk" or rewritten[1] not in FILTER_SUBCOMMANDS:
            return None
        # The filter must wrap the same tool (`git` for git, `pytest` for `python -m pytest`).
        if rewritten[1] not in (a.lower().removesuffix(".exe") for a in argv[:3]):
            return None
        tail = rewritten[2:]
        # The arguments after the RTK subcommand must be exactly a suffix of the original argv.
        if tail and argv[-len(tail):] != tail:
            return None
        if len(tail) < len(argv) - 3:  # at most the entry point (e.g. `python -m pytest`) may be replaced
            return None
        return [self.executable, *rewritten[1:]]


def is_rtk_output_failure_line(line: str) -> bool:
    """RTK's pytest failure lines look like `1. [FAIL] test_name`."""
    stripped = line.strip()
    return "[FAIL]" in stripped and stripped.split(".", 1)[0].isdigit()
