"""Command policy: ALLOW / DENY / ASK for every command before it runs.

Commands are executed without a shell, so chaining and redirection are refused
outright instead of being parsed. Deleting files is done through the workspace
DELETE directive, never through shell commands.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PureWindowsPath

from ..secret_guard import is_protected_path


class Action(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    ASK = "ask"


@dataclass(frozen=True)
class Decision:
    action: Action
    reason: str
    argv: tuple[str, ...] = ()


SHELL_META = re.compile(r"[;&|<>`\n\r]|\$\(|\$\{|%[A-Za-z_]+%")

DENY_PROGRAMS = {
    # privilege escalation / system administration
    "sudo", "su", "doas", "runas", "gsudo", "reg", "regedit", "bcdedit", "sc", "net", "netsh", "schtasks",
    "systemctl", "service", "launchctl", "shutdown", "reboot", "halt", "poweroff", "takeown", "icacls", "cacls",
    "chown", "setx", "wmic",
    # disks
    "mkfs", "fdisk", "diskpart", "format", "dd", "parted", "cipher",
    # destructive file operations (use the DELETE directive instead)
    "rm", "rmdir", "rd", "del", "erase", "remove-item", "shred", "mv", "move",
    # nested shells would bypass this policy
    "bash", "sh", "zsh", "fish", "cmd", "powershell", "pwsh", "wsl", "env", "xargs", "eval", "exec",
    # network scanning / remote access
    "nmap", "masscan", "nc", "ncat", "netcat", "telnet", "ssh", "scp", "sftp", "ftp",
}
NETWORK_PROGRAMS = {"curl", "wget", "invoke-webrequest", "iwr"}
ALLOW_PROGRAMS = {
    "python", "python3", "py", "pytest", "ruff", "mypy", "black", "isort", "pyright",
    "node", "tsc", "eslint", "prettier", "vitest", "jest",
    "npm", "pnpm", "yarn", "cargo", "go", "rustc", "gofmt", "dotnet", "mvn", "gradle", "java", "javac",
    "git", "ls", "dir", "cat", "type", "echo", "mkdir", "touch", "rg", "grep", "find", "tree",
}
INSTALL_SUBCOMMANDS = {"install", "i", "add", "ci", "get", "update", "upgrade", "fetch", "download"}
GIT_READONLY = {"status", "diff", "log", "show", "rev-parse", "ls-files", "blame", "shortlog", "describe"}
GIT_ALLOWED = GIT_READONLY | {"add", "commit", "init"}
GIT_DENIED = {"push", "reset", "clean", "filter-branch", "filter-repo", "reflog", "gc", "prune",
              "update-ref", "rebase", "remote", "config", "credential", "submodule"}
SENSITIVE_ARG = re.compile(r"(^|[\\/])(\.ssh|\.aws|\.gnupg|\.azure|\.kube|\.docker)([\\/]|$)|id_rsa|id_ed25519", re.I)


def split_command(command: str) -> list[str]:
    """Split without POSIX escape handling: backslashes are Windows path
    separators and must survive (posix=True turns `..\\..\\x` into `....x`)."""
    tokens = shlex.split(command, posix=False)
    return [t[1:-1] if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'" else t for t in tokens]


class CommandPolicy:
    def __init__(self, workspace_root: Path, *, network_enabled: bool = False, safe_mode: bool = False,
                 audit_network: bool = False):
        self.root = Path(workspace_root).resolve()
        self.network_enabled = network_enabled
        self.safe_mode = safe_mode
        # DEP_AUDIT_NETWORK: read-only vulnerability lookups, never dependency installation.
        self.audit_network = audit_network

    def evaluate(self, command: str) -> Decision:
        decision = self._evaluate(command)
        if self.safe_mode and decision.action == Action.ASK:
            return Decision(Action.DENY, f"safe mode: {decision.reason}", decision.argv)
        return decision

    def _evaluate(self, command: str) -> Decision:
        if not command or not command.strip():
            return Decision(Action.DENY, "empty command")
        if SHELL_META.search(command):
            return Decision(Action.DENY, "shell operators (; & | < > ` $() %VAR%) are not allowed; run one command at a time")
        try:
            argv = split_command(command)
        except ValueError as exc:
            return Decision(Action.DENY, f"cannot parse command: {exc}")
        if not argv:
            return Decision(Action.DENY, "empty command")
        args = tuple(argv)
        program = PureWindowsPath(argv[0]).name.lower()
        for suffix in (".exe", ".cmd", ".bat", ".ps1", ".com"):
            if program.endswith(suffix):
                program = program[: -len(suffix)]
        if "/" in argv[0] or "\\" in argv[0]:
            return Decision(Action.DENY, "programs must be invoked by name, not by path", args)

        if program in DENY_PROGRAMS:
            return Decision(Action.DENY, f"'{program}' is blocked by policy", args)
        if program == "chmod" and any(a in ("-R", "--recursive") for a in argv[1:]):
            return Decision(Action.DENY, "recursive chmod is blocked", args)

        path_problem = self._check_paths(argv[1:])
        if path_problem:
            return Decision(Action.DENY, path_problem, args)

        if program in NETWORK_PROGRAMS:
            return self._network(args, f"'{program}' accesses the network")
        if program == "pip-audit":
            if "--fix" in argv[1:]:
                return Decision(Action.ASK, "pip-audit --fix installs packages", args)
            return self._audit(args, "'pip-audit' queries a vulnerability database")
        if program == "git":
            return self._git(args)
        if program in ("pip", "pip3") or (program in ("python", "python3", "py") and argv[1:3] == ["-m", "pip"]):
            # pip may install into the global interpreter: always a human decision.
            return Decision(Action.ASK, "pip modifies Python environments", args)
        if program == "npx":
            return Decision(Action.ASK, "npx downloads and executes packages", args)
        if program in ("npm", "pnpm", "yarn", "cargo", "go") and len(argv) > 1:
            sub = argv[1].lower()
            if any(a in ("-g", "--global") for a in argv[2:]) or sub == "link":
                return Decision(Action.DENY, "global installs modify the system outside the workspace", args)
            if sub in ("publish", "login", "adduser", "logout", "token", "owner", "unpublish", "deprecate"):
                return Decision(Action.DENY, f"'{program} {sub}' affects remote registries", args)
            if sub == "audit" and program in ("npm", "pnpm", "yarn"):
                if "fix" in [a.lower() for a in argv[2:]]:  # `npm audit fix` installs/updates packages
                    return self._network(args, f"'{program} audit fix' changes dependencies")
                return self._audit(args, f"'{program} audit' queries a vulnerability database")
            if sub in INSTALL_SUBCOMMANDS or (program == "yarn" and len(argv) == 1):
                return self._network(args, f"'{program} {sub}' downloads dependencies")
        if program in ALLOW_PROGRAMS:
            return Decision(Action.ALLOW, "allowed program", args)
        return Decision(Action.ASK, f"'{program}' is not in the allow list", args)

    def _network(self, args: tuple[str, ...], reason: str) -> Decision:
        if self.network_enabled:
            return Decision(Action.ALLOW, f"{reason} (NETWORK_ENABLED=true)", args)
        return Decision(Action.ASK, f"{reason} and NETWORK_ENABLED=false", args)

    def _audit(self, args: tuple[str, ...], reason: str) -> Decision:
        if self.audit_network or self.network_enabled:
            flag = "DEP_AUDIT_NETWORK" if self.audit_network else "NETWORK_ENABLED"
            return Decision(Action.ALLOW, f"{reason} ({flag}=true)", args)
        return Decision(Action.ASK, f"{reason} and DEP_AUDIT_NETWORK=false", args)

    def _git(self, args: tuple[str, ...]) -> Decision:
        sub = args[1].lower() if len(args) > 1 else ""
        if sub in GIT_DENIED or any(a in ("--force", "-f", "--hard", "--force-with-lease") for a in args[2:]):
            return Decision(Action.DENY, f"'git {sub}' is not allowed for agents (history must never be destroyed)", args)
        if sub in GIT_ALLOWED:
            return Decision(Action.ALLOW, "allowed git subcommand", args)
        return Decision(Action.ASK, f"'git {sub}' requires confirmation", args)

    def _check_paths(self, args: list[str]) -> str | None:
        for arg in args:
            value = arg.split("=", 1)[1] if arg.startswith("-") and "=" in arg else arg
            if not value or value.startswith("-"):
                continue
            if SENSITIVE_ARG.search(value):
                return f"access to credential locations is blocked: {value}"
            if is_protected_path(value):
                return f"access to secret files is blocked: {value}"
            win = PureWindowsPath(value)
            if value.startswith(("/", "\\", "~")) or win.drive:
                return f"absolute paths outside the workspace are not allowed: {value}"
            if ".." in value.replace("\\", "/").split("/"):
                resolved = (self.root / value).resolve()
                if not resolved.is_relative_to(self.root):
                    return f"path escapes the workspace: {value}"
        return None
