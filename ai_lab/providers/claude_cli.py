"""Claude through the official Claude Code CLI (`claude -p`).

Uses the subscription the CLI is logged into (e.g. Claude Pro) - no API key.
This is deliberately separate from the Anthropic API: the core depends on
neither. The CLI runs with ALL of its tools disabled, so it only returns text;
every file change or command still goes through AI Project Lab's own policy.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from ..errors import ProviderAuthError, ProviderError, ProviderUnavailableError, RateLimitError
from .base import AIProvider, Message, ProviderResponse, render_transcript

_LIMIT_MARKERS = ("usage limit", "rate limit", "limit reached", "limit will reset", "quota")
_AUTH_MARKERS = ("not logged in", "please run /login", "invalid api key", "authentication")


class ClaudeCLIProvider(AIProvider):
    name = "claude_cli"

    def __init__(self, command: str = "claude", timeout: float = 900, use_api_key: bool = False):
        self.command = command
        self.timeout = timeout
        # If ANTHROPIC_API_KEY is in the environment the CLI bills the API instead of
        # the subscription. By default we strip it so usage stays on the plan.
        self.use_api_key = use_api_key

    def _executable(self) -> str:
        exe = shutil.which(self.command)
        if not exe:
            raise ProviderUnavailableError(f"claude_cli: '{self.command}' not found in PATH", self.name)
        return exe

    def _env(self) -> dict[str, str]:
        env = dict(os.environ)
        if not self.use_api_key:
            env.pop("ANTHROPIC_API_KEY", None)
            env.pop("ANTHROPIC_AUTH_TOKEN", None)
        return env

    async def generate(self, messages: list[Message], model: str | None = None,
                       system: str | None = None, tools: list[dict] | None = None,
                       json_mode: bool = False) -> ProviderResponse:
        exe = self._executable()
        prompt = render_transcript(messages)
        if json_mode:
            prompt += "\n\nRespond with a single JSON object only."
        start = time.monotonic()
        # Empty temp dir as cwd: no project CLAUDE.md is picked up, nothing to touch.
        with tempfile.TemporaryDirectory(prefix="ai-lab-claude-") as tmp:
            args = [exe, "-p", "--output-format", "json", "--tools", "",
                    "--no-session-persistence", "--strict-mcp-config"]
            if system:
                # Passed as a file: long multi-line prompts break Windows .cmd shims.
                system_file = Path(tmp) / "system.md"
                system_file.write_text(system, encoding="utf-8")
                args += ["--system-prompt-file", str(system_file)]
            if model:
                args += ["--model", model]
            try:
                proc = await asyncio.to_thread(
                    subprocess.run, args, input=prompt, capture_output=True, text=True,
                    encoding="utf-8", errors="replace", timeout=self.timeout, cwd=tmp, env=self._env())
            except subprocess.TimeoutExpired:
                raise ProviderError(f"claude_cli: timed out after {self.timeout}s", self.name) from None
            except OSError as exc:
                raise ProviderUnavailableError(f"claude_cli: cannot start: {exc}", self.name) from None
        return self._parse(proc, model, time.monotonic() - start)

    def _parse(self, proc: subprocess.CompletedProcess, model: str | None, duration: float) -> ProviderResponse:
        data = None
        try:
            data = json.loads(proc.stdout.strip().splitlines()[-1]) if proc.stdout.strip() else None
        except (json.JSONDecodeError, IndexError):
            data = None
        text = data.get("result", "") if isinstance(data, dict) else ""
        is_error = proc.returncode != 0 or not isinstance(data, dict) or bool(data.get("is_error"))
        if is_error:
            detail = (text or proc.stderr or proc.stdout or "").strip()[:500]
            lowered = detail.lower()
            if any(m in lowered for m in _LIMIT_MARKERS):
                raise RateLimitError(f"claude_cli: usage limit: {detail}", self.name)
            if any(m in lowered for m in _AUTH_MARKERS):
                raise ProviderAuthError(f"claude_cli: not authenticated: {detail}", self.name)
            raise ProviderError(f"claude_cli: exit {proc.returncode}: {detail}", self.name)
        usage = data.get("usage") or {}
        return ProviderResponse(text, self.name, model or "default", duration, usage)

    async def health(self) -> str:
        exe = self._executable()
        proc = await asyncio.to_thread(subprocess.run, [exe, "--version"], capture_output=True,
                                       text=True, timeout=60)
        return f"installed ({proc.stdout.strip() or 'unknown version'})"
