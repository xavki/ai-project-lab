"""Local web UI: `ai-lab ui`.

Standard library only. Security:
- binds to 127.0.0.1 only;
- rejects requests whose Host header is not localhost (DNS rebinding);
- every POST needs the per-process token embedded in the page (CSRF);
- files are served through the Workspace guard, so secrets and paths outside
  the workspace are never readable; API keys are never returned.
"""

from __future__ import annotations

import json
import secrets
import subprocess
import threading
import webbrowser
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from ..config import MODES, ROLES, load_settings
from ..errors import AILabError, ConfigurationError, SandboxError
from ..execution.workspace import Workspace
from ..orchestrator import Orchestrator, StateStore
from ..projects import DEFAULT_PROJECT, create_project, list_projects, validate_name
from .runner import BusyError, RunManager

STATIC = Path(__file__).parent / "static"
MAX_BODY = 1_000_000
MAX_FILE_CHARS = 200_000
UI_MODES = tuple(m for m in MODES if m != "debug")


class LabUI:
    """Application state shared by all request handlers: one RunManager per project,
    so different projects can run in parallel."""

    def __init__(self, home: Path | None):
        self.home = Path(home).resolve() if home else None
        self.token = secrets.token_urlsafe(24)
        self._runs: dict[str, RunManager] = {}
        self._lock = threading.Lock()

    def runs_for(self, project: str) -> RunManager:
        with self._lock:
            return self._runs.setdefault(project, RunManager())

    def view(self, project: str | None) -> ProjectView:
        name = validate_name(project or DEFAULT_PROJECT)
        return ProjectView(self.home, name, self.runs_for(name))

    def projects(self) -> list[dict]:
        base = load_settings(self.home)
        default_ws = load_settings(self.home, project=DEFAULT_PROJECT).workspace
        out = []
        for info in list_projects(base.root, base.root / "workspace", default_ws):
            runs = self._runs.get(info.name)
            state = StateStore(load_settings(self.home, project=info.name).state_dir).load()
            out.append({"name": info.name, "external": info.external, "workspace": str(info.workspace),
                        "running": runs.running if runs else None,
                        "pending": bool(runs and runs.pending), "status": state.status if state else None})
        return out

    def new_project(self, name: str) -> dict:
        from ..vcs import GitManager
        base = load_settings(self.home)
        info = create_project(base.root, base.root / "workspace", name)
        GitManager(info.workspace).ensure_repo()
        return {"ok": True, "name": info.name}


class ProjectView:
    """Everything the UI can read or do for one project."""

    def __init__(self, home: Path | None, project: str, runs: RunManager):
        self.home = home
        self.project = project
        self.runs = runs

    # ---------------------------------------------------------------- helpers
    def settings(self, mode: str | None = None):
        return load_settings(self.home, mode=mode, project=self.project)

    def orchestrator(self, mode: str | None) -> Orchestrator:
        return Orchestrator(self.settings(mode), confirm=self.runs.ask, out=self.runs.emit)

    def workspace(self) -> Workspace:
        return Workspace(self.settings().workspace)

    # ------------------------------------------------------------------ reads
    def state(self) -> dict:
        settings = self.settings()
        state = StateStore(settings.state_dir).load()
        pending = self.runs.pending
        return {
            "running": self.runs.running,
            "pending": {"id": pending.id, "question": pending.question} if pending else None,
            "state": asdict(state) if state else None,
            "max_iterations": settings.max_iterations,
            "workspace": str(settings.workspace),
            "project": self.project,
        }

    def history(self) -> list[dict]:
        history = StateStore(self.settings().state_dir).history
        runs = []
        for path in sorted(history.glob("run_*.json"), reverse=True)[:30]:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            phases = (data.get("roadmap") or {}).get("phases") or []
            runs.append({"run_id": data.get("run_id"), "goal": data.get("goal", ""), "status": data.get("status"),
                         "iterations": data.get("iteration", 0), "updated_at": data.get("updated_at"),
                         "phases_done": sum(p.get("status") == "completed" for p in phases),
                         "phases": len(phases)})
        return runs

    def project_docs(self) -> dict:
        """Planning documents, read through the Workspace guard: a symlinked `.project` (or document) that points
        outside the workspace, or at a protected file, is skipped instead of read."""
        ws = self.workspace()
        root = ws.root / ".project"
        docs: dict[str, str] = {}
        if root.is_symlink() or not root.is_dir():
            return docs
        for path in sorted(root.rglob("*.md")):
            if path.is_symlink():
                continue
            rel = path.relative_to(root).as_posix()
            try:
                text = ws.read_file(f".project/{rel}", MAX_FILE_CHARS)
            except SandboxError:
                continue
            if text is not None:
                docs[rel] = text
        return docs

    def roadmap_json(self) -> str | None:
        path = self.workspace().root / ".project" / "roadmap.json"
        return path.read_text(encoding="utf-8") if path.is_file() else None

    def files(self) -> list[dict]:
        ws = self.workspace()
        out = []
        for rel in ws.list_files():
            try:
                size = (ws.root / rel).stat().st_size
            except OSError:
                size = 0
            out.append({"path": rel, "size": size})
        return out

    def file(self, rel: str) -> str | None:
        return self.workspace().read_file(rel, MAX_FILE_CHARS)  # guard: no secrets, no escapes

    def commits(self) -> list[dict]:
        root = self.workspace().root
        if not (root / ".git").exists():
            return []
        proc = subprocess.run(["git", "-C", str(root), "log", "-50", "--format=%h%x1f%ad%x1f%s", "--date=format:%Y-%m-%d %H:%M"],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        rows = []
        for line in proc.stdout.splitlines():
            parts = line.split("\x1f")
            if len(parts) == 3:
                rows.append({"sha": parts[0], "date": parts[1], "subject": parts[2]})
        return rows

    def commit_diff(self, sha: str) -> str:
        if not sha.isalnum() or len(sha) > 40:
            raise ConfigurationError("invalid commit id")
        proc = subprocess.run(["git", "-C", str(self.workspace().root), "show", "--stat", "--patch", "--format=%H%n%s%n", sha],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
        return proc.stdout[:MAX_FILE_CHARS]

    def config(self) -> dict:
        from ..integrations.rtk import RtkOptimizer
        from ..knowledge import create_knowledge
        settings = self.settings()
        roles = {}
        for role in ROLES:
            try:
                cfg = settings.role(role)
                roles[role] = {"provider": cfg.primary.provider, "model": cfg.primary.model,
                               "fallbacks": [str(f) for f in cfg.fallbacks]}
            except ConfigurationError:
                roles[role] = None
        from ..skills import Guidance
        guidance, rtk = Guidance(settings), RtkOptimizer(settings.rtk_enabled)
        # *_enabled are the structured on/off state; the text fields are for display only.
        return {"roles": roles, "mode": settings.mode, "planning": settings.planning_enabled,
                "skills": guidance.status(), "ecc_enabled": guidance.ecc is not None,
                "security": settings.security_review,
                "rtk": rtk.status, "rtk_enabled": rtk.enabled,
                "knowledge": create_knowledge(settings, Workspace(settings.workspace)).status(),
                "auto_commit": settings.auto_commit_mode, "network": settings.network_enabled,
                "max_iterations": settings.max_iterations, "max_phase_retries": settings.max_phase_retries}

    def metrics(self) -> dict:
        from ..metrics import compute
        return compute(self.settings())

    def graph(self, question: str) -> dict:
        orch = self.orchestrator(None)
        orch.prepare("ui_graph")
        orch.knowledge.refresh()
        result = orch.knowledge.query(question, 1500)
        return {"source": result.source, "text": result.text, "files": result.files}

    # ---------------------------------------------------------------- actions
    def action(self, name: str, body: dict) -> dict:
        mode = body.get("mode") or None
        if mode is not None and mode not in UI_MODES:
            raise ConfigurationError(f"invalid mode {mode!r}")
        goal = (body.get("goal") or "").strip()
        if name == "plan":
            if not goal:
                raise ConfigurationError("write a goal first")
            self.runs.start("plan", lambda: self.orchestrator(mode).plan(goal))
        elif name == "run":
            if not goal:
                raise ConfigurationError("write a goal first")
            no_plan = bool(body.get("no_plan"))
            self.runs.start("run", lambda: self.orchestrator(mode).run(goal, use_planner=not no_plan))
        elif name == "execute":
            self.runs.start("execute plan", lambda: self.orchestrator(mode).run(None))
        elif name == "resume":
            self.runs.start("resume", lambda: self.orchestrator(mode).resume())
        elif name == "stop":
            StateStore(self.settings().state_dir).request_stop()
            self.runs.emit("stop requested: the run stops before its next iteration")
        elif name == "approve":
            approved = body.get("approved")
            if not isinstance(approved, bool):  # bool("false") is True: only a JSON boolean is an answer
                raise ConfigurationError("'approved' must be a JSON boolean (true or false)")
            if not self.runs.answer(int(body.get("id", -1)), approved):
                raise ConfigurationError("that approval is no longer pending")
        elif name == "roadmap":
            self._save_roadmap(body.get("roadmap", ""))
        else:
            raise ConfigurationError(f"unknown action {name!r}")
        return {"ok": True}

    def _save_roadmap(self, text: str) -> None:
        from ..planning import ProjectArtifacts, Roadmap
        if self.runs.running:
            raise BusyError("cannot edit the plan while a job is running")
        try:
            roadmap = Roadmap.from_dict(json.loads(text))
        except (json.JSONDecodeError, KeyError, TypeError) as exc:
            raise ConfigurationError(f"invalid roadmap JSON: {exc}") from None
        if not roadmap.phases:
            raise ConfigurationError("the roadmap needs at least one phase")
        ProjectArtifacts(self.workspace()).write_plan(roadmap)


class Handler(BaseHTTPRequestHandler):
    app: LabUI  # set by make_server
    server_version = "AIProjectLab"

    def log_message(self, fmt, *args):  # keep the terminal quiet
        pass

    # ---------------------------------------------------------------- plumbing
    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
        return host in ("127.0.0.1", "localhost", "::1")

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        self._send(status, json.dumps(data, ensure_ascii=False, default=str).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        self._json({"error": message}, status)

    # ------------------------------------------------------------------ routes
    def do_GET(self) -> None:
        if not self._host_ok():
            return self._error(HTTPStatus.FORBIDDEN, "invalid host")
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        app = self.app
        try:
            if url.path in ("/", "/index.html"):
                html = (STATIC / "index.html").read_text(encoding="utf-8").replace("__AI_LAB_TOKEN__", app.token)
                return self._send(200, html.encode("utf-8"), "text/html; charset=utf-8")
            if url.path == "/api/projects":
                return self._json(app.projects())
            view = app.view(query.get("project"))
            routes = {
                "/api/state": view.state,
                "/api/history": view.history,
                "/api/project": lambda: {"docs": view.project_docs(), "roadmap_json": view.roadmap_json()},
                "/api/files": view.files,
                "/api/commits": view.commits,
                "/api/config": view.config,
                "/api/metrics": view.metrics,
            }
            if url.path in routes:
                return self._json(routes[url.path]())
            if url.path == "/api/log":
                since = int(query.get("since", "0") or 0)
                return self._json({"lines": view.runs.lines_since(since)})
            if url.path == "/api/file":
                text = view.file(query.get("path", ""))
                return self._json({"content": text}) if text is not None else self._error(404, "not available")
            if url.path == "/api/commit":
                return self._json({"diff": view.commit_diff(query.get("sha", ""))})
            if url.path == "/api/graph":
                return self._json(view.graph(query.get("q", "")))
            return self._error(HTTPStatus.NOT_FOUND, "not found")
        except AILabError as exc:
            return self._error(HTTPStatus.BAD_REQUEST, str(exc))

    def do_POST(self) -> None:
        if not self._host_ok():
            return self._error(HTTPStatus.FORBIDDEN, "invalid host")
        if not secrets.compare_digest(self.headers.get("X-AI-Lab-Token", ""), self.app.token):
            return self._error(HTTPStatus.FORBIDDEN, "invalid token")
        url = urlparse(self.path)
        if not url.path.startswith("/api/action/"):
            return self._error(HTTPStatus.NOT_FOUND, "not found")
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_BODY:
            return self._error(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "body too large")
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._error(HTTPStatus.BAD_REQUEST, "invalid JSON body")
        try:
            name = url.path.removeprefix("/api/action/")
            if name == "new_project":
                return self._json(self.app.new_project(str(body.get("name", ""))))
            return self._json(self.app.view(body.get("project")).action(name, body))
        except BusyError as exc:
            return self._error(HTTPStatus.CONFLICT, str(exc))
        except AILabError as exc:
            return self._error(HTTPStatus.BAD_REQUEST, str(exc))


def make_server(home: Path | None, port: int = 8765) -> tuple[ThreadingHTTPServer, LabUI]:
    app = LabUI(home)
    handler = type("LabHandler", (Handler,), {"app": app})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    return server, app


def serve(home: Path | None, port: int = 8765, open_browser: bool = True) -> None:
    server, _ = make_server(home, port)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    print(f"AI Project Lab UI: {url}   (Ctrl+C to quit)", flush=True)
    if open_browser:
        threading.Timer(0.5, webbrowser.open, args=(url,)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
