"""The orchestrator: plan -> for each phase: research -> develop -> test -> checkpoint -> review -> verify."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

from ..agents import (
    DeveloperAgent,
    DeveloperResult,
    PlannerAgent,
    PlanningInput,
    ReviewerAgent,
    ReviewInput,
    ReviewResult,
    load_rules,
)
from ..agents.security import SecurityAgent, SecurityInput
from ..config import Settings
from ..editing import PatchResult, apply_patch, content_hash
from ..errors import (
    AgentOutputError,
    AILabError,
    ConfigurationError,
    ExecutionError,
    GitError,
    GraphError,
    PolicyDenied,
    ProviderError,
    SandboxError,
)
from ..evaluation import (
    EvaluationEngine,
    EvaluationInput,
    EvaluationPolicy,
    EvaluationReport,
    unavailable_sources,
)
from ..evaluation.criteria import REVIEW_SCHEMA_VERSION
from ..execution import CommandPolicy, TerminalExecutor, Workspace
from ..execution.sandbox import create_sandbox
from ..integrations.rtk import RtkOptimizer
from ..knowledge import KnowledgeResult, create_knowledge
from ..observability import EventLog, new_run_id
from ..planning import Phase, ProjectArtifacts, Roadmap
from ..providers import ProviderChain
from ..secret_guard import Redactor, redaction_note
from ..security import Finding, SecurityScanner, blocking
from ..security.dependencies import DependencyAuditor
from ..security.scanner import SECRET_RULES
from ..security.severity import invalid_findings
from ..skills import Guidance
from ..tools import MeteredLLM, ToolContext, ToolLoop, ToolRegistry, builtin_tools
from ..validation import TestReport, TestRunner
from ..vcs import GitManager
from ..vcs.infra import InfraArtifacts
from .context import ContextBuilder, Feedback
from .evaluator import evaluate
from .state import RunState, StateStore

STEPS = ("Research", "Development", "Tests", "Git checkpoint", "Review", "Verification")
DEVELOPER_INVALID_RETRIES = 1  # extra Developer calls in the same iteration after an empty/unusable reply
EMPTY_REPLY = "no changes: the reply has no FILE/PATCH/DELETE/COMMAND block"
PLANNER_RULES = ("architecture", "testing", "security")
DEVELOPER_RULES = ("coding", "testing", "security", "workspace")
REVIEWER_RULES = ("coding", "testing", "security")
RESUMABLE = ("planned", "running", "interrupted", "failed", "stopped", "error")


def echo(line: str) -> None:
    print(line, flush=True)  # flushed: progress stays live when output is redirected to a file


def default_confirm(question: str) -> bool:
    try:
        return input(f"{question} [y/N] ").strip().lower() in ("y", "yes", "s", "si", "sí")
    except EOFError:
        return False


class Orchestrator:
    """Central authority of a run. Agents, providers and tools are injected/replaceable."""

    def __init__(self, settings: Settings, *, planner: PlannerAgent | None = None,
                 developer: DeveloperAgent | None = None, reviewer: ReviewerAgent | None = None,
                 security: SecurityAgent | None = None,
                 confirm: Callable[[str], bool] | None = default_confirm, out: Callable[[str], None] = echo):
        self.settings = settings
        self.redactor = Redactor(settings.secret_values())
        self.store = StateStore(settings.state_dir, self.redactor)
        self.workspace = Workspace(settings.workspace)
        self.artifacts = ProjectArtifacts(self.workspace)
        self.out = out
        self.confirm = confirm
        self._planner = planner
        self._developer = developer
        self._reviewer = reviewer
        self._security = security
        self._phase_baseline: str | None = None  # read by the git_diff tool
        self.last_withheld: str | None = None  # where a secret blocked the last checkpoint
        self._mcp: Any = None  # McpClient, created on first use
        self._mcp_list: list = []
        self.log: EventLog | None = None

    # ------------------------------------------------------------------ setup
    def prepare(self, run_id: str) -> None:
        """Build logs, tools and guards for `run_id` (public so CLI commands can reuse them)."""
        s = self.settings
        self.log = EventLog(s.logs_dir, run_id, self.redactor, debug=s.mode == "debug")
        self.workspace.ensure()
        self.rtk = RtkOptimizer(s.rtk_enabled, s.rtk_required)
        policy = CommandPolicy(self.workspace.root, network_enabled=s.network_enabled, safe_mode=s.mode == "safe",
                               audit_network=s.dep_audit_network)
        self.sandbox = create_sandbox(s)
        self.terminal = TerminalExecutor(self.workspace, policy, self.sandbox, log=self.log, redactor=self.redactor,
                                         mode=s.mode, timeout=s.command_timeout, confirm=self.confirm, rtk=self.rtk)
        self.tests = TestRunner(self.workspace, self.terminal, self.log)
        self.git = GitManager(self.workspace.root, log=self.log,
                              author_name=s.get("GIT_AUTHOR_NAME", "AI Project Lab"),
                              author_email=s.get("GIT_AUTHOR_EMAIL", "ai-lab@localhost"))
        self.knowledge = create_knowledge(s, self.workspace)
        from ..capabilities import (
            Capabilities,  # only enabled capabilities are built (all off by default)
        )
        self.capabilities = Capabilities(s, self.log, self.redactor)
        self._precheck: Any = None  # security pre-scan result of the current iteration (if enabled)
        self.context = ContextBuilder(self.workspace, s.max_context_chars, self.redactor)
        self.context.show_hashes = s.patch_editing_enabled  # patches need the sha the model saw
        self.guidance = Guidance(s)
        self.evaluator = EvaluationEngine(EvaluationPolicy.from_settings(s), active=s.evaluation_engine_enabled)
        self.scanner = SecurityScanner(self.workspace)
        self.dependency_auditor = DependencyAuditor(self.workspace, self.terminal,
                                                    network_enabled=s.dep_audit_network or s.network_enabled,
                                                    min_severity=s.get("DEP_AUDIT_MIN_SEVERITY") or "high",
                                                    unknown_severity=s.get("DEP_AUDIT_UNKNOWN_SEVERITY") or "high")

    # Agents are built lazily so `ai-lab test` works without any provider configured.
    @property
    def planner(self) -> PlannerAgent:
        if self._planner is None:
            s = self.settings
            self._planner = PlannerAgent(ProviderChain("planner", s, self.log), load_rules(s.rules_dir, PLANNER_RULES))
        return self._planner

    @property
    def developer(self) -> DeveloperAgent:
        if self._developer is None:
            s = self.settings
            self._developer = DeveloperAgent(ProviderChain("developer", s, self.log),
                                             load_rules(s.rules_dir, DEVELOPER_RULES))
        return self._wrap_injected(self._developer, "developer", tools=self.tools_enabled)

    def _developer_llm(self):
        return self.developer.llm

    def _developer_system_chars(self) -> int:
        from ..agents.developer import SYSTEM_PROMPT
        dev = self.developer
        return len(SYSTEM_PROMPT) + len(dev.rules) + len(dev.guidance) + 64

    def _wrap_injected(self, agent, name: str, *, tools: bool = False):
        """Agents passed in (tests, embedding) get the same metering / tool loop as built ones."""
        if agent is not None and not getattr(agent, "_ai_lab_wrapped", False):
            agent._ai_lab_raw_llm = agent.llm
            agent.llm = self._llm(name, agent.llm, tools=tools)
            agent._ai_lab_wrapped = True
        return agent

    @property
    def tools_enabled(self) -> bool:
        return self.settings.context_mode == "hybrid" or self.settings.tool_calling_enabled

    def _llm(self, agent: str, chain, *, tools: bool = False):
        """Metering always (context_usage events); the tool-calling loop only when enabled."""
        s = self.settings
        if not tools:
            return MeteredLLM(chain, agent, log=self.log, chars_per_token=s.chars_per_token, mode=s.context_mode)
        ctx = ToolContext(self.workspace, git=self.git, knowledge=self.knowledge, tests=self.tests,
                          artifacts_root=self.workspace.root / ".project", redactor=self.redactor,
                          max_file_size=s.max_file_size)
        registry = ToolRegistry(ctx, authorize=self._authorize_tool, log=self.log, agent=agent)
        for tool in builtin_tools(phase_base=lambda: self._phase_baseline):
            registry.register(tool)
        for tool in self._mcp_tools():
            registry.register(tool)
        return ToolLoop(chain, registry, agent=agent, max_calls=s.max_tool_calls,
                        max_context_chars=int(s.max_context_tokens * s.chars_per_token),
                        chars_per_token=s.chars_per_token, log=self.log, mode=s.context_mode)

    def _mcp_tools(self) -> list:
        """External MCP tools (MCP_CLIENT_ENABLED). Connected once; a failing server is skipped and logged."""
        if not self.settings.mcp_client_enabled:
            return []
        if self._mcp is None:
            from ..mcp_client import McpClient, load_config
            path = Path(self.settings.get("MCP_CLIENT_CONFIG") or self.settings.root / "mcp_servers.json")
            self._mcp = McpClient(load_config(path), log=self.log)
            self._mcp_list = self._mcp.tools()
            for name, status in self._mcp.status.items():
                self.out(f"      MCP server {name}: {status}")
        return list(self._mcp_list)

    def close_mcp(self) -> None:
        """Stop the external MCP servers of this run (called when a run ends; a later run reconnects)."""
        if self._mcp is not None:
            self._mcp.close()
            # The Developer's tool loop holds the closed tools: unwrap it so a later run on this orchestrator
            # builds a new one (and reconnects).
            dev: Any = self._developer
            if dev is not None and getattr(dev, "_ai_lab_wrapped", False):
                dev.llm, dev._ai_lab_wrapped = dev._ai_lab_raw_llm, False
        self._mcp, self._mcp_list = None, []

    def _authorize_tool(self, tool, arguments: dict) -> bool:
        """Privileged tools: explicit allow-list (TOOL_AUTO_APPROVE) or the user's answer in interactive mode.
        External MCP tools act outside the workspace guard, command policy and sandbox, so in dry-run and safe
        modes a privileged one is denied before TOOL_AUTO_APPROVE is even considered."""
        if tool.name.startswith("mcp__") and self.settings.mode in ("dry-run", "safe"):
            return False
        if tool.name in self.settings.tool_auto_approve:
            return True
        if self.settings.mode == "interactive" and self.confirm is not None:
            return bool(self.confirm(f"The agent wants to run the privileged tool '{tool.name}' {arguments}. Allow?"))
        return False

    @property
    def reviewer(self) -> ReviewerAgent:
        if self._reviewer is None:
            s = self.settings
            self._reviewer = ReviewerAgent(ProviderChain("reviewer", s, self.log),
                                           load_rules(s.rules_dir, REVIEWER_RULES))
        return self._wrap_injected(self._reviewer, "reviewer")

    @property
    def security(self) -> SecurityAgent | None:
        """Optional: None when no SECURITY_PROVIDER is configured (static scan still runs)."""
        if self._security is None:
            s = self.settings
            try:
                chain = ProviderChain("security", s, self.log)
            except ConfigurationError:
                return None
            self._security = SecurityAgent(chain, load_rules(s.rules_dir, ("security",)))
        return self._wrap_injected(self._security, "security")

    # --------------------------------------------------------------- entrypoints
    async def plan(self, goal: str, *, use_planner: bool = True) -> RunState:
        """Create a run and its roadmap without executing it (status 'planned')."""
        state = self._new_state(goal)
        try:
            roadmap = await self._make_roadmap(state, use_planner)
        except (ProviderError, AILabError) as exc:
            state.record_error(type(exc).__name__, str(exc))
            return self._finish(state, "error", f"planning failed: {exc}")
        self._store_roadmap(state, roadmap)
        if self.settings.mode != "dry-run":
            self.artifacts.write_state(roadmap, state.run_id, "planned", None, 0)
        state.status = "planned"
        self.store.save(state)
        self.log.event("system", "run_planned", result=len(roadmap.phases), planned_by=roadmap.planned_by)
        return state

    async def run(self, goal: str | None = None, *, use_planner: bool = True) -> RunState:
        """Plan (unless a planned run exists and no goal is given) and execute."""
        if goal is None or not goal.strip():
            state = self.store.load()
            if state is None or state.status != "planned":
                raise AILabError("no planned run found: pass a goal or run `ai-lab plan` first")
            self.store.clear_stop()
            self.prepare(state.run_id)
            self._ensure_repo(state)
            edited = self.artifacts.load_roadmap()  # the user may have edited .project/roadmap.json
            if edited:
                self._store_roadmap(state, edited)
                self.store.save(state)  # ids given to hand-added criteria are persisted before anything uses them
            state.status = "running"
            self.store.acquire(state.run_id)
            self.out(f"Executing planned run {state.run_id}")
            return await self._execute(state)
        state = await self.plan(goal, use_planner=use_planner)
        if state.status != "planned":
            return state
        state.status = "running"
        return await self._execute(state)

    async def resume(self) -> RunState:
        state = self.store.load()
        if state is None:
            raise AILabError("there is no run to resume")
        if state.status not in RESUMABLE:
            raise AILabError(f"run {state.run_id} is already {state.status}")
        self.store.clear_stop()
        state.status, state.stop_reason, state.mode = "running", None, self.settings.mode
        self.store.acquire(state.run_id)
        self.prepare(state.run_id)
        self._ensure_repo(state)
        if state.roadmap is None:  # run created before planning existed
            self._store_roadmap(state, Roadmap.single_phase(state.goal))
        self.log.event("system", "run_resumed", iteration=state.iteration, phase=state.phase)
        self.out(f"Resuming {state.run_id} at phase {state.phase or '-'} after {state.iteration} iteration(s)")
        return await self._execute(state)

    # --------------------------------------------------------------- planning
    def _new_state(self, goal: str) -> RunState:
        if not goal.strip():
            raise AILabError("goal is empty")
        self.store.clear_stop()
        state = RunState(run_id=new_run_id(self.store.history), goal=goal.strip(), mode=self.settings.mode)
        self.store.acquire(state.run_id)  # marks this process as the owner while the run is active
        self.prepare(state.run_id)
        if self.settings.mode != "dry-run":
            self.git.ensure_repo()
            state.baseline_commit = self.git.head()
        state.knowledge, state.rtk = self.knowledge.status(), self.rtk.status
        self.log.event("system", "run_started", result=state.mode, goal=state.goal,
                       knowledge=state.knowledge, rtk=state.rtk)
        self.out(f"Run {state.run_id} | mode={state.mode} | knowledge={self.knowledge.name} | rtk={self.rtk.status}")
        return state

    async def _make_roadmap(self, state: RunState, use_planner: bool) -> Roadmap:
        s = self.settings
        self.out("\n[Planning]")
        if not (s.planning_enabled and use_planner):
            self.out("      planning disabled: single phase")
            return Roadmap.single_phase(state.goal)
        try:
            planner = self.planner
        except ConfigurationError as exc:
            self.out(f"      no planner configured ({exc}): single phase")
            return Roadmap.single_phase(state.goal)
        files = self.workspace.list_files()
        knowledge = self._query_knowledge(state.goal, refresh=True) if files else KnowledgeResult()
        try:
            roadmap = await planner.run(PlanningInput(state.goal, files, knowledge.text))
        except AgentOutputError as exc:
            state.record_error("AgentOutputError", f"planner: {exc}")
            self.out(f"      planner reply unusable ({exc}): single phase")
            return Roadmap.single_phase(state.goal)
        if s.mode != "dry-run":
            self.artifacts.write_plan(roadmap, self._context_summary(files, knowledge))
        self._print_roadmap(roadmap)
        return roadmap

    # -------------------------------------------------------------- execution
    async def _execute(self, state: RunState) -> RunState:
        roadmap = Roadmap.from_dict(state.roadmap)
        self._ensure_criteria_ids(state, roadmap)
        try:
            while state.phase_index < len(roadmap.phases):
                phase = roadmap.phases[state.phase_index]
                if phase.status in ("pending", "failed"):
                    self._start_phase(state, roadmap, phase)
                outcome = await self._run_phase(state, roadmap, phase)
                if outcome is not None:
                    return outcome
                state.phase_index += 1
                state.feedback = None
                self._save(state, roadmap, None)
            done = len(roadmap.phases)
            self._final_report(state, roadmap)
            return self._finish(state, "completed", f"all {done} phase(s) completed", roadmap)
        except ProviderError as exc:
            # Infrastructure problem, not a problem with the generated code.
            state.record_error("ProviderError", str(exc))
            return self._finish(state, "error", f"provider failure: {exc}", roadmap)
        except (GitError, ExecutionError) as exc:
            state.record_error(type(exc).__name__, str(exc))
            return self._finish(state, "error", str(exc), roadmap)
        except AILabError as exc:  # e.g. ConfigurationError: fix .env, then `ai-lab resume`
            state.record_error(type(exc).__name__, str(exc))
            return self._finish(state, "error", f"{type(exc).__name__}: {exc}", roadmap)
        except KeyboardInterrupt:
            return self._finish(state, "stopped", "interrupted", roadmap)
        finally:
            self.close_mcp()

    def _start_phase(self, state: RunState, roadmap: Roadmap, phase: Phase) -> None:
        retrying = phase.status == "failed"  # resumed after running out of retries: new budget, same feedback
        phase.status, phase.iterations = "in_progress", 0
        state.phase = phase.id
        if not (retrying and state.phase_baseline):
            state.phase_baseline = self.git.head() if self.git.is_repo() else None
        if not retrying:
            state.feedback = None
        if self.settings.security_review == "phase" and self.settings.mode != "dry-run":
            self._dependency_baseline(state)
        self.out(f"\n##### Phase {state.phase_index + 1}/{len(roadmap.phases)}: {phase.id} - {phase.title}")
        self.log.event("system", "phase_started", phase_id=phase.id)
        if self.settings.mode != "dry-run":
            self.artifacts.write_state(roadmap, state.run_id, "running", phase.id, state.iteration)
        state.roadmap = roadmap.to_dict()
        self.store.save(state)  # not _save(): it would drop the feedback kept for a retried phase

    async def _run_phase(self, state: RunState, roadmap: Roadmap, phase: Phase) -> RunState | None:
        """Iterate on one phase. Returns None when approved, or the finished state otherwise."""
        s = self.settings
        state.phase = phase.id
        self.log.phase = phase.id
        brief = phase.brief(roadmap.requirement_map)
        feedback = Feedback(**state.feedback) if state.feedback else None
        max_phase_iterations = s.max_phase_retries + 1
        while True:
            if self.store.stop_requested():
                return self._finish(state, "stopped", "stop requested by user", roadmap)
            if phase.iterations >= max_phase_iterations:
                phase.status = "failed"
                return self._finish(state, "failed", f"phase {phase.id} not approved after {phase.iterations} "
                                                     f"iteration(s) (MAX_PHASE_RETRIES={s.max_phase_retries})", roadmap)
            if state.iteration >= s.max_iterations:
                return self._finish(state, "failed", f"reached MAX_ITERATIONS={s.max_iterations}", roadmap)
            state.iteration += 1
            phase.iterations += 1
            self.out(f"\n=== {phase.id} | iteration {phase.iterations}/{max_phase_iterations} "
                     f"(total {state.iteration}/{s.max_iterations}) ===")
            record: dict = {"iteration": state.iteration, "phase": phase.id, "started_at": time.time()}
            state.iterations.append(record)

            # 1. research / structural context
            question = f"{phase.title}. {phase.goal}. " + " ".join(phase.acceptance_criteria)[:400]
            knowledge = self._query_knowledge(question, refresh=True)
            self._step(1, f"{knowledge.source}: {len(knowledge.files)} relevant file(s)"
                          f"{', with feedback' if feedback else ''}")
            if phase.iterations == 1 and s.mode != "dry-run":
                self.artifacts.write_research(phase, knowledge.source, knowledge.text, knowledge.files)
            record["skills"] = self._apply_guidance(state.goal, brief, feedback)
            research_ctx, summary_ctx = await self._auxiliary_context(state, phase, brief, knowledge, feedback, record)
            self.developer.patch_editing = s.patch_editing_enabled
            self._phase_baseline = state.phase_baseline
            if s.context_mode == "hybrid":
                total = int(s.max_context_tokens * s.chars_per_token)
                reserved = self._developer_system_chars() + 3000  # system prompt + tool instructions
                built = self.context.build_hybrid(
                    state.goal, feedback, phase.iterations, phase_brief=brief,
                    roadmap_overview=roadmap.overview(phase.id), knowledge=knowledge,
                    budget_chars=max(4000, total - reserved), max_files=s.max_context_files,
                    research=research_ctx, summary=summary_ctx)
                prompt = built.text
                record["context"] = {"mode": "hybrid", "chars": built.chars, "budget_chars": built.budget_chars,
                                     "trimmed": built.trimmed}
            else:
                prompt = self.context.build(state.goal, feedback, phase.iterations, phase_brief=brief,
                                            roadmap_overview=roadmap.overview(phase.id), knowledge=knowledge,
                                            research=research_ctx, summary=summary_ctx)
                record["context"] = {"mode": "legacy", "chars": len(prompt),
                                     "files_included": self.context.last_files_included}
                if isinstance(self._developer_llm(), MeteredLLM):
                    self._developer_llm().files_loaded = self.context.last_files_included
            if self.log:
                self.log.event("agents", "context_build", agent="developer", **record["context"])

            # 2. development
            self._step(2, "developer is working")
            dev, invalid = await self._develop(state, phase, prompt, record)
            if dev is None:  # empty/unusable after every retry: never a no-op that tests/review could approve
                phase.status = "failed"
                return self._finish(state, "failed", f"invalid_agent_response: {invalid}", roadmap)
            record["developer"] = dev.to_dict()
            self.log.event("agents", "developer_result", agent="developer", provider=dev.provider,
                           model=dev.model, result=dev.summary, files=[f.path for f in dev.files],
                           commands=dev.commands)
            self.out(f"      {dev.summary}  [{dev.provider}/{dev.model}]")

            if s.mode == "dry-run":
                self._print_plan(dev)
                return self._finish(state, "dry-run", "dry-run: no files were modified", roadmap)

            if s.patch_editing_enabled:  # the reply is never empty here: this iteration will mutate something
                record["pre_checkpoint"] = self._pre_iteration_checkpoint()
            feedback = self._apply(dev)
            if dev.patches:
                record["patches"] = await self._apply_patches(dev, feedback)

            # 3. tests
            self._step(3, "running tests")
            report = self.tests.run()
            record["tests"] = {"passed": report.passed, "commands": report.commands, "failures": report.failures[:20]}
            self.out(f"      {report.summary()}")
            tests_block = (s.require_green_tests and report.passed is False) or \
                          (s.require_tests and report.passed is None)

            # 4. git checkpoint
            if s.auto_commit_mode == "iteration" or (s.auto_commit_mode == "checkpoint" and not tests_block):
                self._step(4, "creating checkpoint")
                record["commit"] = self._checkpoint(dev.summary if not tests_block else f"wip: {dev.summary}")
                if self.last_withheld:
                    record["checkpoint_withheld"] = self.last_withheld
            else:
                self._step(4, f"skipped (AUTO_COMMIT_MODE={s.auto_commit_mode}{', tests not green' if tests_block else ''})")

            if tests_block:
                feedback.test_failures = report.failures or ["No automated tests found. Add tests for this phase."]
                feedback.test_output = report.output
                if report.passed is False:
                    await self._debug_failure(state, phase, brief, record, report, feedback)
                self._step(5, "skipped: tests must pass before review")
                self._record_evaluation(state, phase, record, report, None)
                await self._write_iteration_summary(state, phase, record, report, None,
                                                    ["tests are failing" if report.passed is False else
                                                     "no automated tests were found"],
                                                    "make the failing/missing tests pass before review",
                                                    "tests_blocked")
                self._save(state, roadmap, feedback)
                continue

            # 5. review (only this phase's diff)
            self._step(5, "reviewer is checking the work")
            self._precheck = await self._security_precheck(state, brief, record)
            review: ReviewResult | None = None
            reviewer_down = False
            try:
                review = await self.reviewer.run(ReviewInput(
                    goal=state.goal, diff=self.redacted_diff(state.phase_baseline), test_summary=report.summary(),
                    test_output=report.output, files=self.workspace.list_files(), phase_brief=brief,
                    security_signals=self._precheck.for_reviewer() if self._precheck else ""))
            except (AgentOutputError, ProviderError) as exc:  # Reviewer UNAVAILABLE: never a PASS, security still runs
                reviewer_down = isinstance(exc, ProviderError)
                kind = "provider unavailable" if reviewer_down else "unusable reply"
                state.record_error(type(exc).__name__, f"reviewer: {exc}")
                record["review_unavailable"] = {"kind": kind, "reason": str(exc)[:300]}
                if self.log:
                    self.log.event("review", "review_unavailable", agent="reviewer", result=kind,
                                   error=str(exc)[:300])
                self.out(f"      reviewer unavailable ({kind}); security and evaluation still run")
            if review is not None:
                self._resolve_criteria(phase, review)
                record["review"] = review.to_dict()
                self.log.event("review", "review_result", agent="reviewer", provider=review.provider,
                               model=review.model, result=review.approved, score=review.score,
                               summary=review.summary, issues=[asdict(i) for i in review.issues])
                self.out(f"      approved={review.approved} score={review.score} issues={len(review.issues)}  "
                         f"[{review.provider}/{review.model}]")
            judged = review or ReviewResult(False, None, "reviewer unavailable: "
                                            + record["review_unavailable"]["kind"])

            # 6. verification. Security is independent of the review: every source runs whenever the tests pass,
            # so a rejected or unavailable review never hides a finding nor turns security into PASS.
            unresolved = [p["path"] for p in record.get("patches", []) if not p["ok"]]
            allow_unverified = self.evaluator.policy.allow_unverified
            security_findings: list[Finding] = []
            if s.security_review == "phase":
                security_findings = await self._security_gate(state, phase, brief, record)
            verdict = evaluate(judged, report, require_green_tests=s.require_green_tests,
                               require_tests=s.require_tests, checks_blocking=s.checks_blocking,
                               security_blocking=blocking(security_findings), unresolved_patches=unresolved,
                               security_invalid=invalid_findings(security_findings),
                               security_unavailable=unavailable_sources(record.get("security")),
                               allow_unverified=allow_unverified)
            record["verdict"] = asdict(verdict)
            evaluation = self._record_evaluation(state, phase, record, report, review)
            approved = (evaluation.passed if self.evaluator.active else verdict.approved) and review is not None
            reasons = evaluation.reasons if self.evaluator.active else verdict.reasons
            if approved and review is not None:  # closing needs a real review: review PASS and security PASS
                self._step(6, f"phase {phase.id} APPROVED")
                following = roadmap.phases[state.phase_index + 1].id \
                    if state.phase_index + 1 < len(roadmap.phases) else None
                await self._write_iteration_summary(state, phase, record, report, review, [],
                                                    f"phase approved; next phase: {following or '(none: final)'}",
                                                    "approved")
                self._complete_phase(state, roadmap, phase, review, record)
                return None
            self._step(6, "changes requested: " + "; ".join(reasons)[:500])
            await self._write_iteration_summary(state, phase, record, report, review, reasons,
                                                "address the known issues above, then re-run the tests",
                                                "changes_requested")
            feedback = self._feedback_from_review(feedback, judged, reasons)
            feedback.review_issues += [
                {"severity": f.severity, "category": "security", "file": f.file, "line": f.line or None,
                 "description": f"{f.description} (evidence: {f.evidence})", "suggested_fix": f.suggested_fix}
                for f in blocking(security_findings) + invalid_findings(security_findings)]
            self._save(state, roadmap, feedback)
            if reviewer_down:  # every provider of the Reviewer failed: security/evaluation are recorded, fail fast
                return self._finish(state, "error", "reviewer unavailable: "
                                    + record["review_unavailable"]["reason"], roadmap)

    async def _develop(self, state: RunState, phase: Phase, prompt: str, record: dict) -> tuple[Any, str]:
        """(usable Developer reply, "") or (None, why). An empty or unparseable reply is an invalid_agent_response:
        retried in the same iteration up to DEVELOPER_INVALID_RETRIES times, never treated as a successful no-op.
        Dry-run keeps any parseable reply (it only prints the plan)."""
        retries = _non_negative_int(self.settings.get("DEVELOPER_INVALID_RETRIES"), DEVELOPER_INVALID_RETRIES)
        attempt_prompt, reason = prompt, ""
        for attempt in range(retries + 1):
            provider = model = None
            try:
                dev = await self.developer.run(attempt_prompt)
            except AgentOutputError as exc:
                state.record_error("AgentOutputError", str(exc))
                reason = f"unparseable reply: {str(exc)[:200]}"
            else:
                if not dev.is_empty or self.settings.mode == "dry-run":
                    return dev, ""
                provider, model, reason = dev.provider, dev.model, EMPTY_REPLY
            entry = {"provider": provider, "model": model, "iteration": phase.iterations, "retry": attempt + 1,
                     "reason": reason}
            record.setdefault("developer_retries", []).append(entry)
            if self.log:
                self.log.event("agents", "developer_invalid_response", agent="developer", result="invalid_agent_response",
                               provider=provider, model=model, iteration=phase.iterations, retry=attempt + 1,
                               reason=reason)
            more = attempt < retries
            self.out(f"      invalid developer reply ({reason})" + ("; retrying" if more else ""))
            attempt_prompt = (f"{prompt}\n\n# YOUR PREVIOUS REPLY WAS UNUSABLE\n{reason}. Reply again with the "
                              "required blocks (FILE / PATCH / DELETE / COMMAND) that implement the change.")
        return None, f"developer returned no usable changes after {retries + 1} attempt(s) ({reason})"

    def _complete_phase(self, state: RunState, roadmap: Roadmap, phase: Phase, review: ReviewResult,
                        record: dict) -> None:
        phase.status = "completed"
        phase.verification = review.summary
        commit = record.get("commit")
        self.artifacts.write_verification(phase, review.to_dict(), record.get("tests", {}), commit,
                                          record.get("security"), record.get("evaluation"))
        next_phase = roadmap.phases[state.phase_index + 1].id if state.phase_index + 1 < len(roadmap.phases) else None
        self.artifacts.write_state(roadmap, state.run_id, "running" if next_phase else "completed",
                                   next_phase, state.iteration)
        if self.settings.auto_commit_mode != "disabled":
            record["phase_commit"] = self._checkpoint(f"complete phase {phase.id}")
        self._refresh_knowledge()
        self.log.event("system", "phase_completed", phase_id=phase.id, iterations=phase.iterations)

    def redacted_diff(self, base: str | None) -> str:
        """The diff agents see: secret values replaced by [REDACTED], with a note when that happened."""
        diff, count = self.redactor.apply(self.git.diff(base))
        if count:
            if self.log:
                self.log.event("review", "diff_redacted", result=count)
            return redaction_note(count, "diff") + diff
        return diff

    # ------------------------------------------------------------ evaluation
    def _evaluation(self, state: RunState, phase: Phase, record: dict, report: TestReport,
                    review: ReviewResult | None) -> EvaluationReport:
        s = self.settings
        repo = self.git.is_repo()
        return self.evaluator.evaluate(EvaluationInput(
            tests=report.to_dict(), review=review.to_dict() if review else None,
            acceptance_criteria=[{"id": cid, "text": text} for cid, text in phase.criteria()],
            security=record.get("security"),
            security_enabled=s.security_review == "phase", commit=record.get("commit"),
            auto_commit_mode=s.auto_commit_mode, git_available=repo,
            phase_changed_files=len(self.git.changed_files(state.phase_baseline)) if repo else None,
            dry_run=s.mode == "dry-run",
            unresolved_patches=[p["path"] for p in record.get("patches", []) if not p["ok"]],
            review_unavailable=(record.get("review_unavailable") or {}).get("kind", "")))

    def _record_evaluation(self, state: RunState, phase: Phase, record: dict, report: TestReport,
                           review: ReviewResult | None) -> EvaluationReport:
        """Compute, persist (iteration + phase state) and show the EvaluationEngine report."""
        evaluation = self._evaluation(state, phase, record, report, review)
        record["evaluation"] = evaluation.to_dict()
        phase.evaluation = record["evaluation"]
        if self.log:
            self.log.event("review", "evaluation", result=evaluation.status.value, mode=evaluation.mode,
                           reasons=evaluation.reasons, checks={c.name: c.status.value for c in evaluation.checks})
        self.out(f"      evaluation: {evaluation.summary()}")
        return evaluation

    # ------------------------------------------------- skills / security / report
    def _apply_guidance(self, goal: str, brief: str, feedback: Feedback | None) -> list[str]:
        """Select skills for this iteration (problems can pull in e.g. the debugging skill)."""
        files = self.workspace.list_files()
        problems = " ".join((feedback.test_failures + [i.get("description", "") for i in feedback.review_issues])
                            if feedback else [])
        text = f"{goal}\n{brief}\n{problems}"
        names: list[str] = []
        for role in ("developer", "reviewer"):
            try:
                agent = getattr(self, role)
            except ConfigurationError:  # e.g. dry-run without a reviewer configured
                continue
            agent.guidance, chosen = self.guidance.for_role(role, text, files)
            names += [n for n in chosen if n not in names]
        return names

    async def _security_gate(self, state: RunState, phase: Phase, brief: str, record: dict) -> list[Finding]:
        """Four independent sources: static scanner | secret detection | dependency audit | AI review.
        Runs whatever the review said; record["security"]["status"] is PASS / FAIL / UNAVAILABLE."""
        self._step(6, "security review")
        changed = self.git.changed_files(state.phase_baseline)
        scanned = self.scanner.scan(changed)
        secrets = [f for f in scanned if f.rule in SECRET_RULES]
        static = [f for f in scanned if f.rule not in SECRET_RULES]
        sources = [self._source("static", static, f"{len(changed)} changed file(s) scanned"),
                   self._source("secrets", secrets, f"{len(changed)} changed file(s) scanned")]
        findings = static + secrets

        deps = self.dependency_auditor.audit(state.dep_audit_baseline)
        findings += deps.findings
        sources.append({"source": "dependencies", "status": deps.status, "detail": deps.detail,
                        "findings": len(deps.findings),
                        "preexisting": sum(f.preexisting for f in deps.findings)})
        pre = self._precheck  # OLLAMA_SECURITY_PRECHECK_ENABLED: verified signals + reviewer-confirmed candidates
        if pre is not None:
            if pre.ok:  # candidates count only if the Reviewer independently reported them (same file/lines)
                pre.confirm((record.get("review") or {}).get("issues") or [])
                record["precheck"] = pre.record()
                if self.log:
                    self.log.event("review", "security_precheck_review", agent="security_precheck",
                                   result=len(pre.confirmed), **pre.metrics())
            findings += pre.all_findings()
            sources.append(self._source("precheck", pre.all_findings(), pre.source()["detail"]) if pre.ok
                           else pre.source())

        info: dict = {"static": len(scanned), "files": len(changed)}
        agent = self.security
        if agent is None:
            sources.append({"source": "ai", "status": "SKIPPED", "detail": "no SECURITY_PROVIDER configured",
                            "findings": 0})
        else:
            agent.guidance, _ = self.guidance.for_role("security", f"{state.goal}\n{brief}", changed)
            try:
                result = await agent.run(SecurityInput(state.goal, brief, self.redacted_diff(state.phase_baseline), scanned))
                findings += result.findings
                info.update(agent_findings=len(result.findings), discarded=result.discarded,
                            provider=result.provider, model=result.model, summary=result.summary)
                unverified = sum(not f.verified for f in result.findings)
                source = self._source("ai", result.findings, f"{result.provider}/{result.model}; "
                                      f"{result.discarded} discarded without evidence, {unverified} unverified")
                sources.append(source)
            except (ProviderError, ConfigurationError, AgentOutputError) as exc:
                if self.settings.security_required:
                    raise
                info["agent_error"] = str(exc)[:300]
                sources.append({"source": "ai", "status": "UNAVAILABLE", "detail": f"{type(exc).__name__}: "
                                f"{str(exc)[:200]}", "findings": 0})
                self.out(f"      security agent unavailable ({type(exc).__name__}); other sources only")
        info["sources"] = sources
        info["findings"] = [f.to_dict() for f in findings]
        info["blocking"] = len(blocking(findings))
        info["invalid"] = len(invalid_findings(findings))
        info["status"] = ("FAIL" if info["blocking"] or any(s["status"] == "FAIL" for s in sources) else
                          "UNAVAILABLE" if info["invalid"] or unavailable_sources(info) else "PASS")
        record["security"] = info
        self.out("      sources: " + ", ".join(f"{s['source']}={s['status']}" for s in sources))
        self.log.event("review", "security_result", agent="security", result=info["blocking"],
                       findings=info["findings"][:30], discarded=info.get("discarded"))
        self.out(f"      security: {len(findings)} finding(s), {info['blocking']} blocking"
                 + (f", {info['discarded']} unproven discarded" if info.get("discarded") else ""))
        return findings

    @staticmethod
    def _source(name: str, findings: list[Finding], detail: str) -> dict:
        blocked, invalid = blocking(findings), invalid_findings(findings)
        # A finding whose severity was not recognized is not verified: the source cannot PASS.
        return {"source": name, "status": "FAIL" if blocked else "UNAVAILABLE" if invalid else "PASS",
                "detail": detail, "findings": len(findings), "blocking": len(blocked), "invalid": len(invalid)}

    def _dependency_baseline(self, state: RunState) -> None:
        """Vulnerabilities present when a phase starts are 'preexisting' (not blocking) for that phase."""
        result = self.dependency_auditor.audit()
        state.dep_audit_baseline = result.keys() if result.status in ("PASS", "FAIL") else None
        if result.status in ("PASS", "FAIL"):
            self.out(f"      dependency baseline: {len(state.dep_audit_baseline or [])} known vulnerability(ies)")

    def _final_report(self, state: RunState, roadmap: Roadmap) -> None:
        """Final verification of the whole project: tests + checks + full static scan -> REPORT.md."""
        if self.settings.mode == "dry-run":
            return
        self.out("\n[Final verification]")
        report = self.tests.run()
        findings = self.scanner.scan()
        commits = self.git.log_lines(30).splitlines() if self.git.is_repo() else []
        dependency = self.dependency_auditor.audit().to_dict() if self.settings.security_review == "phase" else None
        self.artifacts.write_report(roadmap, state, report.to_dict(), [f.to_dict() for f in findings], commits,
                                    knowledge=self.knowledge.status(), skills=self.guidance.status(),
                                    dependency=dependency)
        if dependency:
            self.out(f"      dependency audit: {dependency['status']} - {dependency['detail'][:160]}")
        self.out(f"      {report.summary()} | security findings: {len(findings)} "
                 f"({len(blocking(findings))} critical/high)")
        if self.settings.auto_commit_mode != "disabled":
            self._checkpoint("final verification report")

    # ---------------------------------------------------------------- helpers
    def _ensure_repo(self, state: RunState) -> None:
        if self.settings.mode != "dry-run":
            self.git.ensure_repo()
            state.knowledge, state.rtk = self.knowledge.status(), self.rtk.status

    def _query_knowledge(self, question: str, *, refresh: bool) -> KnowledgeResult:
        if refresh:
            self._refresh_knowledge()
        try:
            return self.knowledge.query(question, self.settings.graph_context_tokens)
        except GraphError as exc:
            if self.settings.graphify_required:
                raise
            self.log.event("system", "knowledge_failed", result=str(exc))
            return KnowledgeResult(source=f"{self.knowledge.name} (unavailable)")

    def _refresh_knowledge(self) -> None:
        try:
            self.knowledge.refresh()
        except GraphError as exc:
            if self.settings.graphify_required:
                raise
            self.log.event("system", "knowledge_refresh_failed", result=str(exc))

    # ------------------------------------------------------- patch editing (C1)
    def _pre_iteration_checkpoint(self) -> dict:
        """ONE checkpoint per iteration, before the first mutation. Records exactly what it protects."""
        if not self.git.is_repo():
            return {"sha": None, "protected": []}
        # Infrastructure artifacts (.project/ and files still exactly as AI Project Lab generated them, e.g.
        # .graphifyignore) go into the iteration checkpoint: only other uncommitted files are "pending work".
        infra = InfraArtifacts(self.workspace.root)
        pending = [f for f in self.git.pending_files() if not infra.is_infrastructure(f)]
        head = self.git.head()
        if not pending:
            return {"sha": head, "protected": []}
        if self.settings.pre_iteration_dirty == "refuse":
            raise AILabError(f"uncommitted changes in the workspace ({', '.join(pending[:10])}): commit them or set "
                             "PRE_ITERATION_DIRTY=commit")
        sha = self._checkpoint(f"pre-iteration snapshot ({len(pending)} uncommitted file(s))")
        info = {"sha": sha or head, "protected": pending}
        if sha is None:  # withheld (secret) or nothing to commit: say so, never silently
            info["unprotected"] = self.last_withheld or "not committed"
        if self.log:
            self.log.event("git", "pre_iteration_checkpoint", result=info["sha"], files=pending)
        return info

    async def _apply_patches(self, dev: DeveloperResult, feedback: Feedback) -> list[dict]:
        """Apply patches; one repair round with the current content; still failing -> visible error."""
        if not self.settings.patch_editing_enabled:
            for p in dev.patches:
                feedback.rejected.append(f"patch {p.path}: patch editing is disabled; send a complete FILE block")
            return [{"path": p.path, "ok": False, "reason": "PATCH_EDITING_ENABLED=false"} for p in dev.patches]
        results = {p.path: apply_patch(self.workspace, p) for p in dev.patches}
        failed = [r for r in results.values() if not r.ok]
        if failed:
            self.out(f"      {len(failed)} patch(es) failed; asking the developer once with the current content")
            repaired = await self._repair_patches(failed)
            results.update(repaired)
        rows = []
        for path, r in results.items():
            rows.append({"path": path, "ok": r.ok, "reason": r.reason})
            if not r.ok:
                feedback.rejected.append(f"patch {path}: {r.reason} (after 1 retry)")
                self.out(f"      patch NOT applied: {path}: {r.reason}")
        if self.log:
            self.log.event("system", "patches", agent="developer", result=sum(r["ok"] for r in rows), patches=rows)
        return rows

    async def _repair_patches(self, failed: list) -> dict:
        parts = ["# PATCH REPAIR", ("These patches could not be applied. Resend ONLY these files: corrected PATCH "
                                    "blocks using the sha256 below, or complete FILE blocks.")]
        for r in failed:
            content = self.workspace.read_file(r.path) or ""
            parts.append(f"## {r.path} (sha256:{content_hash(content)})\nFailure: {r.reason}\n```\n"
                         f"{content[:self.settings.max_file_size]}\n```")
        try:
            repair = await self.developer.run("\n\n".join(parts))
        except AgentOutputError as exc:
            return {r.path: PatchResult(r.path, False, f"{r.reason}; repair reply unusable: {exc}") for r in failed}
        allowed = {r.path for r in failed}
        out = {r.path: r for r in failed}
        for change in repair.files:  # fallback: full write of a failing file
            if change.path in allowed:
                try:
                    self.workspace.write_file(change.path, change.content)
                    out[change.path] = PatchResult(change.path, True, "rewritten completely after a failed patch")
                except SandboxError as exc:
                    out[change.path] = PatchResult(change.path, False, str(exc))
        for patch in repair.patches:
            if patch.path in allowed:
                out[patch.path] = apply_patch(self.workspace, patch)
        return out

    def _apply(self, dev: DeveloperResult) -> Feedback:
        feedback = Feedback()
        for change in dev.files:
            try:
                self.workspace.write_file(change.path, change.content)
            except SandboxError as exc:
                feedback.rejected.append(f"write {change.path}: {exc}")
                self.log.event("system", "write_rejected", agent="developer", result=str(exc), path=change.path)
        for path in dev.deletes:
            try:
                self.workspace.delete_file(path)
            except SandboxError as exc:
                feedback.rejected.append(f"delete {path}: {exc}")
        for command in dev.commands:
            try:
                result = self.terminal.run(command, origin="developer")
            except PolicyDenied as exc:
                feedback.rejected.append(f"command `{command}`: {exc}")
                self.out(f"      command rejected: {command} ({exc})")
                continue
            except ExecutionError as exc:
                feedback.command_errors.append(f"`{command}`: {exc}")
                continue
            if not result.ok:
                feedback.command_errors.append(f"`{command}` exited {result.exit_code}:\n{result.output[-1500:]}")
        return feedback

    @staticmethod
    def _feedback_from_review(previous: Feedback, review: ReviewResult, reasons: list[str]) -> Feedback:
        fb = Feedback(rejected=previous.rejected, command_errors=previous.command_errors)
        fb.review_summary = review.summary
        fb.review_issues = [asdict(i) for i in review.issues]
        fb.notes = [f"Evaluator: {r}" for r in reasons if r != "reviewer did not approve"]
        missing = review.tests.get("missing") if isinstance(review.tests, dict) else None
        if missing:
            fb.notes.append("Missing tests: " + "; ".join(map(str, missing))[:1000])
        return fb

    def _checkpoint(self, message: str) -> str | None:
        """Commit, unless what would be committed contains a secret: then withhold (and record) it.

        Secrets written by an agent must never reach the project's git history, even if the security
        gate blocks the phase later. The work stays in the working tree; a later clean iteration commits it.
        """
        leaks = [f for f in self.scanner.scan(self.git.pending_files())
                 if f.rule in SECRET_RULES and f in blocking([f])]
        if leaks:
            where = ", ".join(sorted({f"{f.file}:{f.line}" for f in leaks}))
            self.last_withheld = where
            if self.log:
                self.log.event("git", "checkpoint_withheld", result="secret", files=where, message=message)
            self.out(f"      checkpoint WITHHELD: secret detected in {where} (it will not enter git history)")
            return None
        self.last_withheld = None
        sha = self.git.checkpoint(message)
        if sha:
            self.out(f"      commit {sha[:8]}")
        return sha

    @staticmethod
    def _store_roadmap(state: RunState, roadmap: Roadmap) -> None:
        roadmap.assign_criteria_ids()  # the caller persists the state before anything depends on the ids
        state.roadmap = roadmap.to_dict()

    def _ensure_criteria_ids(self, state: RunState, roadmap: Roadmap) -> None:
        """Plans saved before criterion ids existed get them once, persisted atomically (temp file + rename)
        before any phase runs. Assignment is deterministic, so a crash before the save cannot lead to a
        different id for the same criterion on the next run."""
        assigned = roadmap.assign_criteria_ids()
        if assigned:
            state.roadmap = roadmap.to_dict()
            self.store.save(state)
            if self.log:
                self.log.event("system", "criteria_ids_assigned", result=len(assigned), ids=assigned)

    async def _auxiliary_context(self, state: RunState, phase: Phase, brief: str, knowledge: KnowledgeResult,
                                 feedback: Feedback | None, record: dict) -> tuple[str, str]:
        """(research notes, previous iteration summary) for the Developer; both "" unless enabled.
        A degraded capability yields "" too: the Developer then gets exactly the pre-O2 context."""
        research_text = summary_text = ""
        cap = self.capabilities.get("research")
        if cap is not None and self.settings.mode != "dry-run":
            from ..capabilities.research import DEFAULT_MAX_CHARS, research
            problems = self.context._problems(feedback) if feedback and not feedback.is_empty() else ""
            limit = _positive_int(self.settings.get("RESEARCH_MAX_CHARS"), DEFAULT_MAX_CHARS)
            notes = await research(cap, self.workspace, state.goal, brief, knowledge.text, knowledge.files,
                                   problems[-4000:], limit)
            info = record["research"] = notes.record()
            research_text = notes.text
            if info["ok"]:
                self.out(f"      research: {info['research_observations']} observed, {info['research_inferences']} "
                         f"inferred, {info['research_unknowns']} unknown, {info['research_rejected_references']} "
                         f"rejected reference(s), {info['chars']} chars")
            else:
                self.out(f"      research unavailable ({str(info['reason'])[:120]}): existing context only")
            if self.log:
                self.log.event("agents", "research_result", agent="research", result=info["ok"],
                               **{k: v for k, v in info.items() if k != "ok"})
        if self.capabilities.get("summarization") is not None and phase.iterations > 1:
            from ..capabilities.summary import as_context
            previous = self.workspace.read_file(self.artifacts.summary_path(phase))
            if previous:
                summary_text = as_context(self.redactor(previous))
                record["summary_context_chars"] = len(summary_text)
        return research_text, summary_text

    async def _security_precheck(self, state: RunState, brief: str, record: dict) -> Any:
        """OLLAMA_SECURITY_PRECHECK_ENABLED: advisory signals before review; verified ones join the security gate."""
        cap = self.capabilities.get("security_precheck")
        if cap is None or self.settings.security_review != "phase" or self.settings.mode == "dry-run":
            return None
        from ..capabilities.precheck import precheck
        changed = self.git.changed_files(state.phase_baseline) if self.git.is_repo() else []
        # Scanner hints carry location and rule only (their evidence could contain a secret).
        hints = "\n".join(f"- [{f.severity}] {f.file}:{f.line} {f.rule}" for f in self.scanner.scan(changed)[:30])
        diff = self.redacted_diff(state.phase_baseline)[:8000] if self.git.is_repo() else ""
        result = await precheck(cap, self.workspace, brief, changed, diff, hints, self.redactor)
        info = record["precheck"] = result.record()
        if info["ok"]:
            self.out(f"      security pre-scan: {info['verified_signals']} verified signal(s) -> findings, "
                     f"{info['security_candidates']} candidate(s) for the Reviewer, {info['rejected_signals']} rejected")
        else:
            self.out(f"      security pre-scan unavailable ({str(info['reason'])[:120]}): deterministic scanners only")
        if self.log:
            self.log.event("review", "security_precheck", agent="security_precheck", result=info["ok"],
                           **{k: v for k, v in info.items() if k != "ok"})
        return result

    async def _debug_failure(self, state: RunState, phase: Phase, brief: str, record: dict, report: TestReport,
                             feedback: Feedback) -> None:
        """OLLAMA_DEBUG_ENABLED: hypotheses for the next Developer iteration. Degraded -> raw failure only."""
        cap = self.capabilities.get("debug")
        if cap is None or self.settings.mode == "dry-run":
            return
        from ..capabilities.debug import diagnose
        dev = record.get("developer") or {}
        changed = [*dev.get("files", []), *dev.get("patches", [])]
        previous = [it for it in state.iterations[:-1] if it.get("phase") == phase.id][-2:]
        history = "\n".join(f"iteration {it.get('iteration')}: {(it.get('developer') or {}).get('summary', '')} | "
                            f"tests passed={(it.get('tests') or {}).get('passed')}" for it in previous)
        diff = self.redacted_diff(state.phase_baseline)[:8000] if self.git.is_repo() else ""
        diagnosis = await diagnose(cap, self.workspace, brief, report.failures, report.output, diff, changed, history)
        info = record["debug"] = diagnosis.record()
        feedback.debug_hypotheses = diagnosis.text
        if info["ok"]:
            self.out(f"      debug: hypotheses for the Developer ({info['verified_citations']} verified / "
                     f"{info['unverified_citations']} unverified citation(s))")
        else:
            self.out(f"      debug unavailable ({str(info['reason'])[:120]}): the Developer gets the raw failure")
        if self.log:
            self.log.event("agents", "debug_result", agent="debug", result=info["ok"],
                           **{k: v for k, v in info.items() if k != "ok"})

    async def _write_iteration_summary(self, state: RunState, phase: Phase, record: dict, report: TestReport,
                                       review: ReviewResult | None, reasons: list[str], next_step: str,
                                       outcome: str) -> None:
        """ITERATION_SUMMARY.md (OLLAMA_SUMMARY_ENABLED): deterministic state + narrative (model or deterministic).
        Never blocks, never changes any state: nothing reads the summary to decide tests/review/security/phase."""
        cap = self.capabilities.get("summarization")
        if cap is None or self.settings.mode == "dry-run":
            return
        from ..capabilities.summary import (
            deterministic_state,
            facts_from_record,
            summarize,
        )
        if review is not None:
            record["review"] = review.to_dict()
        facts = facts_from_record(phase.id, phase.iterations, f"{phase.title}: {phase.goal}", record, report.output,
                                  self._iteration_diff(record), reasons, next_step)
        det = deterministic_state(phase.id, phase.iterations, record, outcome, reasons, next_step)
        start = time.monotonic()
        markdown, info = await summarize(cap, self.workspace, facts, det)
        latency = round(time.monotonic() - start, 3)
        markdown = self.redactor(markdown)  # redacted before it is stored or reused as context
        self.artifacts.write_iteration_summary(phase, markdown)
        info = json.loads(self.redactor(json.dumps(info, default=str)))
        record["summary"] = {**info, "chars": len(markdown), "latency_seconds": latency}
        if self.log:
            for contradiction in info["contradictions"]:
                self.log.event("agents", "summary_contradiction", agent="summary", **contradiction)
            self.log.event("agents", "iteration_summary", agent="summary", result=info.get("source"),
                           chars=len(markdown), reason=info.get("reason"), iteration_id=det["iteration_id"],
                           summary_calls=int(info["model_called"]),
                           summary_failures=int(info["model_called"] and info["source"] != "model"),
                           summary_contradictions=len(info["contradictions"]),
                           summary_generation_latency=latency)

    def _iteration_diff(self, record: dict) -> str:
        """Only THIS iteration's changes: its checkpoint commit, or the uncommitted work when there is none."""
        if not self.git.is_repo():
            return ""
        commit = record.get("commit")
        diff, _ = self.redactor.apply(self.git.diff(f"{commit}~1") if commit else self.git.diff("HEAD"))
        # Infrastructure files are not the iteration's work - and .project/ holds the previous summaries,
        # which would leak earlier iterations into this snapshot.
        blocks = re.split(r"(?m)^(?=diff --git )", diff)
        kept = [b for b in blocks if not re.match(r"diff --git a/(\.project/|graphify-out/)", b)]
        return "".join(kept)[:8000]

    def _resolve_criteria(self, phase: Phase, review: ReviewResult) -> None:
        """Record an unknown review_schema_version; fill the criterion text the v2 reply may omit (by id)."""
        if review.schema_version not in (None, REVIEW_SCHEMA_VERSION):
            if self.log:
                self.log.event("review", "review_schema_unknown", result=str(review.schema_version),
                               detail="treated as legacy (text matching)")
            self.out(f"      reviewer sent unknown review_schema_version {review.schema_version!r}: legacy matching")
        texts = dict(phase.criteria())
        for c in review.criteria:
            if c.get("id") in texts and not c.get("criterion"):
                c["criterion"] = texts[c["id"]]

    def _save(self, state: RunState, roadmap: Roadmap | None, feedback: Feedback | None) -> None:
        if roadmap is not None:
            state.roadmap = roadmap.to_dict()
        state.feedback = asdict(feedback) if feedback else None
        if self.git.is_repo():
            state.last_commit = self.git.head() or state.last_commit
        self.store.save(state)

    def _finish(self, state: RunState, status: str, reason: str, roadmap: Roadmap | None = None) -> RunState:
        self.store.release()
        state.status, state.stop_reason = status, reason
        if roadmap is not None:
            state.roadmap = roadmap.to_dict()
            if status != "dry-run" and self.workspace.root.is_dir():
                self.artifacts.write_state(roadmap, state.run_id, status, state.phase, state.iteration)
        if state.iterations:
            state.iterations[-1]["finished_at"] = time.time()
        if self.git.is_repo():
            state.last_commit = self.git.head() or state.last_commit
        self.store.save(state)
        self.log.event("system", "run_finished", result=status, reason=reason, iterations=state.iteration)
        self.out(f"\nRun {state.run_id}: {status.upper()} - {reason}")
        return state

    def _step(self, index: int, message: str) -> None:
        self.out(f"[{index}/{len(STEPS)}] {STEPS[index - 1]}: {message}")

    def _print_roadmap(self, roadmap: Roadmap) -> None:
        self.out(f"      {roadmap.planned_by}: {len(roadmap.requirements)} requirement(s), "
                 f"{len(roadmap.phases)} phase(s)")
        for p in roadmap.phases:
            self.out(f"        {p.id}: {p.goal[:110]}")

    @staticmethod
    def _context_summary(files: list[str], knowledge: KnowledgeResult) -> str:
        if not files:
            return "New project: the workspace was empty when planned."
        return (f"Existing project with {len(files)} file(s) when planned.\n\n"
                f"Structural context ({knowledge.source}):\n\n```\n{knowledge.text[:6000]}\n```")

    def _print_plan(self, dev: DeveloperResult) -> None:
        for f in dev.files:
            self.out(f"      would write  {f.path} ({len(f.content)} chars)")
        for d in dev.deletes:
            self.out(f"      would delete {d}")
        for c in dev.commands:
            decision = self.terminal.policy.evaluate(c)
            self.out(f"      would run    {c}   [policy: {decision.action.value} - {decision.reason}]")


def _non_negative_int(raw: str | None, default: int) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return value if value >= 0 else default


def _positive_int(raw: str | None, default: int) -> int:
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default
