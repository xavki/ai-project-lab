"""Sandboxes: how an approved command is actually executed.

- `process` (default): runs on the host with the workspace as cwd, without a
  shell, with a scrubbed environment (no API keys/tokens), a timeout and
  capped output. NOT a security boundary against malicious code.
- `docker` (optional, SANDBOX_BACKEND=docker): runs each command in a
  throw-away container that only sees the workspace (mounted at /workspace),
  with no network unless NETWORK_ENABLED=true, CPU/memory/PID limits, no extra
  capabilities, no privilege escalation, a non-root user and a read-only root
  filesystem (writable tmpfs at /tmp). Inside the workspace, `.git` is mounted
  read-only (code in the container cannot plant hooks or config that the host's
  git would later run) and secret files (.env, keys...) are hidden behind empty
  read-only placeholders. This IS an isolation boundary.

Scope: AI Project Lab itself runs on the host; Docker only isolates the
commands and tests that agents run.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from ..errors import ConfigurationError, ExecutionError
from ..secret_guard import is_protected_path

# Only what build tools need to function. Everything else - including every
# *_API_KEY / *_TOKEN - is dropped.
ENV_ALLOWLIST = {
    "PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "TEMP", "TMP", "TMPDIR",
    "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA",
    "PROGRAMFILES", "PROGRAMFILES(X86)", "COMMONPROGRAMFILES", "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE", "OS", "LANG", "LC_ALL", "TERM", "USER", "USERNAME", "SHELL",
    "JAVA_HOME", "GOPATH", "GOROOT", "CARGO_HOME", "RUSTUP_HOME", "NVM_HOME", "NVM_SYMLINK", "VIRTUAL_ENV",
}
TOOL_ENV = {"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "CI": "1", "NO_COLOR": "1", "PYTHONDONTWRITEBYTECODE": "1"}
PYTHON_NAMES = ("python", "python3", "py")
# Python tools looked up next to the interpreter running AI Project Lab before the PATH.
INTERPRETER_TOOLS = ("ruff", "mypy", "pip-audit")
DEFAULT_IMAGE = "ai-lab-sandbox:latest"
CONTAINER_WORKDIR = "/workspace"
IMAGE_USER = "1000:1000"  # the `agent` user of docker/sandbox.Dockerfile
_NUMERIC_USER = re.compile(r"^(\d+)(?::(\d+))?$")


def default_user() -> str:
    """Non-root user for the container, enforced for custom images too. On a Linux/macOS host the invoking
    user's uid:gid (so bind-mounted workspaces owned by that user are readable and writable); otherwise, or
    when the host user is root, the image's `agent` user."""
    if sys.platform != "win32" and os.getuid() != 0:
        return f"{os.getuid()}:{os.getgid()}"
    return IMAGE_USER


def check_user(user: str) -> str:
    """Numeric uid[:gid] with a uid > 0: a name could resolve to root inside a custom image, and "00" is 0."""
    match = _NUMERIC_USER.match(user.strip())
    if not match or int(match.group(1)) == 0:
        raise ConfigurationError(f"SANDBOX_USER must be a numeric non-root uid[:gid] (e.g. 1000:1000), got {user!r}")
    return user.strip()
# Writable scratch space when the root filesystem is read-only (HOME points here: pip/npm caches, pytest tmp).
TMPFS = "/tmp:rw,nosuid,nodev,exec,size=512m,mode=1777"
# Not searched for secret files to hide (dependencies and caches: large, and not the project's own secrets).
MASK_SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "env", "__pycache__", ".pytest_cache", ".mypy_cache",
                  ".ruff_cache", ".tox", "dist", "build", ".next", ".nuxt", "target", "coverage"}
MAX_MASKED = 200


def interpreter_dirs() -> list[str]:
    """Folders of the interpreter running AI Project Lab: its own folder and its Scripts/ or bin/."""
    base = Path(sys.executable).parent
    return list(dict.fromkeys(str(d) for d in (base, base / "Scripts", base / "bin") if d.is_dir()))


def find_tool(name: str) -> str | None:
    """INTERPRETER_TOOLS: the copy installed with this interpreter first, then the PATH. Others: the PATH."""
    if name.lower() in INTERPRETER_TOOLS:
        found = shutil.which(name, path=os.pathsep.join(interpreter_dirs()))
        if found:
            return found
    return shutil.which(name)


class Sandbox:
    """Process sandbox (default)."""

    isolation = "process"
    supports_rtk = True

    def __init__(self, extra_env: dict[str, str] | None = None):
        self.extra_env = extra_env or {}

    def env(self) -> dict[str, str]:
        env = {k: v for k, v in os.environ.items() if k.upper() in ENV_ALLOWLIST}
        env.update(TOOL_ENV)
        env.update(self.extra_env)
        return env

    @staticmethod
    def python_executable() -> str:
        # `python` inside the workspace means the interpreter running AI Project Lab,
        # so test tooling (pytest) installed with it is available.
        return sys.executable

    def prepare(self, argv: list[str], workspace: Path, *, resolved: bool = False) -> tuple[list[str], Path, dict]:
        """(argv, cwd, env) to pass to subprocess.run."""
        argv = list(argv)
        env = self.env()
        if not resolved:
            if argv[0].lower() in PYTHON_NAMES:
                argv[0] = self.python_executable()
            else:
                exe = find_tool(argv[0])
                if not exe:
                    raise ExecutionError(f"program not found: {argv[0]}")
                argv[0] = exe
        else:
            # RTK-wrapped: rtk launches python/pytest itself from PATH. Put this interpreter first,
            # for this subprocess only, so it runs the same Python as without RTK.
            env["PATH"] = os.pathsep.join([*interpreter_dirs(), env.get("PATH", "")])
        return argv, workspace, env

    def after_timeout(self) -> None:
        """Extra cleanup after a timed-out command (the process tree is already killed)."""

    def status(self) -> str:
        return "process (no isolation: commands run with your user's permissions)"


class DockerSandbox(Sandbox):
    isolation = "docker"
    supports_rtk = False

    def __init__(self, image: str = DEFAULT_IMAGE, *, network: bool = False, cpus: str = "2", memory: str = "2g",
                 docker: str = "docker", user: str | None = None, read_only_root: bool = True):
        super().__init__()
        self.image = image
        self.network = network
        self.cpus = cpus
        self.memory = memory
        self.user = check_user(user or default_user())
        self.read_only_root = read_only_root
        self.docker = shutil.which(docker)
        self.last_container: str | None = None
        if not self.docker:
            raise ConfigurationError("SANDBOX_BACKEND=docker but Docker is not installed or not in PATH "
                                     "(install Docker Desktop, or use SANDBOX_BACKEND=process)")

    def prepare(self, argv: list[str], workspace: Path, *, resolved: bool = False) -> tuple[list[str], Path, dict]:
        root = Path(workspace).resolve()
        # Named, so a timed-out container can be stopped: killing the `docker run` client does not stop it.
        self.last_container = f"ai-lab-{uuid.uuid4().hex[:12]}"
        command = ["python" if argv[0].lower() in PYTHON_NAMES else argv[0], *argv[1:]]
        root_fs = ["--read-only", "--tmpfs", TMPFS, "-e", "HOME=/tmp"] if self.read_only_root else []
        docker_argv = [
            self.docker, "run", "--rm", "--init", "--name", self.last_container,
            "--network", "bridge" if self.network else "none",
            "--cpus", self.cpus, "--memory", self.memory, "--pids-limit", "512",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges", "--user", self.user, *root_fs,
            "-v", f"{root}:{CONTAINER_WORKDIR}", *self.shadow_mounts(root), "-w", CONTAINER_WORKDIR,
            *[arg for key, value in TOOL_ENV.items() for arg in ("-e", f"{key}={value}")],
            self.image, *command,
        ]
        # The docker client itself only needs the host basics (PATH, DOCKER_*); secrets are not forwarded.
        host_env = {k: v for k, v in os.environ.items() if k.upper() in ENV_ALLOWLIST or k.upper().startswith("DOCKER_")}
        return docker_argv, workspace, host_env

    @staticmethod
    def shadow_mounts(root: Path) -> list[str]:
        """Mounts layered over the workspace: `.git` read-only, and every secret file or directory replaced by an
        empty read-only placeholder. Docker gives the more specific mount precedence.

        A `.git` or a secret that is a link (symlink or junction) is refused: masking the link would leave its
        target reachable (and writable) through the target's own path."""
        mounts: list[str] = []
        git = root / ".git"
        if _is_link(git):
            raise ExecutionError("the workspace's .git is a link: refusing to run a container that could write the "
                                 "repository metadata through its target")
        if git.exists():
            mounts += ["-v", f"{git}:{CONTAINER_WORKDIR}/.git:ro"]
        masked = 0
        for current, dirs, files in os.walk(root):
            base = Path(current)
            dirs[:] = sorted(d for d in dirs if d not in MASK_SKIP_DIRS and _inside(base / d, root))
            for name in [*sorted(files), *list(dirs)]:
                path = base / name
                if not is_protected_path(path):
                    continue
                if _is_link(path):
                    raise ExecutionError(f"secret file {path.relative_to(root).as_posix()} is a link: refusing to "
                                         "run a container that could read it through its target")
                if masked >= MAX_MASKED:
                    raise ExecutionError(f"more than {MAX_MASKED} secret files in the workspace: refusing to run "
                                         "a container that would see the rest")
                placeholder = _placeholder(directory=path.is_dir())
                mounts += ["-v", f"{placeholder}:{CONTAINER_WORKDIR}/{path.relative_to(root).as_posix()}:ro"]
                masked += 1
                if path.is_dir():
                    dirs.remove(name)  # hidden as a whole
        return mounts

    def after_timeout(self) -> None:
        if self.last_container:
            subprocess.run([self.docker or "docker", "kill", self.last_container], capture_output=True, timeout=30,
                           check=False)

    def status(self) -> str:
        return (f"docker ({self.image}, network {'on' if self.network else 'off'}, {self.cpus} CPU, {self.memory}, "
                f"user {self.user}, root fs {'read-only' if self.read_only_root else 'writable'})")


def _inside(path: Path, root: Path) -> bool:
    """Not a link (symlink or Windows junction) leading out of the workspace."""
    return not path.is_symlink() and path.resolve().is_relative_to(root)


def _is_link(path: Path) -> bool:
    """A symlink, or (e.g. a Windows junction) a path that resolves elsewhere. `path` lies under the resolved
    workspace root, so any difference comes from the last component."""
    return path.is_symlink() or (path.exists() and path.resolve() != path.absolute())


def _placeholder(*, directory: bool) -> Path:
    """An empty file or directory on the host, mounted read-only over a secret inside the container."""
    base = Path(tempfile.gettempdir()) / "ai-lab-sandbox-masks"
    target = base / ("empty-dir" if directory else "empty-file")
    if directory:
        target.mkdir(parents=True, exist_ok=True)
    elif not target.is_file():
        base.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"")
    return target


def create_sandbox(settings) -> Sandbox:
    backend = (settings.get("SANDBOX_BACKEND", "process") or "process").lower()
    if backend == "process":
        return Sandbox()
    if backend == "docker":
        read_only = (settings.get("SANDBOX_READ_ONLY_ROOT", "true") or "true").strip().lower()
        if read_only not in ("true", "false"):
            raise ConfigurationError(f"SANDBOX_READ_ONLY_ROOT must be true or false, got {read_only!r}")
        user = settings.get("SANDBOX_USER") or None
        return DockerSandbox(settings.get("SANDBOX_IMAGE", DEFAULT_IMAGE), network=settings.network_enabled,
                             cpus=settings.get("SANDBOX_CPUS", "2"), memory=settings.get("SANDBOX_MEMORY", "2g"),
                             user=user, read_only_root=read_only == "true")
    raise ConfigurationError(f"SANDBOX_BACKEND must be 'process' or 'docker', got {backend!r}")
