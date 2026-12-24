"""Configuration loaded from `.env` + process environment.

Process environment wins over `.env`. The `.env` values are NOT injected into
`os.environ`, so secrets never leak into subprocesses launched for the agents.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from .errors import ConfigurationError

ROLES = ("planner", "developer", "reviewer", "security")
MODES = ("interactive", "autonomous", "safe", "debug", "dry-run")
COMMIT_MODES = ("disabled", "checkpoint", "iteration", "final")


def parse_dotenv(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):]
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        values[key] = value
    return values


@dataclass(frozen=True)
class ModelTarget:
    provider: str
    model: str | None

    def __str__(self) -> str:
        return f"{self.provider}:{self.model}" if self.model else self.provider


def parse_target(spec: str) -> ModelTarget:
    """`gemini:gemini-2.5-flash` -> provider + model. Splits on the first colon only,
    so Ollama tags like `ollama:qwen2.5-coder:7b` keep their own colon."""
    provider, _, model = spec.strip().partition(":")
    if not provider:
        raise ConfigurationError(f"Invalid provider target: {spec!r}")
    return ModelTarget(provider.strip().lower(), model.strip() or None)


@dataclass(frozen=True)
class RoleConfig:
    role: str
    primary: ModelTarget
    fallbacks: tuple[ModelTarget, ...] = ()


def _as_bool(value: str | None, default: bool) -> bool:
    if value is None or value == "":
        return default
    return value.strip().lower() in ("1", "true", "yes", "on")


def _as_int(value: str | None, default: int, name: str) -> int:
    if value is None or value == "":
        return default
    try:
        return int(value)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer, got {value!r}") from exc


@dataclass
class Settings:
    root: Path
    workspace: Path
    state_dir: Path
    logs_dir: Path
    rules_dir: Path
    mode: str
    max_iterations: int
    require_green_tests: bool
    require_tests: bool
    auto_commit_mode: str
    network_enabled: bool
    fallback_enabled: bool
    max_context_chars: int
    command_timeout: int
    max_phase_retries: int = 3
    planning_enabled: bool = True
    rtk_enabled: bool = True
    rtk_required: bool = False
    graphify_enabled: bool = True
    graphify_required: bool = False
    graph_context_tokens: int = 1500
    skills_dir: Path | None = None
    skills_max_chars: int = 6000
    ecc_enabled: bool = True
    security_review: str = "phase"
    security_required: bool = False
    checks_blocking: bool = False
    project: str = "project"
    evaluation_engine_enabled: bool = False
    dep_audit_network: bool = False
    context_mode: str = "legacy"          # legacy (push context, default) | hybrid (small context + tools)
    tool_calling_enabled: bool = False    # tools also in legacy mode
    max_context_tokens: int = 12000       # hybrid budget per request (estimated tokens)
    max_context_files: int = 12           # hybrid: max files listed as "relevant" in the initial context
    max_file_size: int = 20000            # chars per tool result / file read
    max_tool_calls: int = 8
    chars_per_token: float = 4.0          # estimate used for estimated_context_tokens
    tool_auto_approve: tuple = ()         # privileged tools approved without asking (e.g. run_tests)
    patch_editing_enabled: bool = False   # search/replace patches for existing files
    pre_iteration_dirty: str = "commit"   # uncommitted work at iteration start: commit | refuse
    mcp_client_enabled: bool = False      # external MCP tools (mcp_servers.json)
    mcp_server_allow_runs: bool = False   # MCP server: tools with effects/cost (start_run, approve...) are opt-in
    _env: dict[str, str] = field(repr=False, default_factory=dict)

    def get(self, key: str, default: str | None = None) -> str | None:
        value = self._env.get(key)
        return default if value is None or value == "" else value

    def secret_values(self) -> list[str]:
        """Values of variables that look like secrets (used for log redaction)."""
        markers = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL")
        return [v for k, v in self._env.items() if any(m in k.upper() for m in markers) and len(v) >= 6]

    def role(self, name: str) -> RoleConfig:
        prefix = name.upper()
        provider = self.get(f"{prefix}_PROVIDER")
        if not provider:
            raise ConfigurationError(f"{prefix}_PROVIDER is not configured (see .env.example)")
        primary = ModelTarget(provider.strip().lower(), self.get(f"{prefix}_MODEL"))
        fallback_spec = self.get(f"{prefix}_FALLBACK", "") or ""
        fallbacks = tuple(parse_target(s) for s in fallback_spec.split(",") if s.strip())
        return RoleConfig(name, primary, fallbacks)


def load_settings(root: Path | None = None, *, mode: str | None = None,
                  overrides: dict[str, str] | None = None, project: str | None = None) -> Settings:
    root = Path(root or os.environ.get("AI_LAB_HOME") or Path.cwd()).resolve()
    env = parse_dotenv(root / ".env")
    env.update({k: v for k, v in os.environ.items()})
    env.update(overrides or {})

    def get(key: str, default: str | None = None) -> str | None:
        value = env.get(key)
        return default if value is None or value == "" else value

    mode = (mode or get("MODE", "interactive")).lower()
    if mode not in MODES:
        raise ConfigurationError(f"MODE must be one of {MODES}, got {mode!r}")
    commit_mode = get("AUTO_COMMIT_MODE", "checkpoint").lower()
    if commit_mode not in COMMIT_MODES:
        raise ConfigurationError(f"AUTO_COMMIT_MODE must be one of {COMMIT_MODES}, got {commit_mode!r}")

    def path(key: str, default: str) -> Path:
        p = Path(get(key, default))
        return (p if p.is_absolute() else root / p).resolve()

    from .projects import DEFAULT_PROJECT, project_dirs, validate_name
    project = validate_name(project or get("AI_LAB_PROJECT", DEFAULT_PROJECT))
    workspace, state_dir, logs_dir = project_dirs(
        root, project, path("WORKSPACES_DIR", "workspace"), path("STATE_DIR", "state"), path("LOGS_DIR", "logs"),
        default_workspace=path("WORKSPACE_DIR", "workspace/project"))

    settings = Settings(
        root=root,
        workspace=workspace,
        state_dir=state_dir,
        logs_dir=logs_dir,
        rules_dir=path("RULES_DIR", "rules"),
        mode=mode,
        max_iterations=_as_int(get("MAX_ITERATIONS"), 20, "MAX_ITERATIONS"),
        require_green_tests=_as_bool(get("REQUIRE_GREEN_TESTS"), True),
        require_tests=_as_bool(get("REQUIRE_TESTS"), True),
        auto_commit_mode=commit_mode,
        network_enabled=_as_bool(get("NETWORK_ENABLED"), False),
        fallback_enabled=_as_bool(get("PROVIDER_FALLBACK_ENABLED"), True),
        max_context_chars=_as_int(get("MAX_CONTEXT_CHARS"), 60000, "MAX_CONTEXT_CHARS"),
        command_timeout=_as_int(get("COMMAND_TIMEOUT"), 300, "COMMAND_TIMEOUT"),
        max_phase_retries=_as_int(get("MAX_PHASE_RETRIES"), 3, "MAX_PHASE_RETRIES"),
        planning_enabled=_as_bool(get("GSD_ENABLED"), True),
        rtk_enabled=_as_bool(get("RTK_ENABLED"), True),
        rtk_required=_as_bool(get("RTK_REQUIRED"), False),
        graphify_enabled=_as_bool(get("GRAPHIFY_ENABLED"), True),
        graphify_required=_as_bool(get("GRAPHIFY_REQUIRED"), False),
        graph_context_tokens=_as_int(get("GRAPH_CONTEXT_TOKENS"), 1500, "GRAPH_CONTEXT_TOKENS"),
        skills_dir=path("SKILLS_DIR", "skills"),
        skills_max_chars=_as_int(get("SKILLS_MAX_CHARS"), 6000, "SKILLS_MAX_CHARS"),
        ecc_enabled=_as_bool(get("ECC_ENABLED"), True),
        security_review=get("SECURITY_REVIEW", "phase").lower(),
        security_required=_as_bool(get("SECURITY_REQUIRED"), False),
        checks_blocking=_as_bool(get("CHECKS_BLOCKING"), False),
        project=project,
        evaluation_engine_enabled=_as_bool(get("EVALUATION_ENGINE_ENABLED"), False),
        dep_audit_network=_as_bool(get("DEP_AUDIT_NETWORK"), False),
        context_mode=(get("CONTEXT_MODE", "legacy") or "legacy").lower(),
        tool_calling_enabled=_as_bool(get("TOOL_CALLING_ENABLED"), False),
        max_context_tokens=_as_int(get("MAX_CONTEXT_TOKENS"), 12000, "MAX_CONTEXT_TOKENS"),
        max_context_files=_as_int(get("MAX_CONTEXT_FILES"), 12, "MAX_CONTEXT_FILES"),
        max_file_size=_as_int(get("MAX_FILE_SIZE"), 20000, "MAX_FILE_SIZE"),
        max_tool_calls=_as_int(get("MAX_TOOL_CALLS"), 8, "MAX_TOOL_CALLS"),
        chars_per_token=float(get("CHARS_PER_TOKEN", "4") or 4),
        tool_auto_approve=tuple(t.strip() for t in (get("TOOL_AUTO_APPROVE", "") or "").split(",") if t.strip()),
        patch_editing_enabled=_as_bool(get("PATCH_EDITING_ENABLED"), False),
        pre_iteration_dirty=(get("PRE_ITERATION_DIRTY", "commit") or "commit").lower(),
        mcp_client_enabled=_as_bool(get("MCP_CLIENT_ENABLED"), False),
        mcp_server_allow_runs=_as_bool(get("MCP_SERVER_ALLOW_RUNS"), False),
        _env=env,
    )
    if settings.max_iterations < 1:
        raise ConfigurationError("MAX_ITERATIONS must be >= 1")
    if settings.pre_iteration_dirty not in ("commit", "refuse"):
        raise ConfigurationError("PRE_ITERATION_DIRTY must be 'commit' or 'refuse'")
    if settings.context_mode not in ("legacy", "hybrid"):
        raise ConfigurationError("CONTEXT_MODE must be 'legacy' or 'hybrid'")
    if settings.chars_per_token <= 0 or settings.max_tool_calls < 0 or settings.max_file_size < 1000:
        raise ConfigurationError("CHARS_PER_TOKEN must be > 0, MAX_TOOL_CALLS >= 0, MAX_FILE_SIZE >= 1000")
    if settings.security_review not in ("off", "phase"):
        raise ConfigurationError("SECURITY_REVIEW must be 'off' or 'phase'")
    if settings.max_phase_retries < 0:
        raise ConfigurationError("MAX_PHASE_RETRIES must be >= 0")
    return settings
