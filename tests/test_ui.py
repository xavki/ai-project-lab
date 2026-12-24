"""Local web UI: security of the HTTP layer and the approval flow."""

import http.client
import json
import threading
import time

import pytest

from ai_lab.ui.runner import BusyError, RunManager
from ai_lab.ui.server import make_server


@pytest.fixture
def ui(lab_home):
    (lab_home / "workspace" / "project").mkdir(parents=True)
    ws = lab_home / "workspace" / "project"
    (ws / "app.py").write_bytes(b"print('hi')\n")
    (ws / ".env").write_text("API_KEY=supersecret-value\n", encoding="utf-8")
    (lab_home / "outside.txt").write_text("private", encoding="utf-8")
    server, app = make_server(lab_home, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server.server_address[1], app
    server.shutdown()
    server.server_close()


def request(port, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    payload = json.dumps(body).encode() if body is not None else None
    conn.request(method, path, body=payload, headers={"Content-Type": "application/json", **(headers or {})})
    res = conn.getresponse()
    data = res.read().decode("utf-8")
    conn.close()
    return res.status, data


def test_index_embeds_token_and_security_headers(ui):
    port, app = ui
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    conn.request("GET", "/")
    res = conn.getresponse()
    html = res.read().decode()
    assert res.status == 200 and app.token in html and "__AI_LAB_TOKEN__" not in html
    assert res.getheader("X-Frame-Options") == "DENY" and "default-src 'self'" in res.getheader("Content-Security-Policy")


def test_rejects_foreign_host_header(ui):
    port, _ = ui
    status, _ = request(port, "GET", "/api/state", headers={"Host": "evil.example.com"})
    assert status == 403


def test_post_requires_token(ui):
    port, app = ui
    assert request(port, "POST", "/api/action/stop", {})[0] == 403
    assert request(port, "POST", "/api/action/stop", {}, {"X-AI-Lab-Token": "wrong"})[0] == 403
    assert request(port, "POST", "/api/action/stop", {}, {"X-AI-Lab-Token": app.token})[0] == 200


def test_files_never_expose_secrets_or_escape_workspace(ui):
    port, _ = ui
    status, data = request(port, "GET", "/api/files")
    assert status == 200 and [f["path"] for f in json.loads(data)] == ["app.py"]
    assert json.loads(request(port, "GET", "/api/file?path=app.py")[1])["content"] == "print('hi')\n"
    for path in (".env", "../../outside.txt", "C:/Windows/win.ini", "/etc/passwd"):
        status, data = request(port, "GET", f"/api/file?path={path}")
        assert status in (400, 404) and "supersecret" not in data and "private" not in data, path


def test_config_has_no_secret_values(ui, lab_home):
    port, _ = ui
    (lab_home / ".env").write_text("RTK_ENABLED=false\nGRAPHIFY_ENABLED=false\nDEVELOPER_PROVIDER=groq\n"
                                   "DEVELOPER_MODEL=m\nGROQ_API_KEY=gsk_verysecretkey1234567890\n", encoding="utf-8")
    status, data = request(port, "GET", "/api/config")
    assert status == 200 and "gsk_verysecret" not in data
    assert json.loads(data)["roles"]["developer"] == {"provider": "groq", "model": "m", "fallbacks": []}


def test_invalid_mode_and_commit_id_are_rejected(ui):
    port, app = ui
    status, _ = request(port, "POST", "/api/action/plan", {"goal": "x", "mode": "debug; rm"}, {"X-AI-Lab-Token": app.token})
    assert status == 400
    assert request(port, "GET", "/api/commit?sha=HEAD;ls")[0] == 400


def test_roadmap_edit_validates_json(ui, lab_home):
    port, app = ui
    headers = {"X-AI-Lab-Token": app.token}
    assert request(port, "POST", "/api/action/roadmap", {"roadmap": "{not json"}, headers)[0] == 400
    good = {"goal": "g", "phases": [{"id": "01-x", "title": "X", "goal": "do x"}]}
    assert request(port, "POST", "/api/action/roadmap", {"roadmap": json.dumps(good)}, headers)[0] == 200
    assert (lab_home / "workspace" / "project" / ".project" / "phases" / "01-x" / "PLAN.md").is_file()


# ------------------------------------------------------------ run manager
def test_run_manager_approval_flow_and_busy():
    runs = RunManager()
    answers = []

    async def job():
        answers.append(runs.ask("Run npm install?"))

    runs.start("run", job)
    with pytest.raises(BusyError):
        runs.start("other", job)
    for _ in range(100):
        if runs.pending:
            break
        time.sleep(0.02)
    assert runs.pending and runs.pending.question == "Run npm install?"
    assert not runs.answer(runs.pending.id + 1, True)  # stale id
    assert runs.answer(runs.pending.id, True)
    runs.thread.join(5)
    assert answers == [True] and runs.running is None
    texts = [t for _, t in runs.lines_since(0)]
    assert any("approved by user" in t for t in texts)


def test_run_manager_reports_errors_without_crashing():
    runs = RunManager()

    async def job():
        raise RuntimeError("boom")

    runs.start("run", job)
    runs.thread.join(5)
    assert runs.running is None and any("boom" in t for _, t in runs.lines_since(0))


def test_rtk_and_ecc_state_are_structured_booleans(ui, lab_home, monkeypatch):
    from ai_lab.integrations.rtk import RtkOptimizer
    port, _ = ui
    data = json.loads(request(port, "GET", "/api/config")[1])
    assert data["rtk_enabled"] is False and data["ecc_enabled"] is False  # lab_home .env turns both off
    # The on/off state never depends on the wording of the status text (e.g. if it were translated).
    monkeypatch.setattr(RtkOptimizer, "__init__", lambda self, *a, **k: setattr(self, "enabled", True)
                        or setattr(self, "executable", "rtk"))
    monkeypatch.setattr(RtkOptimizer, "status", property(lambda self: "activado (rtk)"))
    assert json.loads(request(port, "GET", "/api/config")[1])["rtk_enabled"] is True
    from ai_lab.ui.server import STATIC
    html = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "c.rtk_enabled" in html and "c.ecc_enabled" in html
    assert 'startsWith("enabled")' not in html and 'includes("ECC")' not in html
