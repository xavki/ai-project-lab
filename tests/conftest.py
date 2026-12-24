from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_lab.config import load_settings
from ai_lab.providers.base import ProviderResponse

REPO_ROOT = Path(__file__).resolve().parents[1]


class ScriptedLLM:
    """Stands in for a ProviderChain: returns canned replies in order."""

    def __init__(self, replies: list[str], provider: str = "fake", model: str = "fake-1"):
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.provider, self.model = provider, model

    async def generate(self, messages, system=None, json_mode=False):
        self.calls.append({"messages": messages, "system": system, "json_mode": json_mode})
        if not self.replies:
            raise AssertionError("ScriptedLLM ran out of replies")
        return ProviderResponse(self.replies.pop(0), self.provider, self.model)


@pytest.fixture
def lab_home(tmp_path: Path, monkeypatch) -> Path:
    """Isolated AI Project Lab home with the real rules/ directory."""
    shutil.copytree(REPO_ROOT / "rules", tmp_path / "rules")
    for key in ("MODE", "AUTO_COMMIT_MODE", "MAX_ITERATIONS", "MAX_PHASE_RETRIES", "NETWORK_ENABLED", "AI_LAB_HOME",
                "RTK_ENABLED", "GRAPHIFY_ENABLED", "GSD_ENABLED", "PLANNER_PROVIDER", "DEVELOPER_PROVIDER",
                "REVIEWER_PROVIDER"):
        monkeypatch.delenv(key, raising=False)
    # Deterministic defaults: optional external tools off unless a test turns them on.
    (tmp_path / ".env").write_text("RTK_ENABLED=false\nGRAPHIFY_ENABLED=false\nECC_ENABLED=false\n", encoding="utf-8")
    return tmp_path


@pytest.fixture
def settings(lab_home: Path):
    return load_settings(lab_home, mode="autonomous", overrides={"MAX_ITERATIONS": "3"})


needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")


def _docker_skip_reason() -> str | None:
    """Why the real Docker tests cannot run here, or None if they can."""
    import subprocess
    from ai_lab.execution.sandbox import DEFAULT_IMAGE

    def ok(*args: str) -> bool:
        try:
            return subprocess.run(["docker", *args], capture_output=True, timeout=20, check=False).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    if shutil.which("docker") is None or not ok("info"):
        return "Docker is not installed or its daemon is not running"
    if not ok("image", "inspect", DEFAULT_IMAGE):
        return f"image {DEFAULT_IMAGE} is not built: run `python -m ai_lab sandbox build`"
    return None


def pytest_configure(config):
    config.addinivalue_line("markers", "docker: requires a working Docker daemon and the sandbox image")


def pytest_collection_modifyitems(config, items):
    docker_items = [item for item in items if "docker" in item.keywords]
    reason = _docker_skip_reason() if docker_items else None
    if reason:
        for item in docker_items:
            item.add_marker(pytest.mark.skip(reason=reason))
