"""Agent writes must not introduce masked secret placeholders."""

from pathlib import Path

import pytest

from ai_lab.editing import Patch, apply_patch, content_hash
from ai_lab.errors import SandboxError
from ai_lab.execution import Workspace


def test_new_file_with_placeholder_is_rejected(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    with pytest.raises(SandboxError, match=r"new.py:.*\[REDACTED\]") as exc:
        ws.write_file("new.py", 'KEY = "[REDACTED]"\n')
    assert "keep the masked lines unchanged" in str(exc.value)
    assert "PATCH blocks" in str(exc.value)
    assert "real values were hidden from you" in str(exc.value)
    assert not (tmp_path / "new.py").exists()


def test_existing_real_value_is_not_overwritten(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    original = 'KEY = "real"\n'
    ws.write_file("config.py", original)
    with pytest.raises(SandboxError, match=r"\[REDACTED\]"):
        ws.write_file("config.py", 'KEY = "[REDACTED]"\n')
    assert (tmp_path / "config.py").read_text(encoding="utf-8") == original


def test_existing_placeholder_can_be_kept(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    (tmp_path / "notes.md").write_text("Placeholder: [REDACTED]\n", encoding="utf-8")
    updated = "Masked value: [REDACTED]\n"
    ws.write_file("notes.md", updated)
    assert (tmp_path / "notes.md").read_text(encoding="utf-8") == updated


def test_normal_content_is_allowed(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    content = 'KEY = "real"\n'
    ws.write_file("config.py", content)
    assert (tmp_path / "config.py").read_text(encoding="utf-8") == content


def test_internal_placeholder_write_is_allowed(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    content = "Masked value: [REDACTED]\n"
    ws.write_file(".project/context.md", content, internal=True)
    assert (tmp_path / ".project" / "context.md").read_text(encoding="utf-8") == content


def test_patch_introducing_placeholder_fails_without_changes(tmp_path: Path) -> None:
    ws = Workspace(tmp_path)
    original = 'KEY = "real"\n'
    ws.write_file("config.py", original)
    patch = Patch("config.py", content_hash(original), [('KEY = "real"', 'KEY = "[REDACTED]"')])
    result = apply_patch(ws, patch)
    assert result.ok is False
    assert "[REDACTED]" in result.reason
    assert (tmp_path / "config.py").read_text(encoding="utf-8") == original
