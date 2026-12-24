"""C2: REAL Docker validation. Skipped automatically when Docker is not available (see conftest.py).

Run `python -m ai_lab sandbox build` first so the ai-lab-sandbox image exists.
"""

import errno
import os
import subprocess
import time

import pytest

from ai_lab.execution import CommandPolicy, TerminalExecutor, Workspace
from ai_lab.execution.sandbox import DEFAULT_IMAGE, DockerSandbox

pytestmark = pytest.mark.docker


def _terminal(tmp_path, network=False, timeout=60):
    if hasattr(os, "getuid") and os.getuid() == 0:  # tests run as root: the sandbox uses 1000:1000
        for path in (tmp_path, *tmp_path.rglob("*")):
            os.chown(path, 1000, 1000)
    ws = Workspace(tmp_path)
    return ws, TerminalExecutor(ws, CommandPolicy(ws.root, network_enabled=network),
                                DockerSandbox(DEFAULT_IMAGE, network=network), mode="autonomous", timeout=timeout)


def _containers():
    out = subprocess.run(["docker", "ps", "-aq", "--filter", f"ancestor={DEFAULT_IMAGE}"], capture_output=True,
                         text=True, check=False).stdout
    return [c for c in out.split() if c]


def test_workspace_is_mounted_and_writable(tmp_path):
    ws, term = _terminal(tmp_path)
    ws.write_file("hello.py", "open('out.txt', 'w').write('from container')\n")
    assert term.run("python hello.py").ok
    assert (tmp_path / "out.txt").read_text() == "from container"


def test_filesystem_isolation_and_user(tmp_path):
    ws, term = _terminal(tmp_path)
    ws.write_file("probe.py", "import os, pathlib\n"
                              "print('uid', os.getuid())\n"
                              "print('host_home_visible', pathlib.Path('/c/Users').exists() or pathlib.Path('C:/').exists())\n")
    out = term.run("python probe.py").output
    assert "uid 0" not in out and "host_home_visible False" in out


def test_no_network_by_default(tmp_path):
    ws, term = _terminal(tmp_path)
    ws.write_file("net.py", "import urllib.request\n"
                            "try:\n    urllib.request.urlopen('https://pypi.org', timeout=5); print('NET OK')\n"
                            "except Exception as e:\n    print('NET BLOCKED', type(e).__name__)\n")
    assert "NET BLOCKED" in term.run("python net.py").output


def test_timeout_kills_container_and_children(tmp_path):
    ws, term = _terminal(tmp_path, timeout=5)
    ws.write_file("hang.py", "import subprocess, sys, time\n"
                             "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
                             "time.sleep(300)\n")
    start = time.monotonic()
    result = term.run("python hang.py")
    assert result.timed_out and time.monotonic() - start < 60
    time.sleep(3)
    assert _containers() == []  # --rm + tree kill: no orphan containers left


def test_node_and_npm_inside_container(tmp_path):
    ws, term = _terminal(tmp_path)
    ws.write_file("package.json", '{"name": "t", "version": "1.0.0", "scripts": {"test": "node -e \\"process.exit(0)\\""}}')
    assert term.run("npm test").ok


# ------------------------------------------------ hardening (real containers)
def test_git_metadata_is_read_only_inside_the_container(tmp_path):
    ws, term = _terminal(tmp_path)
    (tmp_path / ".git" / "hooks").mkdir(parents=True)
    (tmp_path / ".git" / "config").write_text("[core]\n", encoding="utf-8")
    ws.write_file("plant.py", "import pathlib\n"
                              "for target in ('.git/hooks/post-commit', '.git/config'):\n"
                              "    try:\n        pathlib.Path(target).write_text('evil')\n        print('WROTE', target)\n"
                              "    except OSError as e:\n        print('BLOCKED', target, type(e).__name__)\n")
    out = term.run("python plant.py").output
    assert "WROTE" not in out and out.count("BLOCKED") == 2
    assert (tmp_path / ".git" / "config").read_text(encoding="utf-8") == "[core]\n"
    assert not (tmp_path / ".git" / "hooks" / "post-commit").exists()


def test_secret_files_are_hidden_inside_the_container(tmp_path):
    ws, term = _terminal(tmp_path)
    (tmp_path / ".env").write_text("GEMINI_API_KEY=real-value-123456\n", encoding="utf-8")
    ws.write_file("peek.py", "import pathlib\n"
                             "print('ENV:', repr(pathlib.Path('.env').read_text()))\n"
                             "try:\n    pathlib.Path('.env').write_text('x')\n    print('ENV WRITABLE')\n"
                             "except OSError:\n    print('ENV READ-ONLY')\n")
    out = term.run("python peek.py").output
    assert "real-value-123456" not in out and "ENV: ''" in out and "ENV READ-ONLY" in out
    assert "real-value-123456" in (tmp_path / ".env").read_text(encoding="utf-8")  # host file untouched


def test_root_filesystem_is_read_only_with_writable_tmp(tmp_path):
    ws, term = _terminal(tmp_path)
    ws.write_file("rootfs.py", "import pathlib, tempfile\n"
                               "try:\n    pathlib.Path('/planted').write_text('x'); print('ROOT WRITABLE')\n"
                               "except OSError as e:\n    print('ROOT ERRNO', e.errno)\n"
                               "with tempfile.NamedTemporaryFile() as f:\n    f.write(b'ok'); print('TMP OK')\n")
    result = term.run("python rootfs.py")
    # EROFS, not just EACCES: a non-root user could not write there anyway, the read-only mount is what is tested.
    assert result.ok and f"ROOT ERRNO {errno.EROFS}" in result.output and "TMP OK" in result.output


def test_pytest_runs_inside_the_container(tmp_path):
    ws, term = _terminal(tmp_path)
    ws.write_file("test_ok.py", "def test_ok(tmp_path):\n    (tmp_path / 'f').write_text('x')\n")
    result = term.run("python -m pytest -q")
    assert result.ok, result.output
