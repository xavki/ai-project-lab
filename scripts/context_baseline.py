"""Measure how much context each agent receives today, WITHOUT calling any model.

Rebuilds the exact prompts (system + user message) that the Planner,
Developer, Reviewer and Security agents would receive for an existing
project, using a capturing fake LLM that aborts before any network call.

    python scripts/context_baseline.py [--project NAME] [--chars-per-token 4] [--by-language]

estimated_context_tokens = characters / chars_per_token (an estimate, not provider tokens).

--by-language adds, per agent, a breakdown by block: its kind (instructions that a
language switch could translate, agent-generated text re-injected into another model,
or payload that is never translated) and its estimated language (see `line_language`).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_lab.agents import (
    DeveloperAgent,
    PlannerAgent,
    PlanningInput,
    ReviewerAgent,
    ReviewInput,
    load_rules,
)
from ai_lab.agents.security import SecurityAgent, SecurityInput
from ai_lab.config import load_settings
from ai_lab.orchestrator import Feedback, Orchestrator, StateStore
from ai_lab.orchestrator.loop import (
    DEVELOPER_RULES,
    PLANNER_RULES,
    REVIEWER_RULES,
)
from ai_lab.planning import Roadmap


class _Captured(Exception):
    pass


class CaptureLLM:
    """Records the request and aborts: no model is ever called."""

    def __init__(self) -> None:
        self.system = ""
        self.messages: list[dict] = []

    async def generate(self, messages, system=None, json_mode=False):
        self.system, self.messages = system or "", messages
        raise _Captured


async def capture(agent, context, by_language: bool = False, chars_per_token: float = 4.0) -> dict:
    try:
        await agent.run(context)
    except _Captured:
        pass
    llm = getattr(agent.llm, "llm", agent.llm)  # unwrap ToolLoop / MeteredLLM
    user = sum(len(m["content"]) for m in llm.messages)
    row = {"system_chars": len(llm.system), "user_chars": user, "context_chars": len(llm.system) + user}
    if by_language:
        row["messages"] = len(llm.messages) + (1 if llm.system else 0)
        row["blocks"] = language_blocks(agent, llm.system, [m["content"] for m in llm.messages], chars_per_token)
    return row


# ------------------------------------------------------------ language breakdown
# Kinds: "instructions" = written by AI Project Lab (system prompt, rules, skills, section headers,
# orchestrator notes): a language switch could translate it. "generated" = text a model produced
# and the orchestrator re-injects (plan, review feedback): its language follows the model.
# "payload" = user goal, project files, diff, tool output: never translated.
SECTION_KIND = {
    "GOAL": "payload:user_goal", "OVERALL GOAL": "payload:user_goal",
    "CURRENT PHASE": "generated:plan", "ROADMAP": "generated:plan",
    "ITERATION": "instructions:scaffolding", "CONTEXT NOTE": "instructions:orchestrator",
    "CURRENT PROBLEMS": "feedback", "REVIEW FEEDBACK": "feedback",
    "PROJECT FILES": "payload:file_list", "EXISTING PROJECT FILES": "payload:file_list", "FILES": "payload:file_list",
    "STRUCTURE": "payload:structure", "STRUCTURAL CONTEXT": "payload:structure",
    "RELEVANT FILE CONTENTS": "payload:file_contents",
    "DIFF": "payload:diff", "DIFF TO AUDIT": "payload:diff",
    "TEST RESULTS": "payload:tool_output", "STATIC ANALYSIS HINTS": "payload:tool_output",
}
FEEDBACK_KIND = {
    "Failing tests": "payload:tool_output", "Test output (tail)": "payload:tool_output",
    "Reviewer feedback": "generated:review", "Command errors": "payload:tool_output",
    "Actions rejected by the security policy (do not retry them as-is)": "instructions:orchestrator",
    "Notes": "instructions:orchestrator",
}
_ES_TEXT = """de la el los las que en y un una por con para se del al es lo como más pero sus le ya
este porque esta entre cuando muy sin sobre también hasta hay donde quien desde todo nos durante todos
les ni contra otros ese eso ante ellos esto antes algunos qué unos otro otras otra él tanto esa estos
mucho quienes nada muchos cual poco ella estar estas algunas algo nosotros debe deben cada tiene tienen puede
datos usuario archivo función prueba pruebas fase tarea tareas evento eventos crear añadir devuelve"""
_EN_TEXT = """the of and to in is it that for on with as was at by be this are from or an have not but
which one all were when we there can if more will would each their has been do does should must only than then
so these other into its them may such any use your you file files test tests phase returns return
create add what how make sure"""
ES_WORDS, EN_WORDS = set(_ES_TEXT.split()), set(_EN_TEXT.split())
WORD_RE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+")


def line_language(line: str) -> str:
    """'es', 'en' or 'neutral' (code, paths, numbers). Stop-word vote; accented letters count for Spanish."""
    words = [w.lower() for w in WORD_RE.findall(line)]
    es = sum(w in ES_WORDS for w in words) + len(re.findall(r"[áéíóúñ¿¡]", line.lower()))
    en = sum(w in EN_WORDS for w in words)
    return "es" if es > en else "en" if en > es else "neutral"


def _lang_stats(text: str) -> dict:
    chars = {"es": 0, "en": 0, "neutral": 0}
    for line in text.splitlines(keepends=True):
        chars[line_language(line)] += len(line)
    total = sum(chars.values()) or 1
    return {f"{k}_share": round(v / total, 3) for k, v in chars.items()}


def _block(name: str, kind: str, text: str, cpt: float) -> dict:
    return {"block": name, "kind": kind, "chars": len(text), "estimated_context_tokens": round(len(text) / cpt),
            **_lang_stats(text)}


def _split(text: str, marker: str, titles) -> list[tuple[str, str]]:
    """[(header line, body)] at the section headers AI Project Lab writes (`marker` + a known title).
    Only known titles split: a '# comment' inside test output or a file stays in its section."""
    known = "|".join(re.escape(t) for t in sorted(titles, key=len, reverse=True))
    out = []
    for chunk in re.split(rf"(?m)^(?={re.escape(marker)}(?:{known})(?=[ (]|$))", text):
        if chunk.strip():
            head, _, body = chunk.partition("\n")
            out.append((head, body))
    return out


def language_blocks(agent, system: str, user_messages: list[str], cpt: float) -> list[dict]:
    rules, guidance, base = agent.rules or "", agent.guidance or "", system
    for part in (guidance, rules):
        if part and part in base:
            base = base.replace(part, "", 1)
    blocks = [_block("system:base_prompt", "instructions:system_prompt", base, cpt)]
    if rules:
        blocks.append(_block("system:rules", "instructions:rules", rules, cpt))
    if guidance:
        blocks.append(_block("system:skills_and_ecc", "instructions:skills", guidance, cpt))
    for content in user_messages:
        for head, body in _split(content, "# ", SECTION_KIND):
            title = head.lstrip("# ").split(" (")[0].strip()
            kind = SECTION_KIND.get(title, "unclassified")
            blocks.append(_block(f"user:{title}:header", "instructions:scaffolding", head + "\n", cpt))
            if kind != "feedback":
                blocks.append(_block(f"user:{title}", kind, body, cpt))
                continue
            for sub_head, sub_body in _split(body, "## ", FEEDBACK_KIND):
                sub = sub_head.lstrip("# ").strip()
                blocks.append(_block(f"user:{title}/{sub}:header", "instructions:scaffolding", sub_head + "\n", cpt))
                blocks.append(_block(f"user:{title}/{sub}", FEEDBACK_KIND.get(sub, "unclassified"), sub_body, cpt))
    return blocks


def summarize_kinds(blocks: list[dict], cpt: float) -> dict:
    """Totals per top-level kind (instructions / generated / payload) with their Spanish share."""
    out: dict[str, dict] = {}
    for b in blocks:
        row = out.setdefault(b["kind"].split(":")[0], {"chars": 0, "es_chars": 0})
        row["chars"] += b["chars"]
        row["es_chars"] += round(b["chars"] * b["es_share"])
    total = sum(r["chars"] for r in out.values()) or 1
    for row in out.values():
        row["share_of_context"] = round(row["chars"] / total, 3)
        row["estimated_context_tokens"] = round(row["chars"] / cpt)
        row["es_share"] = round(row.pop("es_chars") / (row["chars"] or 1), 3)
    return out


async def measure(project: str, chars_per_token: float, context_mode: str = "legacy",
                  by_language: bool = False) -> dict:
    settings = load_settings(project=project, overrides={"CONTEXT_MODE": context_mode})
    state = StateStore(settings.state_dir).load()
    if state is None or not state.roadmap:
        raise SystemExit(f"project {project!r} has no planned run to measure")
    orch = Orchestrator(settings, out=lambda _: None)
    orch.prepare("context_baseline")
    roadmap = Roadmap.from_dict(state.roadmap)
    phase = roadmap.phases[min(state.phase_index, len(roadmap.phases) - 1)]
    brief = phase.brief(roadmap.requirement_map)
    feedback = Feedback(**state.feedback) if state.feedback else None
    files = orch.workspace.list_files()
    question = f"{phase.title}. {phase.goal}. " + " ".join(phase.acceptance_criteria)[:400]
    knowledge = orch._query_knowledge(question, refresh=False)
    diff = orch.git.diff(state.phase_baseline) if orch.git.is_repo() else ""

    def agent(cls, rules):
        a = cls(CaptureLLM(), load_rules(settings.rules_dir, rules))
        return a

    developer, reviewer = agent(DeveloperAgent, DEVELOPER_RULES), agent(ReviewerAgent, REVIEWER_RULES)
    if context_mode == "hybrid":  # the Developer gets the tool loop (tool instructions in its system prompt)
        developer.llm = orch._llm("developer", CaptureLLM(), tools=True)
    text = f"{state.goal}\n{brief}"
    developer.guidance, _ = orch.guidance.for_role("developer", text, files)
    reviewer.guidance, _ = orch.guidance.for_role("reviewer", text, files)
    security = agent(SecurityAgent, ("security",))
    security.guidance, _ = orch.guidance.for_role("security", text, files)

    if context_mode == "hybrid":
        total = int(settings.max_context_tokens * settings.chars_per_token)
        reserved = len(developer.rules) + len(developer.guidance) + 6000
        prompt = orch.context.build_hybrid(state.goal, feedback, 1, phase_brief=brief,
                                           roadmap_overview=roadmap.overview(phase.id), knowledge=knowledge,
                                           budget_chars=max(4000, total - reserved),
                                           max_files=settings.max_context_files).text
    else:
        prompt = orch.context.build(state.goal, feedback, 1, phase_brief=brief,
                                    roadmap_overview=roadmap.overview(phase.id), knowledge=knowledge)
    opts = {"by_language": by_language, "chars_per_token": chars_per_token}
    results = {
        "planner": await capture(agent(PlannerAgent, PLANNER_RULES), PlanningInput(state.goal, files, knowledge.text),
                                 **opts),
        "developer": await capture(developer, prompt, **opts),
        "reviewer": await capture(reviewer, ReviewInput(state.goal, diff, "passed", "", files, brief), **opts),
        "security": await capture(security, SecurityInput(state.goal, brief, diff, []), **opts),
    }
    for row in results.values():
        row["estimated_context_tokens"] = round(row["context_chars"] / chars_per_token)
        if by_language:
            row["by_kind"] = summarize_kinds(row["blocks"], chars_per_token)
    return {"project": project, "context_mode": context_mode, "phase": phase.id, "workspace_files": len(files), "diff_chars": len(diff),
            "knowledge": knowledge.source, "chars_per_token": chars_per_token, "agents": results}


def compare_o2(project: str, chars_per_token: float, research_sample: Path, research_max: int = 4000) -> dict:
    """O2: the Developer's user message without / with Research notes / with the previous iteration summary,
    built with the same functions the loop uses. The system prompt does not change with O2, so only the user
    message is compared. Research notes come from a saved sample reply (Ollama is not needed) and go through the
    real pipeline: citation verification, RESEARCH_MAX_CHARS cap and rendering."""
    from ai_lab.capabilities.research import RESEARCH_SCHEMA, render
    from ai_lab.capabilities.summary import (
        as_context,
        deterministic_state,
        facts_from_record,
        fallback_narrative,
    )
    from ai_lab.capabilities.summary import render as render_summary

    settings = load_settings(project=project)
    state = StateStore(settings.state_dir).load()
    if state is None or not state.roadmap or not state.iterations:
        raise SystemExit(f"project {project!r} has no iterations to measure")
    orch = Orchestrator(settings, out=lambda _: None)
    orch.prepare("context_o2")
    roadmap = Roadmap.from_dict(state.roadmap)
    roadmap.assign_criteria_ids()  # in memory only (nothing is saved)
    phase = roadmap.phases[min(state.phase_index, len(roadmap.phases) - 1)]
    brief = phase.brief(roadmap.requirement_map)
    feedback = Feedback(**state.feedback) if state.feedback else None
    question = f"{phase.title}. {phase.goal}. " + " ".join(phase.acceptance_criteria)[:400]
    knowledge = orch._query_knowledge(question, refresh=False)

    sample = RESEARCH_SCHEMA.parse(research_sample.read_text(encoding="utf-8"))  # same contract as the model
    notes = render(orch.workspace, sample, research_max)
    record = notes.record()
    last = next((it for it in reversed(state.iterations) if it.get("phase") == phase.id), state.iterations[-1])
    test_output = (state.feedback or {}).get("test_output", "")
    full_diff = orch.redacted_diff(state.phase_baseline) if orch.git.is_repo() else ""
    reasons = (last.get("verdict") or {}).get("reasons") or (last.get("evaluation") or {}).get("reasons") or []
    facts = facts_from_record(phase.id, int(phase.iterations or 1), f"{phase.title}: {phase.goal}", last,
                              test_output, full_diff[:8000], list(reasons), "(as recorded)")
    det = deterministic_state(phase.id, int(phase.iterations or 1), last, "changes_requested", list(reasons),
                              "(as recorded)")
    summary_ctx = as_context(render_summary(det, fallback_narrative(det, facts), "deterministic narrative", []))
    # What a Developer would otherwise need to read to know the history: the raw material the summary condenses.
    logs = sum(len(line) for path in settings.logs_dir.glob("*.log")
               for line in path.read_text(encoding="utf-8", errors="replace").splitlines()
               if f'"phase": "{phase.id}"' in line)
    history = {"test_output_chars": len(test_output), "phase_diff_chars": len(full_diff),
               "review_chars": len(json.dumps(last.get("review") or {})), "phase_log_chars": logs}

    def developer_message(mode: str, research: str = "", summary: str = "") -> int:
        if mode == "hybrid":
            total = int(settings.max_context_tokens * settings.chars_per_token)
            return orch.context.build_hybrid(state.goal, feedback, 1, phase_brief=brief,
                                             roadmap_overview=roadmap.overview(phase.id), knowledge=knowledge,
                                             budget_chars=max(4000, total - 18000), max_files=settings.max_context_files,
                                             research=research, summary=summary).chars
        return len(orch.context.build(state.goal, feedback, 1, phase_brief=brief,
                                      roadmap_overview=roadmap.overview(phase.id), knowledge=knowledge,
                                      research=research, summary=summary))

    modes = {}
    for mode in ("legacy", "hybrid"):
        base = developer_message(mode)
        with_research = developer_message(mode, research=notes.text)
        with_summary = developer_message(mode, summary=summary_ctx)
        modes[mode] = {
            "without": {"chars": base, "estimated_context_tokens": round(base / chars_per_token)},
            "with_research": {"chars": with_research, "estimated_context_tokens": round(with_research / chars_per_token),
                              "delta_chars": with_research - base},
            "with_summary": {"chars": with_summary, "estimated_context_tokens": round(with_summary / chars_per_token),
                             "delta_chars": with_summary - base},
        }
    return {"project": project, "phase": phase.id, "chars_per_token": chars_per_token,
            "research": {"sample": research_sample.name, "notes_chars": len(notes.text),
                         "verified_citations": record["verified_citations"],
                         "rejected_citations": record["unverified_citations"],
                         **{k: v for k, v in record.items() if k.startswith("research_")},
                         "rejected_reasons": [r["reason"] for r in notes.rejected], "trimmed": notes.trimmed,
                         "research_max_chars": research_max},
            "summary": {"context_chars": len(summary_ctx), "raw_history": history,
                        "raw_history_chars": sum(history.values())},
            "developer_user_message": modes}


def compare_o3(project: str, chars_per_token: float, debug_sample: Path, precheck_sample: Path) -> dict:
    """O3: Developer message without/with Debug hypotheses, Reviewer message without/with pre-scan signals.
    Samples are saved replies (Ollama not needed) that go through the real verification and rendering."""
    from dataclasses import replace

    from ai_lab.capabilities.base import Availability, CapabilityResult
    from ai_lab.capabilities.debug import render as render_debug
    from ai_lab.capabilities.precheck import PrecheckResult, promote
    from ai_lab.secret_guard import Redactor

    settings = load_settings(project=project)
    state = StateStore(settings.state_dir).load()
    if state is None or not state.roadmap:
        raise SystemExit(f"project {project!r} has no planned run to measure")
    orch = Orchestrator(settings, out=lambda _: None)
    orch.prepare("context_o3")
    roadmap = Roadmap.from_dict(state.roadmap)
    roadmap.assign_criteria_ids()  # in memory only
    phase = roadmap.phases[min(state.phase_index, len(roadmap.phases) - 1)]
    brief = phase.brief(roadmap.requirement_map)
    feedback = Feedback(**state.feedback) if state.feedback else Feedback(test_failures=["(no saved failure)"])
    question = f"{phase.title}. {phase.goal}. " + " ".join(phase.acceptance_criteria)[:400]
    knowledge = orch._query_knowledge(question, refresh=False)

    diagnosis = render_debug(orch.workspace, json.loads(debug_sample.read_text(encoding="utf-8")))
    with_debug = replace(feedback, debug_hypotheses=diagnosis.text)

    def developer(mode: str, fb: Feedback) -> int:
        if mode == "hybrid":
            total = int(settings.max_context_tokens * settings.chars_per_token)
            return orch.context.build_hybrid(state.goal, fb, 1, phase_brief=brief,
                                             roadmap_overview=roadmap.overview(phase.id), knowledge=knowledge,
                                             budget_chars=max(4000, total - 18000),
                                             max_files=settings.max_context_files).chars
        return len(orch.context.build(state.goal, fb, 1, phase_brief=brief,
                                      roadmap_overview=roadmap.overview(phase.id), knowledge=knowledge))

    pre = PrecheckResult(result=CapabilityResult("security_precheck", True, Availability.AVAILABLE,
                                                 provider="sample", model="sample"))
    for signal in json.loads(precheck_sample.read_text(encoding="utf-8"))["signals"]:
        finding, summary = promote(orch.workspace, signal, Redactor())
        (pre.findings.append(finding) if finding is not None else pre.unverified.append(summary))
    diff = orch.git.diff(state.phase_baseline) if orch.git.is_repo() else ""
    files = orch.workspace.list_files()

    async def reviewer_chars(signals: str) -> int:
        reviewer = ReviewerAgent(CaptureLLM(), load_rules(settings.rules_dir, REVIEWER_RULES))
        return (await capture(reviewer, ReviewInput(state.goal, diff, "failed", feedback.test_output, files, brief,
                                                    security_signals=signals)))["user_chars"]

    def est(chars: int) -> dict:
        return {"chars": chars, "estimated_context_tokens": round(chars / chars_per_token)}

    dev_rows = {}
    for mode in ("legacy", "hybrid"):
        base, debugged = developer(mode, feedback), developer(mode, with_debug)
        dev_rows[mode] = {"without": est(base), "with_debug": {**est(debugged), "delta_chars": debugged - base}}
    rev_base = asyncio.run(reviewer_chars(""))
    rev_signals = asyncio.run(reviewer_chars(pre.for_reviewer()))
    return {"project": project, "phase": phase.id, "chars_per_token": chars_per_token,
            "debug": {"sample": debug_sample.name, "hypotheses_chars": len(diagnosis.text),
                      "verified_citations": len(diagnosis.verified), "rejected_citations": len(diagnosis.rejected),
                      "rejected_reasons": [r["reason"] for r in diagnosis.rejected]},
            "developer_user_message": dev_rows,
            "precheck": {"sample": precheck_sample.name, "promoted_findings": [
                {"severity": f.severity, "file": f.file, "line": f.line} for f in pre.findings],
                "unverified_signals": [s["reason_unverified"] for s in pre.unverified],
                "reviewer_section_chars": len(pre.for_reviewer())},
            "reviewer_user_message": {"without": est(rev_base),
                                      "with_signals": {**est(rev_signals), "delta_chars": rev_signals - rev_base}}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--project", default="project")
    parser.add_argument("--chars-per-token", type=float, default=4.0)
    parser.add_argument("--context-mode", choices=["legacy", "hybrid"], default="legacy")
    parser.add_argument("--by-language", action="store_true", help="per-block kind and estimated language")
    parser.add_argument("--o2", metavar="RESEARCH_SAMPLE_JSON", type=Path,
                        help="compare the Developer context without/with Research notes and the iteration summary")
    parser.add_argument("--research-max-chars", type=int, default=4000)
    parser.add_argument("--o3", nargs=2, metavar=("DEBUG_SAMPLE_JSON", "PRECHECK_SAMPLE_JSON"), type=Path,
                        help="compare Developer/Reviewer context without/with Debug hypotheses and pre-scan signals")
    args = parser.parse_args()
    if args.o3:
        print(json.dumps(compare_o3(args.project, args.chars_per_token, *args.o3), indent=2))
        return
    if args.o2:
        print(json.dumps(compare_o2(args.project, args.chars_per_token, args.o2, args.research_max_chars), indent=2))
        return
    result = asyncio.run(measure(args.project, args.chars_per_token, args.context_mode, args.by_language))
    if args.by_language:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    print(json.dumps(result, indent=2, ensure_ascii=not args.by_language))


if __name__ == "__main__":
    main()
