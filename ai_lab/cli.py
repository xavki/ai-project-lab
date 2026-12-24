"""`ai-lab` command line interface."""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
from pathlib import Path

from . import __version__
from .config import MODES, ROLES, Settings, load_settings
from .errors import AILabError, ConfigurationError
from .orchestrator import Orchestrator, StateStore

EXIT_BY_STATUS = {"completed": 0, "dry-run": 0, "planned": 0, "stopped": 3, "failed": 1, "error": 2}


def _settings(args: argparse.Namespace) -> Settings:
    overrides = {}
    if getattr(args, "max_iterations", None):
        overrides["MAX_ITERATIONS"] = str(args.max_iterations)
    return load_settings(getattr(args, "home", None), mode=getattr(args, "mode", None), overrides=overrides,
                         project=getattr(args, "project", None))


def _goal(args: argparse.Namespace) -> str | None:
    """Goal from the command line, or from a file (-f) for long prompts."""
    if getattr(args, "file", None):
        path = Path(args.file)
        if not path.is_file():
            raise ConfigurationError(f"goal file not found: {path}")
        return path.read_text(encoding="utf-8").strip() or None
    return " ".join(args.goal).strip() or None


def cmd_init(args: argparse.Namespace) -> int:
    root = Path(args.home or Path.cwd()).resolve()
    env, example = root / ".env", root / ".env.example"
    if not env.exists() and example.exists():
        shutil.copyfile(example, env)
        print(f"created {env} from .env.example - edit it to choose providers and add API keys")
    settings = load_settings(root)
    for d in (settings.workspace, settings.state_dir, settings.logs_dir):
        d.mkdir(parents=True, exist_ok=True)
    from .vcs import GitManager
    GitManager(settings.workspace).ensure_repo()
    print(f"workspace ready: {settings.workspace}")
    print('next: `ai-lab doctor` to check providers, then `ai-lab run "<goal>"`')
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    orchestrator = Orchestrator(_settings(args))
    state = asyncio.run(orchestrator.run(_goal(args), use_planner=not args.no_plan))
    return EXIT_BY_STATUS.get(state.status, 1)


def cmd_plan(args: argparse.Namespace) -> int:
    goal = _goal(args)
    if not goal:
        raise ConfigurationError('give a goal: ai-lab plan "..." or ai-lab plan -f goal.md')
    settings = _settings(args)
    state = asyncio.run(Orchestrator(settings).plan(goal))
    if state.status == "planned":
        print(f"\nplan saved in {settings.workspace / '.project'}")
        print("review/edit .project/roadmap.json if you want, then execute it with: ai-lab run")
    return EXIT_BY_STATUS.get(state.status, 1)


def cmd_resume(args: argparse.Namespace) -> int:
    state = asyncio.run(Orchestrator(_settings(args)).resume())
    return EXIT_BY_STATUS.get(state.status, 1)


def cmd_status(args: argparse.Namespace) -> int:
    settings = _settings(args)
    state = StateStore(settings.state_dir).load()
    if not state:
        print("no runs yet")
        return 0
    goal = state.goal if len(state.goal) <= 200 else state.goal[:200] + "..."
    reason = f" - {state.stop_reason[:300]}" if state.stop_reason else ""
    print(f"run:        {state.run_id}")
    print(f"goal:       {goal}")
    print(f"status:     {state.status}{reason}")
    print(f"iteration:  {state.iteration}/{settings.max_iterations}")
    print(f"last commit: {state.last_commit or '-'}")
    print(f"knowledge:  {state.knowledge or '-'} | rtk: {state.rtk or '-'}")
    if state.roadmap:
        from .planning import Roadmap
        roadmap = Roadmap.from_dict(state.roadmap)
        print(f"phases ({roadmap.planned_by}):")
        current = state.phase if state.status not in ("completed", "planned") else None
        for line in roadmap.overview(current).splitlines():
            print(f"  {line}")
    for it in state.iterations[-5:]:
        dev, tests, review = it.get("developer", {}), it.get("tests", {}), it.get("review", {})
        print(f"  #{it['iteration']} {it.get('phase', '')}: dev={dev.get('provider')}/{dev.get('model')} "
              f"tests={tests.get('passed')} review={review.get('approved')} score={review.get('score')} "
              f"commit={(it.get('commit') or '-')[:8]}")
        evaluation = it.get("evaluation")
        if evaluation:
            checks = " ".join(f"{c['name']}={c['status']}{'*' if c.get('blocking') else ''}"
                              for c in evaluation.get("checks", []))
            print(f"      evaluation {evaluation['status']} ({evaluation.get('mode')}): {checks}")
            for reason in evaluation.get("reasons", [])[:3]:
                print(f"        - {reason[:160]}")
    if state.errors:
        print(f"errors: {len(state.errors)} (last: {state.errors[-1]['type']}: {state.errors[-1]['message'][:200]})")
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    StateStore(_settings(args).state_dir).request_stop()
    print("stop requested: the run stops before its next iteration")
    return 0


def cmd_test(args: argparse.Namespace) -> int:
    orch = Orchestrator(_settings(args))
    orch.prepare("manual_test")
    report = orch.tests.run()
    print(json.dumps({"passed": report.passed, "commands": report.commands, "failures": report.failures,
                      "checks": [{k: v for k, v in ch.items() if k != "output"} for ch in report.checks]}, indent=2))
    if args.verbose:
        print(report.output)
    return 0 if report.passed else 1


def cmd_review(args: argparse.Namespace) -> int:
    from .agents import ReviewInput
    settings = _settings(args)
    state = StateStore(settings.state_dir).load()
    goal = args.goal or (state.goal if state else None)
    if not goal:
        raise ConfigurationError("no goal: pass --goal or run `ai-lab run` first")
    orch = Orchestrator(settings)
    orch.prepare("manual_review")
    orch.git.ensure_repo()
    report = orch.tests.run()
    review = asyncio.run(orch.reviewer.run(ReviewInput(
        goal, orch.redacted_diff(state.baseline_commit if state else None), report.summary(), report.output,
        orch.workspace.list_files())))
    print(json.dumps(review.to_dict(), indent=2, ensure_ascii=False))
    return 0 if review.approved else 1


def cmd_graph(args: argparse.Namespace) -> int:
    orch = Orchestrator(_settings(args))
    orch.prepare("manual_graph")
    print(f"knowledge layer: {orch.knowledge.status()}")
    orch.knowledge.refresh()
    question = " ".join(args.question).strip()
    if not question:
        print('index updated. Ask something: ai-lab graph "where is authentication handled"')
        return 0
    result = orch.knowledge.query(question, args.budget)
    print(result.text or "(no structural context)")
    if result.files:
        print("\nrelevant files: " + ", ".join(result.files))
    return 0


def cmd_projects(args: argparse.Namespace) -> int:
    from .projects import create_project, list_projects, unregister_project
    settings = _settings(args)
    root = settings.root
    workspaces = settings.root / "workspace"
    default_ws = load_settings(args.home, project="project").workspace
    if args.action == "new":
        if not args.name:
            raise ConfigurationError("usage: ai-lab projects new <name> [--path DIR]")
        info = create_project(root, workspaces, args.name, args.path)
        from .vcs import GitManager
        GitManager(info.workspace).ensure_repo()
        print(f"project '{info.name}' ready at {info.workspace}")
        print(f'use it with: ai-lab --project {info.name} run "<goal>"  (or pick it in the UI)')
        return 0
    if args.action == "remove":
        if not args.name:
            raise ConfigurationError("usage: ai-lab projects remove <name>")
        removed = unregister_project(root, args.name)
        print("unregistered (files were not touched)" if removed else "only registered external projects can be removed; "
              "workspace folders are never deleted by AI Project Lab")
        return 0 if removed else 1
    for info in list_projects(root, workspaces, default_ws):
        state = StateStore(load_settings(args.home, project=info.name).state_dir).load()
        status = f"{state.status} ({state.run_id})" if state else "no runs"
        print(f"  {info.name:<20} {'[external] ' if info.external else ''}{info.workspace}  - {status}")
    return 0


def cmd_rollback(args: argparse.Namespace) -> int:
    """Return the workspace to the pre-iteration checkpoint of the last iteration (PATCH_EDITING_ENABLED)."""
    from .vcs import GitManager
    settings = _settings(args)
    state = StateStore(settings.state_dir).load()
    point = next((it["pre_checkpoint"] for it in reversed(state.iterations if state else [])
                  if (it.get("pre_checkpoint") or {}).get("sha")), None)
    if point is None:
        raise ConfigurationError("no pre-iteration checkpoint recorded (they exist only with PATCH_EDITING_ENABLED=true)")
    print(f"this will restore {settings.workspace} to checkpoint {point['sha'][:8]} "
          "(files changed afterwards are reverted, files added afterwards are deleted; git history is kept)")
    if not args.yes and input("continue? [y/N] ").strip().lower() not in ("y", "yes", "s", "si", "sí"):
        print("cancelled")
        return 1
    result = GitManager(settings.workspace).restore_to(point["sha"])
    print(f"restored to {result['restored_to'][:8]}; removed: {', '.join(result['removed']) or 'none'}")
    return 0


def cmd_metrics(args: argparse.Namespace) -> int:
    from .metrics import compute
    m = compute(_settings(args))
    if args.json:
        print(json.dumps(m, indent=2, ensure_ascii=False))
        return 0
    pct = lambda v: "-" if v is None else f"{v * 100:.0f}%"  # noqa: E731
    r, ph, c = m["runs"], m["phases"], m["commands"]
    print(f"project {m['project']}: {r['total']} run(s), {r['completed']} completed (success {pct(r['success_rate'])})")
    print(f"phases: {ph['completed']} completed, first-pass approval {pct(ph['first_pass_rate'])}, "
          f"avg {ph['avg_iterations_per_phase'] or '-'} iteration(s)/phase")
    print(f"commands: {c['executed']} run ({c['failed']} failed, {c['via_rtk']} via RTK), "
          f"{c['denied']} denied, {c['asked']} asked")
    print(f"security: {m['security']['blocking_findings']} blocking finding(s), "
          f"{m['security']['unproven_discarded']} unproven discarded")
    print("providers:")
    for p in m["providers"]:
        tokens = f", tokens in/out {p['input_tokens']}/{p['output_tokens']}" if p["input_tokens"] or p["output_tokens"] else ""
        print(f"  {p['provider']:<32} {p['calls']} call(s), {p['failures']} failure(s), ok {pct(p['success_rate'])}, "
              f"avg {p['avg_seconds'] or '-'}s, fallback {p['fallback_calls']}{tokens}  [{', '.join(p['roles'])}]")
    return 0


def cmd_sandbox(args: argparse.Namespace) -> int:
    import subprocess
    from .execution.sandbox import DEFAULT_IMAGE, create_sandbox
    settings = _settings(args)
    if args.action == "status":
        print(create_sandbox(settings).status())
        return 0
    docker = shutil.which("docker")
    if not docker:
        raise ConfigurationError("Docker is not installed (https://www.docker.com/products/docker-desktop/)")
    dockerfile = Path(__file__).resolve().parent.parent / "docker" / "sandbox.Dockerfile"
    image = settings.get("SANDBOX_IMAGE", DEFAULT_IMAGE)
    print(f"building {image} from {dockerfile} ...", flush=True)
    return subprocess.run([docker, "build", "-t", image, "-f", str(dockerfile), str(dockerfile.parent)]).returncode


def cmd_mcp(args: argparse.Namespace) -> int:
    from .mcp_server import serve_stdio
    load_settings(args.home)  # fail early on a broken .env
    serve_stdio(Path(args.home) if args.home else None, allow_runs=args.allow_runs or None)
    return 0


def cmd_ui(args: argparse.Namespace) -> int:
    from .ui import serve
    load_settings(args.home)  # fail early on a broken .env
    serve(Path(args.home) if args.home else None, port=args.port, open_browser=not args.no_browser)
    return 0


def cmd_logs(args: argparse.Namespace) -> int:
    path = _settings(args).logs_dir / f"{args.category}.log"
    if not path.is_file():
        print(f"no {args.category} log yet")
        return 0
    for line in path.read_text(encoding="utf-8").splitlines()[-args.lines:]:
        print(line)
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    from .execution import Workspace
    from .integrations.rtk import RtkOptimizer
    from .knowledge import create_knowledge
    from .providers import ProviderFactory
    settings = _settings(args)
    problems = 0
    print(f"AI Project Lab {__version__} | mode={settings.mode} | workspace={settings.workspace}")
    print(f"git: {'ok' if shutil.which('git') else 'MISSING'} | rtk: {RtkOptimizer(settings.rtk_enabled).status} | "
          f"knowledge: {create_knowledge(settings, Workspace(settings.workspace)).status()} | "
          f"planning: {'on' if settings.planning_enabled else 'off'}")
    from .skills import Guidance
    print(f"skills: {Guidance(settings).status()} | security review: {settings.security_review}")
    from .execution.sandbox import create_sandbox
    try:
        print(f"sandbox: {create_sandbox(settings).status()}")
    except ConfigurationError as exc:
        problems += 1
        print(f"sandbox: PROBLEM: {exc}")

    async def check(label: str, provider_name: str, model: str | None) -> None:
        nonlocal problems
        try:
            status = await ProviderFactory.create(provider_name, settings).health()
            print(f"  {label:<12} {provider_name}:{model or '(default)'} -> {status}")
        except AILabError as exc:
            problems += 1
            print(f"  {label:<12} {provider_name}:{model or '(default)'} -> PROBLEM: {exc}")

    async def main() -> None:
        for role in ROLES:
            try:
                cfg = settings.role(role)
            except ConfigurationError:
                print(f"  {role:<12} (not configured)")
                continue
            await check(role, cfg.primary.provider, cfg.primary.model)
            for fb in cfg.fallbacks:
                await check("  fallback", fb.provider, fb.model)
        await capabilities()

    async def capabilities() -> None:
        """Only ENABLED capabilities are built and health-checked; disabled ones are not touched."""
        nonlocal problems
        from .capabilities import CAPABILITIES, Capability
        enabled = [n for n, spec in CAPABILITIES.items() if (settings.get(spec.flag, "false") or "").lower() == "true"]
        print(f"capabilities: {', '.join(enabled) or 'none enabled (all off by default)'}")
        for name in enabled:
            try:
                cap = Capability(name, settings)
            except ConfigurationError as exc:
                problems += 1
                print(f"  {name:<12} PROBLEM: {exc}")
                continue
            if cap.unavailable_reason:
                problems += 1
                print(f"  {name:<12} UNAVAILABLE: {cap.unavailable_reason}")
                continue
            role = settings.role(CAPABILITIES[name].role)
            await check(name, role.primary.provider, role.primary.model)
            for fb in role.fallbacks:
                await check("  fallback", fb.provider, fb.model)

    asyncio.run(main())
    return 1 if problems else 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--home", help="AI Project Lab directory (default: current dir or AI_LAB_HOME)")
    common.add_argument("-p", "--project", help="project name (default: 'project' or AI_LAB_PROJECT)")
    parser = argparse.ArgumentParser(prog="ai-lab", description="AI Project Lab - autonomous, provider-agnostic dev loop")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", parents=[common], help="create .env, workspace, state and logs").set_defaults(func=cmd_init)
    p = sub.add_parser("run", parents=[common], help="plan and execute a goal (no goal: execute the planned run)")
    p.add_argument("goal", nargs="*")
    p.add_argument("-f", "--file", help="read the goal from a text/markdown file")
    p.add_argument("--no-plan", action="store_true", help="skip the planner: single phase")
    p.add_argument("--mode", choices=MODES)
    p.add_argument("--max-iterations", type=int)
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("plan", parents=[common], help="only create the roadmap in .project/ (no code)")
    p.add_argument("goal", nargs="*")
    p.add_argument("-f", "--file", help="read the goal from a text/markdown file")
    p.add_argument("--mode", choices=MODES)
    p.set_defaults(func=cmd_plan)
    p = sub.add_parser("resume", parents=[common], help="continue the last run")
    p.add_argument("--mode", choices=MODES)
    p.add_argument("--max-iterations", type=int)
    p.set_defaults(func=cmd_resume)
    sub.add_parser("status", parents=[common], help="show the current run and its phases").set_defaults(func=cmd_status)
    sub.add_parser("stop", parents=[common], help="ask the running loop to stop").set_defaults(func=cmd_stop)
    p = sub.add_parser("test", parents=[common], help="detect and run the workspace tests")
    p.add_argument("-v", "--verbose", action="store_true")
    p.add_argument("--mode", choices=MODES)
    p.set_defaults(func=cmd_test)
    p = sub.add_parser("review", parents=[common], help="review the current workspace diff")
    p.add_argument("--goal")
    p.set_defaults(func=cmd_review)
    p = sub.add_parser("graph", parents=[common], help="update the knowledge index and optionally query it")
    p.add_argument("question", nargs="*")
    p.add_argument("--budget", type=int, default=1500, help="token budget for the answer")
    p.set_defaults(func=cmd_graph)
    p = sub.add_parser("logs", parents=[common], help="show recent log events")
    p.add_argument("category", nargs="?", default="system",
                   choices=["system", "agents", "commands", "tests", "review", "git"])
    p.add_argument("-n", "--lines", type=int, default=30)
    p.set_defaults(func=cmd_logs)
    sub.add_parser("doctor", parents=[common], help="check configuration and providers").set_defaults(func=cmd_doctor)
    p = sub.add_parser("projects", parents=[common], help="list, create or unregister projects")
    p.add_argument("action", nargs="?", choices=["list", "new", "remove"], default="list")
    p.add_argument("name", nargs="?")
    p.add_argument("--path", help="with 'new': register an existing repository instead of creating workspace/<name>")
    p.set_defaults(func=cmd_projects)
    p = sub.add_parser("sandbox", parents=[common], help="sandbox status, or build the Docker sandbox image")
    p.add_argument("action", nargs="?", choices=["status", "build"], default="status")
    p.set_defaults(func=cmd_sandbox)
    p = sub.add_parser("rollback", parents=[common], help="restore the workspace to the last pre-iteration checkpoint")
    p.add_argument("-y", "--yes", action="store_true", help="do not ask for confirmation")
    p.set_defaults(func=cmd_rollback)
    p = sub.add_parser("metrics", parents=[common], help="usage and quality metrics from the logs")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_metrics)
    p = sub.add_parser("mcp", parents=[common], help="run as an MCP server over stdio (for Claude Code, Gemini CLI...)")
    p.add_argument("--allow-runs", action="store_true",
                   help="also expose the tools with effects or cost (start_run, approve, resume, stop, create_project); "
                        "read-only by default (same as MCP_SERVER_ALLOW_RUNS=true)")
    p.set_defaults(func=cmd_mcp)
    p = sub.add_parser("ui", parents=[common], help="open the local web interface")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-browser", action="store_true", help="do not open the browser automatically")
    p.set_defaults(func=cmd_ui)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            # UTF-8 also when redirected to a file (Windows would default to cp1252 there).
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except AILabError as exc:
        print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
