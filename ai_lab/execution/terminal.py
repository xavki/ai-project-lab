"""TerminalExecutor: policy check -> (optional confirmation) -> sandboxed process.

With RTK enabled, approved commands run through `rtk` so their output reaches
the models compressed. The policy always judges the original command.
"""

from __future__ import annotations

import os
import signal
import subprocess
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass

from ..errors import ExecutionError, PolicyDenied
from ..integrations.rtk import RtkOptimizer
from ..observability import EventLog
from ..secret_guard import Redactor
from .command_policy import Action, CommandPolicy
from .sandbox import Sandbox
from .workspace import Workspace

MAX_OUTPUT_CHARS = 20000
# raw (machine-readable, e.g. audit JSON) output: clipping it in the middle would corrupt the data.
RAW_OUTPUT_CHARS = 5_000_000


@dataclass
class CommandResult:
    command: str
    exit_code: int | None
    output: str
    duration: float = 0.0
    timed_out: bool = False
    skipped: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out

    def to_dict(self) -> dict:
        return asdict(self)


def _kill_tree(proc: subprocess.Popen) -> None:
    """Kill the process and every child it started (npm -> cmd -> node ...)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, timeout=30,
                           stdin=subprocess.DEVNULL)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired, ProcessLookupError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def run_process_tree(argv: list[str], cwd, env: dict, timeout: float) -> tuple[int | None, str, bool]:
    """Run a command; on timeout kill its WHOLE process tree.

    `subprocess.run(timeout=...)` only kills the direct child. On Windows,
    grandchildren (e.g. node started by npm.cmd) keep the output pipes open and
    the call then blocks forever. Returns (exit_code or None, output, timed_out).
    """
    extra = ({"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt"
             else {"start_new_session": True})
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", **extra)
    try:
        out, _ = proc.communicate(timeout=timeout)
        return proc.returncode, out or "", False
    except subprocess.TimeoutExpired:
        _kill_tree(proc)
        try:
            out, _ = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:  # a handle is still held somewhere: give up on the output
            for stream in (proc.stdout,):
                try:
                    stream.close()
                except OSError:
                    pass
            out = ""
        return None, out or "", True


def _clip_output(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    head = limit // 4
    return text[:head] + f"\n... [{len(text) - limit} chars omitted] ...\n" + text[-(limit - head):]


class TerminalExecutor:
    def __init__(self, workspace: Workspace, policy: CommandPolicy, sandbox: Sandbox, *,
                 log: EventLog | None = None, redactor: Redactor | None = None, mode: str = "interactive",
                 timeout: int = 300, confirm: Callable[[str], bool] | None = None,
                 rtk: RtkOptimizer | None = None):
        self.workspace = workspace
        self.policy = policy
        self.sandbox = sandbox
        self.log = log
        self.redact = redactor or Redactor()
        self.mode = mode
        self.timeout = timeout
        self.confirm = confirm
        self.rtk = rtk

    def run(self, command: str, *, timeout: int | None = None, origin: str = "agent",
            raw: bool = False) -> CommandResult:
        """`raw=True` is for machine-readable output such as audit JSON: no RTK, and no mid-output clipping
        (only a much larger safety cap - a parser then fails on the cut data instead of misreading it)."""
        decision = self.policy.evaluate(command)
        if decision.action == Action.ASK:
            approved = self.mode == "interactive" and self.confirm is not None and \
                self.confirm(f"Command needs approval ({decision.reason}):\n    {command}\nRun it?")
            self._log("command_ask", command, result="approved" if approved else "rejected", reason=decision.reason)
            if not approved:
                raise PolicyDenied(f"not approved: {decision.reason}")
        elif decision.action == Action.DENY:
            self._log("command_denied", command, result="denied", reason=decision.reason, origin=origin)
            raise PolicyDenied(decision.reason)

        if self.mode == "dry-run":
            self._log("command_skipped", command, result="dry-run")
            return CommandResult(command, None, "(dry-run: not executed)", skipped=True)

        argv = list(decision.argv)
        # RTK runs on the host; inside a container the command runs as-is.
        wrapped = self.rtk.wrap(argv) if self.rtk and self.sandbox.supports_rtk and not raw else None
        if wrapped:
            argv = wrapped
        argv, cwd, env = self.sandbox.prepare(argv, self.workspace.root, resolved=bool(wrapped))

        start = time.monotonic()
        try:
            exit_code, output, timed_out = run_process_tree(argv, cwd, env, timeout or self.timeout)
        except OSError as exc:
            raise ExecutionError(f"cannot start {argv[0]}: {exc}") from exc
        result = CommandResult(command, exit_code, "", time.monotonic() - start, timed_out=timed_out)
        if timed_out:
            self.sandbox.after_timeout()
            output += (f"\n[AI Project Lab] killed after {timeout or self.timeout}s: the command did not finish. "
                       "Something keeps running (a watcher, server, open handle or pending timer).")
        result.output = _clip_output(self.redact(output.strip()), RAW_OUTPUT_CHARS if raw else MAX_OUTPUT_CHARS)
        self._log("command_run", command, result=result.exit_code, duration=result.duration,
                  timed_out=result.timed_out or None, origin=origin, rtk=bool(wrapped) or None,
                  output=result.output)
        return result

    def _log(self, action: str, command: str, **fields) -> None:
        if self.log:
            self.log.event("commands", action, command=command, **fields)
