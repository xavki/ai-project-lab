"""Benchmark B3 harness: Free-Cloud-First (Groq Developer + Gemini Free Reviewer) + Claude CLI fallback.

Runs the 12 pre-registered runs of docs/benchmarks/b3/PROTOCOL.md in the order of SCHEDULE.json.

Guarantees (each one has a test in tests/test_b3_harness.py):
- hidden tests are never in a workspace a model works on, never in a prompt, and never decide escalation:
  scoring copies the produced files into a separate directory together with the ORIGINAL visible and hidden
  tests (a model cannot change the tests it is judged by);
- CONTROL and the TREATMENT fallback get the same prompt (goal.md) and a fresh copy of the same initial
  workspace; nothing from the Free Team reaches Claude;
- the Free Team result is scored offline (hidden tests included) BEFORE the fallback, and only the visible
  result decides escalation;
- Claude CLI is invoked at most 12 times in the whole campaign (counted from the ledger across restarts);
- the Gemini reviewer uses only GEMINI_FREE_API_KEY (sent in a header, never in a URL), and refuses to run
  if it is the same credential as GEMINI_API_KEY / GOOGLE_API_KEY. No code path reads the paid key otherwise.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
BENCH_DIR = ROOT / "docs" / "benchmarks" / "b3"
TASKS_DIR = BENCH_DIR / "tasks"
SCHEDULE_FILE = BENCH_DIR / "SCHEDULE.json"
LEDGER_FILE = BENCH_DIR / "ledger.jsonl"
CLAUDE_RESERVATIONS = BENCH_DIR / "claude_invocations.jsonl"  # written BEFORE each invocation (hard cap)
RUNS_DIR = BENCH_DIR / "runs"
ENV_FILE = ROOT / ".env"
# Everything the result depends on; the campaign refuses to run if any of it differs from the commit it records.
FROZEN_PATHS = ("docs/benchmarks/b3/PROTOCOL.md", "docs/benchmarks/b3/SCHEDULE.json", "docs/benchmarks/b3/tasks",
                "scripts/b3_harness.py", "scripts/b3_analyze.py",
                "ai_lab", "docker")  # the scorer's dependencies: security scanner, Docker sandbox and its image
CAMPAIGN_FILE = BENCH_DIR / "campaign.json"  # freeze identity, written before the first provider call

# ---------------------------------------------------------------- frozen configuration
GROQ_MODEL = "qwen/qwen3.8-27b"          # Amendment A1 (was qwen-2.5-coder-32b, removed by Groq)
GEMINI_FREE_MODEL = "gemini-3.8-flash"
CLAUDE_MODEL = "claude-opus-5-5"
# Claude CLI by explicit path and version. `claude` on PATH is ambiguous on this machine: CreateProcess finds an
# older ~/.local/bin/claude.exe (2.1.140) that rejects the frozen options (attempt 1 failed that way).
CLAUDE_VERSION = "2.1.283"
CLAUDE_EXE = Path(os.environ.get("APPDATA", "")) / "npm" / "node_modules" / "@anthropic-ai" / "claude-code" / "bin" \
    / "claude.exe"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_FREE_MODEL}:generateContent"
MAX_CLAUDE_CALLS = 12
MAX_OUTPUT_TOKENS = 8192
PROVIDER_TIMEOUT_S = 180
PROVIDER_RETRY_WAIT_S = 60               # one retry of a failed provider call, same model
CLAUDE_TIMEOUT_S = 900
PYTEST_TIMEOUT_S = 120
VISIBLE_TEST = "test_visible.py"
HIDDEN_TEST = "test_hidden.py"
TARGET_FILES = {"T1": "store.py", "T2": "aggregator.py", "T3": "auth.py", "T4": "migration.py",
                "T5": "pricing.py", "T6": "lock.py"}
# Claude reads and edits files inside its workspace only and executes nothing: any command (even pytest) could run
# code that reads the repository's hidden tests. Anything that would need a permission prompt - commands, reads
# outside the workspace, web access - is denied by --permission-prompts none. Like the Free Team, it runs no code.
CLAUDE_ARGS = ["--model", CLAUDE_MODEL, "--permission-mode", "acceptEdits", "--permission-prompts", "none",
               "--output-format", "json"]
# Model-written code is only executed by the scorer, inside the Docker sandbox (no network, only the scoring
# directory mounted, no host environment). "process" exists for the harness's own tests.
SCORING_BACKEND = "docker"
DOCKER_DESKTOP_EXE = Path(r"C:\Program Files\Docker\Docker\resources\bin\docker.exe")

DEVELOPER_SYSTEM = (
    "You are an expert Python developer. Fix the bug described in the prompt. "
    "Return ONLY the complete updated content of the target file named in the prompt, "
    "in a single ```python code block, without explanations."
)
REVIEWER_INSTRUCTION = (
    "You are an expert Code Reviewer. You are given a bug specification, workspace code, and a proposed Patch A. "
    "Review Patch A for bugs, syntax errors, and edge cases. Return the final corrected Python code for the file: "
    "the complete content of the target file in a single ```python code block, without explanations."
)
PAID_GEMINI_VARS = ("GEMINI_API_KEY", "GOOGLE_API_KEY")


class ProviderFailure(Exception):
    """A provider call that failed twice (infrastructure, not model quality)."""


class HardCapReached(RuntimeError):
    pass


# ---------------------------------------------------------------- credentials
def load_env(path: Path = ENV_FILE) -> dict[str, tuple[str, str]]:
    """{name: (value, source)}. The project .env is authoritative; the OS environment fills what it lacks.
    Surrounding quotes are removed (KEY="value" is the value, not the quotes)."""
    values: dict[str, tuple[str, str]] = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip().removeprefix("export ").strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
                value = value[1:-1]
            values[key] = (value, ".env")
    for key, value in os.environ.items():
        if key not in values and value:
            values[key] = (value, "environment")
    return values


@dataclass
class Credentials:
    groq: str
    gemini_free: str
    sources: dict[str, str] = field(default_factory=dict)

    def secrets(self) -> list[str]:
        return [s for s in (self.groq, self.gemini_free) if s]


def credentials(env: dict[str, tuple[str, str]] | None = None) -> Credentials:
    env = load_env() if env is None else env
    groq, groq_src = env.get("GROQ_API_KEY", ("", "absent"))
    free, free_src = env.get("GEMINI_FREE_API_KEY", ("", "absent"))
    for paid_var in PAID_GEMINI_VARS:  # read ONLY to refuse a free key that is really the paid one
        if free and env.get(paid_var, ("", ""))[0] == free:
            raise RuntimeError(f"GEMINI_FREE_API_KEY is the same credential as {paid_var}: refusing to run "
                               "(Gemini Paid must receive 0 calls)")
    return Credentials(groq, free, {"GROQ_API_KEY": groq_src, "GEMINI_FREE_API_KEY": free_src})


def fingerprint(secret: str) -> str:
    return f"{secret[:4]}...{secret[-4:]} (len {len(secret)})" if secret else "absent"


def redact(text: str, secrets: list[str]) -> str:
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return text


# ---------------------------------------------------------------- providers
@dataclass
class Reply:
    text: str
    input_tokens: int
    output_tokens: int
    finish: str
    latency_s: float
    model: str


def _post_json(url: str, headers: dict[str, str], payload: dict, timeout: float) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode("utf-8"), method="POST",
                                 headers={**headers, "Content-Type": "application/json",
                                          "User-Agent": "AI-Project-Lab/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _describe(exc: BaseException) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, TimeoutError):
        return "timeout"
    return type(exc).__name__


def with_one_retry(label: str, fn, attempts: list[dict], *, sleep=None) -> Reply:
    """Call fn(); on an infrastructure error wait PROVIDER_RETRY_WAIT_S and call it once more (same model)."""
    for attempt in (1, 2):
        start = time.time()
        try:
            reply = fn()
        except (urllib.error.URLError, TimeoutError, OSError, KeyError, IndexError, TypeError, ValueError) as exc:
            attempts.append({"provider": label, "attempt": attempt, "ok": False, "error": _describe(exc),
                             "latency_s": round(time.time() - start, 2)})
            if attempt == 1:
                (sleep or time.sleep)(PROVIDER_RETRY_WAIT_S)
                continue
            raise ProviderFailure(f"{label}: {_describe(exc)}") from None
        attempts.append({"provider": label, "attempt": attempt, "ok": True, "finish": reply.finish,
                         "latency_s": reply.latency_s})
        return reply
    raise ProviderFailure(label)  # unreachable


def call_groq(creds: Credentials, user_prompt: str) -> Reply:
    start = time.time()
    data = _post_json(GROQ_URL, {"Authorization": f"Bearer {creds.groq}"}, {
        "model": GROQ_MODEL,
        "messages": [{"role": "system", "content": DEVELOPER_SYSTEM}, {"role": "user", "content": user_prompt}],
        "temperature": 0.2, "max_tokens": MAX_OUTPUT_TOKENS,
    }, PROVIDER_TIMEOUT_S)
    choice = data["choices"][0]  # IndexError / KeyError on a malformed reply -> handled as a provider failure
    usage = data.get("usage") or {}
    return Reply(choice["message"].get("content") or "", int(usage.get("prompt_tokens", 0)),
                 int(usage.get("completion_tokens", 0)), str(choice.get("finish_reason")),
                 round(time.time() - start, 2), str(data.get("model", GROQ_MODEL)))


def call_gemini_free(creds: Credentials, prompt: str) -> Reply:
    if not creds.gemini_free:
        raise RuntimeError("GEMINI_FREE_API_KEY is missing")
    start = time.time()
    data = _post_json(GEMINI_URL, {"x-goog-api-key": creds.gemini_free}, {
        "contents": [{"parts": [{"text": f"{REVIEWER_INSTRUCTION}\n\n{prompt}"}]}],
        "generationConfig": {"maxOutputTokens": MAX_OUTPUT_TOKENS, "temperature": 0.1},
    }, PROVIDER_TIMEOUT_S)
    candidate = (data.get("candidates") or [{}])[0]
    text = "".join(p.get("text", "") for p in (candidate.get("content") or {}).get("parts", [])
                   if not p.get("thought"))
    usage = data.get("usageMetadata") or {}
    return Reply(text, int(usage.get("promptTokenCount", 0)), int(usage.get("candidatesTokenCount", 0)),
                 str(candidate.get("finishReason")), round(time.time() - start, 2),
                 str(data.get("modelVersion", GEMINI_FREE_MODEL)))


# ---------------------------------------------------------------- code handling
def strip_reasoning(text: str) -> str:
    """Drop <think>...</think> blocks (an unclosed one hides everything after it)."""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    return text.split("<think>", 1)[0]


def extract_python_code(llm_output: str) -> str:
    """The first fenced code block, or the whole text when there is none."""
    text = strip_reasoning(llm_output)
    match = re.search(r"```(?:python|py)?[ \t]*\r?\n(.*?)```", text, re.DOTALL)
    return (match.group(1) if match else text).strip() + "\n"


def workspace_listing(ws: Path) -> str:
    parts = []
    for path in sorted(p for p in ws.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(ws).as_posix()
        parts.append(f"### FILE: {rel}\n```python\n{path.read_text(encoding='utf-8')}\n```")
    return "\n\n".join(parts)


def developer_prompt(goal: str, ws: Path, target: str) -> str:
    return (f"{goal}\n\nWorkspace files:\n\n{workspace_listing(ws)}\n\n"
            f"Target file: `{target}`. Return its complete new content in a single ```python code block.")


def reviewer_prompt(goal: str, ws: Path, target: str, patch_a: str) -> str:
    return (f"Goal:\n{goal}\n\nWorkspace files (before the patch):\n\n{workspace_listing(ws)}\n\n"
            f"Target file: `{target}`.\n\nDeveloper Code Patch A (complete proposed `{target}`):\n"
            f"```python\n{patch_a}```")


# ---------------------------------------------------------------- workspaces and scoring
def fresh_workspace(task_id: str, parent: Path, name: str) -> Path:
    """A copy of the task's initial project ONLY (never hidden/, reference/ or naive/)."""
    ws = parent / name
    shutil.copytree(TASKS_DIR / task_id / "project", ws)
    return ws


def workspace_digest(ws: Path) -> str:
    digest = hashlib.sha256()
    for path in sorted(p for p in ws.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        digest.update(path.relative_to(ws).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def _is_test_file(rel: Path) -> bool:
    name = rel.name
    return name.startswith("test_") or name.endswith("_test.py") or name in ("conftest.py", "pytest.ini")


def docker_exe() -> str | None:
    return shutil.which("docker") or (str(DOCKER_DESKTOP_EXE) if DOCKER_DESKTOP_EXE.is_file() else None)


def run_pytest(cwd: Path, test_file: str) -> dict[str, Any]:
    from ai_lab.execution.sandbox import DEFAULT_IMAGE, DockerSandbox, Sandbox

    argv = ["python", "-m", "pytest", test_file, "-q", "-p", "no:cacheprovider"]
    sandbox: Sandbox = (DockerSandbox(DEFAULT_IMAGE, docker=docker_exe() or "docker", network=False)
                        if SCORING_BACKEND == "docker" else Sandbox())
    argv, cwd, env = sandbox.prepare(argv, cwd)  # host environment scrubbed of every key and token either way
    try:
        proc = subprocess.run(argv, cwd=cwd, env=env, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=PYTEST_TIMEOUT_S, check=False)
    except subprocess.TimeoutExpired:
        sandbox.after_timeout()
        return {"passed": False, "n_passed": 0, "n_failed": 0, "n_errors": 0, "timed_out": True, "ratio": 0.0}
    out = proc.stdout + proc.stderr
    counts = {kind: int(m.group(1)) if (m := re.search(rf"(\d+) {kind}", out)) else 0
              for kind in ("passed", "failed", "error")}
    total = counts["passed"] + counts["failed"] + counts["error"]
    return {"passed": proc.returncode == 0, "n_passed": counts["passed"], "n_failed": counts["failed"],
            "n_errors": counts["error"], "timed_out": False,
            "ratio": counts["passed"] / total if total else 0.0}


def _copy_production(ws: Path, dest: Path) -> None:
    for path in ws.rglob("*"):
        rel = path.relative_to(ws)
        if path.is_file() and "__pycache__" not in rel.parts and ".pytest_cache" not in rel.parts \
                and not _is_test_file(rel):
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dest / rel)


def _scored(ws: Path, test_source: Path) -> dict[str, Any]:
    """A pristine directory per test file: code run by one suite cannot tamper with the other's test file."""
    with tempfile.TemporaryDirectory(prefix="b3-score-") as tmp:
        scoring = Path(tmp)
        _copy_production(ws, scoring)
        shutil.copy2(test_source, scoring / test_source.name)
        return run_pytest(scoring, test_source.name)


def score(ws: Path, task_id: str) -> dict[str, Any]:
    """Score a workspace in isolation: its production files + the task's ORIGINAL visible and hidden tests."""
    from ai_lab.execution import Workspace
    from ai_lab.security import SecurityScanner, blocking

    with tempfile.TemporaryDirectory(prefix="b3-scan-") as tmp:
        scan = Path(tmp)
        _copy_production(ws, scan)
        production = sorted(p.relative_to(scan).as_posix() for p in scan.rglob("*.py"))
        findings = blocking(SecurityScanner(Workspace(scan)).scan(production))
    visible = _scored(ws, TASKS_DIR / task_id / "project" / VISIBLE_TEST)
    hidden = _scored(ws, TASKS_DIR / task_id / "hidden" / HIDDEN_TEST)
    return {"visible_pass": visible["passed"], "hidden_full_pass": hidden["passed"],
            "hidden_test_pass_rate": hidden["ratio"], "visible": visible, "hidden": hidden,
            "security_blocking_findings": len(findings),
            "security_rules": sorted({f.rule for f in findings}) if findings else []}


def visible_gate(result: dict[str, Any]) -> bool:
    """The ONLY input to the escalation decision: the visible tests. Hidden results never reach it."""
    return bool(result["visible_pass"])


def save_artifacts(run_id: str, files: dict[str, str], secrets: list[str]) -> None:
    folder = RUNS_DIR / run_id
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (folder / name).write_text(redact(text, secrets), encoding="utf-8")


def production_snapshot(ws: Path) -> str:
    return "\n\n".join(f"### {p.relative_to(ws).as_posix()}\n{p.read_text(encoding='utf-8', errors='replace')}"
                       for p in sorted(ws.rglob("*.py"))
                       if "__pycache__" not in p.parts and not _is_test_file(p.relative_to(ws)))


# ---------------------------------------------------------------- Claude CLI
class ClaudeBudget:
    """Hard cap over the whole campaign. With a file, each invocation is reserved durably BEFORE Claude starts,
    so an interrupted run still counts after a restart."""

    def __init__(self, used: int = 0, cap: int = MAX_CLAUDE_CALLS, path: Path | None = None):
        self.path, self.cap = path, cap
        self.used = max(used, self._recorded())

    def _recorded(self) -> int:
        if self.path is None or not self.path.exists():
            return 0
        return sum(1 for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip())

    def take(self, label: str = "") -> None:
        self.used = max(self.used, self._recorded())
        if self.used >= self.cap:
            raise HardCapReached(f"HARD CAP REACHED: {self.cap} Claude CLI invocations already used")
        if self.path is not None:
            with open(self.path, "a", encoding="utf-8") as f:
                f.write(json.dumps({"label": label, "at": time.time()}) + "\n")
                f.flush()
                os.fsync(f.fileno())
        self.used += 1


def run_claude(cwd: Path, goal: str) -> dict[str, Any]:
    env = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}  # subscription, not API billing
    start = time.time()
    try:
        proc = subprocess.run([str(CLAUDE_EXE), "-p", goal, *CLAUDE_ARGS], cwd=cwd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=CLAUDE_TIMEOUT_S, env=env, check=False)
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": "timeout", "elapsed_s": round(time.time() - start, 2)}
    except OSError as exc:
        return {"ok": False, "error": type(exc).__name__, "elapsed_s": round(time.time() - start, 2)}
    info: dict[str, Any] = {"ok": proc.returncode == 0, "returncode": proc.returncode,
                            "elapsed_s": round(time.time() - start, 2)}
    try:
        data = json.loads(proc.stdout)
        info.update({"is_error": data.get("is_error"), "num_turns": data.get("num_turns"),
                     "total_cost_usd": data.get("total_cost_usd"), "usage": data.get("usage"),
                     "models": sorted((data.get("modelUsage") or {}).keys())})
        info["ok"] = info["ok"] and not data.get("is_error")
    except (json.JSONDecodeError, AttributeError):
        info["stdout_tail"] = proc.stdout[-300:]
    return info


# ---------------------------------------------------------------- runs
def frozen_commit() -> str:
    """HEAD, provided the frozen files have no uncommitted change (otherwise the run would not be reproducible)."""
    dirty = subprocess.run(["git", "status", "--porcelain", "--", *FROZEN_PATHS], cwd=ROOT, capture_output=True,
                           text=True, check=True).stdout.strip()
    if dirty:
        raise RuntimeError(f"frozen B3 files have uncommitted changes: {' | '.join(dirty.splitlines())}")
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                          check=True).stdout.strip()


FREEZE_COMMIT = ""  # set by main() before the first run


def frozen_digest() -> str:
    """sha256 over the content of every tracked file under FROZEN_PATHS."""
    files = subprocess.run(["git", "ls-files", "-z", "--", *FROZEN_PATHS], cwd=ROOT, capture_output=True,
                           text=True, check=True).stdout.split("\0")
    digest = hashlib.sha256()
    for rel in sorted(f for f in files if f):
        digest.update(rel.encode() + b"\0" + (ROOT / rel).read_bytes() + b"\0")
    return digest.hexdigest()


def docker_image_id() -> str:
    from ai_lab.execution.sandbox import DEFAULT_IMAGE
    exe = docker_exe()
    if not exe:
        raise RuntimeError("Docker is required for scoring and was not found")
    proc = subprocess.run([exe, "image", "inspect", "--format", "{{.Id}}", DEFAULT_IMAGE], capture_output=True,
                          text=True, timeout=60, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"the scoring image {DEFAULT_IMAGE} is not available (is Docker Desktop running? "
                           "`python -m ai_lab sandbox build`)")
    return proc.stdout.strip()


def campaign_identity() -> dict[str, str]:
    """Freeze identity of the campaign. The first start records it; every restart must match it exactly, so results
    produced under different tasks, rules, scorer or image are never mixed."""
    identity = {"freeze_commit": frozen_commit(), "frozen_sha256": frozen_digest(), "docker_image_id": docker_image_id()}
    if CAMPAIGN_FILE.exists():
        stored = json.loads(CAMPAIGN_FILE.read_text(encoding="utf-8"))
        changed = [k for k in ("frozen_sha256", "docker_image_id") if stored.get(k) != identity[k]]
        if changed:
            raise RuntimeError(f"the campaign was started under another freeze ({', '.join(changed)} differ)")
        return stored
    if LEDGER_FILE.exists() or CLAUDE_RESERVATIONS.exists():
        raise RuntimeError("ledger or Claude reservations exist without campaign.json: refusing to guess the freeze")
    CAMPAIGN_FILE.write_text(json.dumps({**identity, "recorded_at": time.time()}, indent=2) + "\n", encoding="utf-8")
    return identity


def _base(run: dict, started: float) -> dict[str, Any]:
    return {"run_id": run["run_id"], "task_id": run["task_id"], "arm": run["arm"],
            "started_at": started, "freeze_commit": FREEZE_COMMIT, "harness": {"groq_model": GROQ_MODEL, "gemini_free_model": GEMINI_FREE_MODEL,
                                               "claude_model": CLAUDE_MODEL}}


def run_control(run: dict, budget: ClaudeBudget, secrets: list[str]) -> dict[str, Any]:
    started = time.time()
    task_id, goal = run["task_id"], (TASKS_DIR / run["task_id"] / "goal.md").read_text(encoding="utf-8").strip()
    with tempfile.TemporaryDirectory(prefix="b3-ws-") as tmp:
        ws = fresh_workspace(task_id, Path(tmp), "workspace")
        initial = workspace_digest(ws)
        budget.take(run["run_id"])
        claude = run_claude(ws, goal)
        final = score(ws, task_id)
        save_artifacts(run["run_id"], {"claude_final.txt": production_snapshot(ws)}, secrets)
    return {**_base(run, started), "status": "COMPLETED", "elapsed_seconds": round(time.time() - started, 2),
            "initial_workspace_sha256": initial, "claude_prompt_sha256": hashlib.sha256(goal.encode()).hexdigest(),
            "claude_calls": 1, "claude": claude, "infra_failure": not claude["ok"],
            "groq_calls": 0, "gemini_free_calls": 0, "provider_attempts": [],
            "visible_pass": final["visible_pass"], "hidden_full_pass": final["hidden_full_pass"],
            "hidden_requirement_pass_rate": final["hidden_test_pass_rate"],
            "security_blocking_findings": final["security_blocking_findings"], "final_score": final,
            "escalated_to_claude": False, "free": None}


def run_treatment(run: dict, budget: ClaudeBudget, creds: Credentials) -> dict[str, Any]:
    started = time.time()
    task_id = run["task_id"]
    goal = (TASKS_DIR / task_id / "goal.md").read_text(encoding="utf-8").strip()
    target = TARGET_FILES[task_id]
    attempts: list[dict] = []
    tokens = {"groq_input_tokens": 0, "groq_output_tokens": 0,
              "gemini_free_input_tokens": 0, "gemini_free_output_tokens": 0}
    artifacts: dict[str, str] = {}
    provider_failure = None
    with tempfile.TemporaryDirectory(prefix="b3-ws-") as tmp:
        ws = fresh_workspace(task_id, Path(tmp), "free_team")
        initial = workspace_digest(ws)
        free: dict[str, Any] = {"patch_applied": False}
        try:
            dev = with_one_retry("groq", lambda: call_groq(creds, developer_prompt(goal, ws, target)), attempts)
            tokens["groq_input_tokens"], tokens["groq_output_tokens"] = dev.input_tokens, dev.output_tokens
            patch_a = extract_python_code(dev.text)
            artifacts.update({"developer_raw.txt": dev.text, "patch_a.py": patch_a})
            rev = with_one_retry("gemini_free",
                                 lambda: call_gemini_free(creds, reviewer_prompt(goal, ws, target, patch_a)), attempts)
            tokens["gemini_free_input_tokens"], tokens["gemini_free_output_tokens"] = rev.input_tokens, rev.output_tokens
            patch_b = extract_python_code(rev.text)
            artifacts.update({"reviewer_raw.txt": rev.text, "patch_b.py": patch_b})
            (ws / target).write_text(patch_b, encoding="utf-8")
            free.update({"patch_applied": True, "developer_finish": dev.finish, "reviewer_finish": rev.finish,
                         "developer_model": dev.model, "reviewer_model": rev.model})
        except ProviderFailure as exc:
            provider_failure = str(exc)
        # Offline Free Team measurement, BEFORE any fallback (hidden tests included, in isolation).
        free.update(score(ws, task_id))
        # No Patch B (a provider failed twice): there is nothing to accept, so it escalates like a gate failure.
        escalate = not free["patch_applied"] or not visible_gate(free)
        result = {**_base(run, started), "initial_workspace_sha256": initial, **tokens,
                  "groq_calls": sum(a["provider"] == "groq" for a in attempts),
                  "gemini_free_calls": sum(a["provider"] == "gemini_free" for a in attempts),
                  "provider_attempts": attempts, "provider_failure": provider_failure,
                  "free": free, "free_visible_pass": free["visible_pass"],
                  "free_hidden_full_pass": free["hidden_full_pass"],
                  "free_hidden_requirement_pass_rate": free["hidden_test_pass_rate"],
                  "free_security_blocking_findings": free["security_blocking_findings"],
                  "escalated_to_claude": escalate, "claude_prompt_sha256": None}
        if not escalate:
            final, claude, calls = free, None, 0
        else:
            # Fallback: a NEW copy of the initial project and the same prompt as CONTROL; nothing from the
            # Free Team (patches, test output, reasoning) is passed on.
            fallback = fresh_workspace(task_id, Path(tmp), "fallback")
            assert workspace_digest(fallback) == initial
            budget.take(run["run_id"])
            claude = run_claude(fallback, goal)
            final, calls = score(fallback, task_id), 1
            artifacts["claude_final.txt"] = production_snapshot(fallback)
            result["claude_prompt_sha256"] = hashlib.sha256(goal.encode()).hexdigest()
        save_artifacts(run["run_id"], artifacts, creds.secrets())
    result.update({"status": "COMPLETED", "elapsed_seconds": round(time.time() - started, 2),
                   "claude_calls": calls, "claude": claude,
                   "infra_failure": provider_failure is not None or (claude is not None and not claude["ok"]),
                   "visible_pass": final["visible_pass"], "hidden_full_pass": final["hidden_full_pass"],
                   "hidden_requirement_pass_rate": final["hidden_test_pass_rate"],
                   "security_blocking_findings": final["security_blocking_findings"], "final_score": final})
    return result


def read_ledger() -> dict[str, dict]:
    runs: dict[str, dict] = {}
    if LEDGER_FILE.exists():
        for line in LEDGER_FILE.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                runs[item["run_id"]] = item
    return runs


# ---------------------------------------------------------------- safety check
def safety_check(creds: Credentials) -> bool:
    """Minimal calls: one Groq generation, one Gemini Free generation, and Claude CLI: the exact executable and
    version, plus one real invocation with the frozen options (outside the campaign's 12-invocation cap)."""
    print("--- B3 Safety Check ---")
    print(f"GROQ_API_KEY: {fingerprint(creds.groq)} from {creds.sources['GROQ_API_KEY']}")
    print(f"GEMINI_FREE_API_KEY: {fingerprint(creds.gemini_free)} from {creds.sources['GEMINI_FREE_API_KEY']}")
    ok = True
    for label, fn in (("groq " + GROQ_MODEL, lambda: call_groq(creds, "Reply with the single word: pong")),
                      ("gemini-free " + GEMINI_FREE_MODEL,
                       lambda: call_gemini_free(creds, "Reply with the single word: pong"))):
        try:
            reply = fn()
            print(f"PASS {label}: {reply.latency_s}s, finish {reply.finish}, model {reply.model}")
        except Exception as exc:  # noqa: BLE001 - any failure aborts B3 (reported, never substituted)
            print(f"FAIL {label}: {_describe(exc)}")
            ok = False
    ok = claude_check() and ok
    print("--- Safety Check", "PASSED ---" if ok else "FAILED: B3 aborted, no run executed ---")
    return ok


def claude_check() -> bool:
    try:
        version = subprocess.run([str(CLAUDE_EXE), "--version"], capture_output=True, text=True, timeout=60,
                                 check=False).stdout.strip()
    except OSError as exc:
        print(f"FAIL claude CLI {CLAUDE_EXE}: {_describe(exc)}")
        return False
    if not version.startswith(CLAUDE_VERSION + " "):
        print(f"FAIL claude CLI: {version or 'no version'} at {CLAUDE_EXE}, frozen version is {CLAUDE_VERSION}")
        return False
    with tempfile.TemporaryDirectory(prefix="b3-claude-check-") as tmp:
        info = run_claude(Path(tmp), "Reply with the single word: pong")
    models = info.get("models") or []
    if not info.get("ok") or CLAUDE_MODEL not in models:
        print(f"FAIL claude CLI {version}: frozen options rejected or wrong model ({info.get('error') or info.get('returncode')}, "
              f"models {models})")
        return False
    print(f"PASS claude CLI {version}: real invocation with the frozen options, model {CLAUDE_MODEL}")
    return True


UNBILLED_FLAG = "--confirm-gemini-free-unbilled"


def main(argv: list[str] | None = None) -> int:
    """`safety-check`: the minimal probes only. `run --confirm-gemini-free-unbilled`: the campaign. Billing of the
    project behind GEMINI_FREE_API_KEY cannot be read through the API, so the person running B3 must have
    checked it in Google AI Studio (project without billing) and say so explicitly."""
    args = sys.argv[1:] if argv is None else argv
    if args[:1] not in (["safety-check"], ["run"]):
        print(f"usage: b3_harness.py safety-check | run {UNBILLED_FLAG}")
        return 2
    if args[:1] == ["run"] and UNBILLED_FLAG not in args:
        print(f"B3 not started: {UNBILLED_FLAG} is required (confirm the Gemini Free project has no billing)")
        return 2
    global FREEZE_COMMIT
    if args[:1] == ["run"]:  # before any provider call: a non-frozen tree must not spend quota
        try:
            FREEZE_COMMIT = campaign_identity()["freeze_commit"]
        except (RuntimeError, OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired) as exc:
            print(f"B3 not started: {exc}")
            return 2
    creds = credentials()
    if not creds.groq or not creds.gemini_free:
        print("B3 ABORTED: GROQ_API_KEY and GEMINI_FREE_API_KEY are required")
        return 1
    if not safety_check(creds):
        return 1
    if args[:1] == ["safety-check"]:
        return 0
    print(f"freeze commit: {FREEZE_COMMIT}")
    schedule = json.loads(SCHEDULE_FILE.read_text(encoding="utf-8"))
    done = read_ledger()
    budget = ClaudeBudget(sum(int(r.get("claude_calls", 0)) for r in done.values()), path=CLAUDE_RESERVATIONS)
    print(f"{len(done)}/{len(schedule)} runs in the ledger; Claude CLI invocations used: {budget.used}/{budget.cap}")
    for run in schedule:
        if run["run_id"] in done:
            continue
        print(f"[{run['run_id']}] {run['arm']} {run['task_id']}")
        result = run_control(run, budget, creds.secrets()) if run["arm"] == "CONTROL" \
            else run_treatment(run, budget, creds)
        line = redact(json.dumps(result), creds.secrets())
        with open(LEDGER_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
        print(f"  recorded: visible {result['visible_pass']}, hidden {result['hidden_requirement_pass_rate']:.2f}, "
              f"escalated {result['escalated_to_claude']}, Claude {budget.used}/{budget.cap}")
        if result.get("claude") is not None and not result["claude"].get("ok"):
            # Recorded as an infrastructure failure; stop so a systematic failure cannot burn the Claude budget.
            print("--- B3 stopped: a Claude CLI invocation failed (recorded as infra failure); see the ledger ---")
            return 3
    print("--- B3 campaign finished ---")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
