"""Docker sandbox hardening, checked on the generated `docker run` command (no Docker needed): .git read-only,
secret files hidden, read-only root with a tmpfs, a non-root user, and the existing limits kept. The same
behaviours are checked for real in tests/test_docker_real.py when Docker is available."""

import shutil as sh

import pytest

from ai_lab.config import load_settings
from ai_lab.errors import ConfigurationError, ExecutionError
from ai_lab.execution.sandbox import DockerSandbox, create_sandbox, default_user


@pytest.fixture
def docker(monkeypatch):
    monkeypatch.setattr(sh, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)


def _mounts(argv):
    return [argv[i + 1] for i, arg in enumerate(argv) if arg == "-v"]


def _workspace(tmp_path):
    (tmp_path / ".git" / "hooks").mkdir(parents=True)
    (tmp_path / ".env").write_text("KEY=value\n")
    (tmp_path / ".env.example").write_text("KEY=\n")
    (tmp_path / "app.py").write_text("print(1)\n")
    (tmp_path / "config" / "secrets").mkdir(parents=True)
    (tmp_path / "config" / "secrets" / "db.txt").write_text("x")
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "server.pem").write_text("x")
    (tmp_path / "node_modules" / "pkg").mkdir(parents=True)
    (tmp_path / "node_modules" / "pkg" / ".npmrc").write_text("x")
    return tmp_path.resolve()


def test_git_is_read_only_and_secrets_are_hidden(docker, tmp_path):
    root = _workspace(tmp_path)
    argv, _, _ = DockerSandbox("img:1").prepare(["python", "-m", "pytest"], root)
    mounts = _mounts(argv)
    assert mounts[0] == f"{root}:/workspace"  # the workspace first: the specific mounts below override it
    assert f"{root / '.git'}:/workspace/.git:ro" in mounts
    targets = {m.rsplit(":", 2)[-2] for m in mounts[1:] if m.endswith(":ro")}
    assert {"/workspace/.env", "/workspace/config/secrets", "/workspace/deploy/server.pem"} <= targets
    assert "/workspace/.env.example" not in targets and "/workspace/app.py" not in targets
    assert "/workspace/config/secrets/db.txt" not in targets  # inside a hidden directory
    assert not any("node_modules" in t for t in targets)  # dependencies are not searched
    placeholders = [m for m in mounts if "ai-lab-sandbox-masks" in m]
    assert placeholders and all(m.endswith(":ro") for m in placeholders)


def test_placeholders_are_empty(docker, tmp_path):
    from pathlib import Path
    root = _workspace(tmp_path)
    argv, _, _ = DockerSandbox("img:1").prepare(["python", "x.py"], root)
    for mount in _mounts(argv):
        if "ai-lab-sandbox-masks" in mount:
            host = Path(mount.rsplit(":", 2)[0])
            assert (host.is_file() and host.read_bytes() == b"") or (host.is_dir() and not any(host.iterdir()))


def test_read_only_root_with_tmpfs_and_non_root_user(docker, tmp_path):
    argv, _, _ = DockerSandbox("img:1").prepare(["python", "x.py"], tmp_path)
    joined = " ".join(argv)
    assert "--read-only" in argv and argv[argv.index("--tmpfs") + 1].startswith("/tmp:")
    assert "HOME=/tmp" in argv and argv[argv.index("--user") + 1] == default_user() != "0:0"
    for flag in ("--rm", "--init", "--network none", "--cap-drop ALL", "--security-opt no-new-privileges",
                 "--pids-limit 512", "--cpus 2", "--memory 2g"):
        assert flag in joined, flag
    assert argv[-3:] == ["img:1", "python", "x.py"]
    writable, _, _ = DockerSandbox("img:1", read_only_root=False).prepare(["python", "x.py"], tmp_path)
    assert "--read-only" not in writable and "--tmpfs" not in writable and "--user" in writable


def test_settings(docker, lab_home):
    def sandbox(**env):
        return create_sandbox(load_settings(lab_home, overrides={"SANDBOX_BACKEND": "docker", **env}))
    default = sandbox()
    assert default.read_only_root is True and default.user == default_user()
    custom = sandbox(SANDBOX_READ_ONLY_ROOT="false", SANDBOX_USER="1001:1001")
    assert custom.read_only_root is False and custom.user == "1001:1001"
    for bad in ({"SANDBOX_USER": "root"}, {"SANDBOX_USER": "0:0"}, {"SANDBOX_USER": "00"}, {"SANDBOX_USER": "agent"},
                {"SANDBOX_USER": "1000:x"}, {"SANDBOX_READ_ONLY_ROOT": "maybe"}):
        with pytest.raises(ConfigurationError):
            sandbox(**bad)


def test_default_user_is_never_root(monkeypatch):
    import os
    assert not default_user().startswith("0")
    if hasattr(os, "getuid"):
        monkeypatch.setattr(os, "getuid", lambda: 0)
        assert default_user() == "1000:1000"


def _dir_link(link, target):
    import os
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        import _winapi  # Windows without the symlink privilege: a junction needs none
        _winapi.CreateJunction(str(target), str(link))


@pytest.mark.parametrize("inside", [True, False])
def test_a_linked_git_is_refused(docker, tmp_path, tmp_path_factory, inside):
    target = tmp_path / "metadata" if inside else tmp_path_factory.mktemp("outside")
    target.mkdir(exist_ok=True)
    _dir_link(tmp_path / ".git", target)
    with pytest.raises(ExecutionError, match=".git is a link"):
        DockerSandbox("img:1").prepare(["python", "x.py"], tmp_path)


def test_a_linked_secret_is_refused(docker, tmp_path):
    import os
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "runtime.txt").write_text("KEY=value\n")
    try:
        os.symlink(tmp_path / "config" / "runtime.txt", tmp_path / ".env")
    except OSError:
        (tmp_path / "secrets").mkdir()  # no file symlinks here: a directory junction is the same case
        (tmp_path / "secrets").rmdir()
        _dir_link(tmp_path / "secrets", tmp_path / "config")
    with pytest.raises(ExecutionError, match="is a link"):
        DockerSandbox("img:1").prepare(["python", "x.py"], tmp_path)
