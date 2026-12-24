"""Planning artifacts inside the project: `.project/`.

`.project/roadmap.json` is the machine-readable source; the Markdown files are
human-readable views of it (you may edit roadmap.json between `ai-lab plan`
and `ai-lab run`). They are committed with the project, so git history shows
how the plan evolved.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from ..evaluation.criteria import match_criteria, unmatched_reviewer_criteria
from ..execution.workspace import Workspace
from .roadmap import Phase, Roadmap

ROOT = ".project"


def _severity_label(finding: dict) -> str:
    """`invalid (model said 'xyz')` for a severity that was not recognized, else the severity."""
    if finding.get("severity") == "invalid":
        return f"invalid (model said {finding.get('original_severity')!r})"
    return str(finding.get("severity"))


class ProjectArtifacts:
    def __init__(self, workspace: Workspace):
        self.workspace = workspace

    def _write(self, rel: str, content: str) -> None:
        self.workspace.write_file(f"{ROOT}/{rel}", content.rstrip() + "\n", internal=True)

    def phase_dir(self, phase: Phase) -> str:
        return f"phases/{phase.id}"

    def summary_path(self, phase: Phase) -> str:
        """Workspace-relative path of the phase's ITERATION_SUMMARY.md (OLLAMA_SUMMARY_ENABLED)."""
        return f"{ROOT}/{self.phase_dir(phase)}/ITERATION_SUMMARY.md"

    def write_iteration_summary(self, phase: Phase, markdown: str) -> None:
        self._write(f"{self.phase_dir(phase)}/ITERATION_SUMMARY.md", markdown)

    # ------------------------------------------------------------------ read
    def load_roadmap(self) -> Roadmap | None:
        path = self.workspace.root / ROOT / "roadmap.json"
        if not path.is_file():
            return None
        return Roadmap.from_dict(json.loads(path.read_text(encoding="utf-8")))

    # ----------------------------------------------------------------- write
    def write_plan(self, roadmap: Roadmap, context: str | None = None) -> None:
        """Write roadmap.json and its Markdown views. `context=None` keeps CONTEXT.md as it is."""
        self._write("roadmap.json", json.dumps(roadmap.to_dict(), indent=2, ensure_ascii=False))
        self._write("REQUIREMENTS.md", "# Requirements\n\n" + "\n".join(
            f"- **{r.id}**: {r.text}" for r in roadmap.requirements))
        roadmap_md = [f"# Roadmap\n\n**Goal:** {roadmap.goal}\n", roadmap.summary, ""]
        for p in roadmap.phases:
            roadmap_md.append(f"## {p.id} - {p.title}\n\n{p.goal}\n")
            if p.requirements:
                roadmap_md.append("Requirements: " + ", ".join(p.requirements) + "\n")
            roadmap_md += [f"- [ ] {c}" for c in p.acceptance_criteria] + [""]
        if roadmap.risks:
            roadmap_md += ["## Risks", *[f"- {r}" for r in roadmap.risks], ""]
        if roadmap.assumptions:
            roadmap_md += ["## Assumptions", *[f"- {a}" for a in roadmap.assumptions], ""]
        self._write("ROADMAP.md", "\n".join(roadmap_md))
        if context is not None:
            self._write("CONTEXT.md", "# Context\n\n" + (context or "New project: the workspace was empty when planned."))
        for p in roadmap.phases:
            plan = [f"# {p.id} - {p.title}\n", f"**Goal:** {p.goal}\n", "## Acceptance criteria",
                    *[f"- [ ] {c}" for c in p.acceptance_criteria], "", "## Tasks", *[f"- {t}" for t in p.tasks]]
            self._write(f"{self.phase_dir(p)}/PLAN.md", "\n".join(plan))

    def write_research(self, phase: Phase, knowledge_source: str, knowledge_text: str, files: list[str]) -> None:
        body = [f"# Research - {phase.id}\n", f"Knowledge source: {knowledge_source}\n",
                "## Probably affected files", *([f"- {f}" for f in files] or ["- (none yet)"]), "",
                "## Structural context", "```", knowledge_text[:6000] or "(no structural context)", "```"]
        self._write(f"{self.phase_dir(phase)}/RESEARCH.md", "\n".join(body))

    def write_verification(self, phase: Phase, review: dict, tests: dict, commit: str | None,
                           security: dict | None = None, evaluation: dict | None = None) -> None:
        issues = review.get("issues", [])
        matched, notes = match_criteria(phase.criteria(), review)
        body = [f"# Verification - {phase.id}\n",
                f"- Status: **{phase.status}** after {phase.iterations} iteration(s)",
                f"- Reviewer: {review.get('provider')}/{review.get('model')} - approved={review.get('approved')} "
                f"score={review.get('score')}",
                f"- Tests: passed={tests.get('passed')} via {', '.join(tests.get('commands', [])) or '-'}",
                f"- Commit: {commit or '-'}", "", "## Review summary", review.get("summary", "") or "-", "",
                "## Acceptance criteria"]
        for m in matched:
            c, label = m["assessment"], f"[{m['id']}] {m['criterion']}" if m["id"] else m["criterion"]
            if c is None:  # never shown as met: it could not be matched by id nor by normalized text
                body.append(f"- [ ] {label} - NOT ASSESSED (no match by id or text)")
                continue
            met = c.get("met")
            evidence = f" - evidence: {c.get('evidence')}" if c.get("evidence") else ""
            if met is None:
                evidence += f" - UNDETERMINED ('met' was {c.get('met_raw')!r})"
            if m["matched_by"] == "text" and m["id"] and review.get("schema_version") is not None:
                evidence += " - matched by text, not by id"
            body.append(f"- [{'x' if met else ' '}] {label}{evidence}")
        body += [f"- [{'x' if c.get('met') else ' '}] (not in the plan) {c.get('criterion') or c.get('id')} - evidence: "
                 f"{c.get('evidence') or '-'}" for c in unmatched_reviewer_criteria(matched, review)]
        body += [f"- note: {n}" for n in notes]
        body.append("")
        if security is not None:
            findings = security.get("findings", [])
            body += ["## Security",
                     f"- Static scan: {security.get('static', 0)} finding(s) in {security.get('files', 0)} changed file(s)",
                     f"- Security agent: " + (f"{security.get('provider')}/{security.get('model')}, "
                                             f"{security.get('agent_findings', 0)} finding(s), "
                                             f"{security.get('discarded', 0)} unproven discarded"
                                             if security.get("provider") else
                                             security.get("agent_error") or "not configured (static scan only)"),
                     *[f"- [{_severity_label(f)}/{f['category']}] {f['file']}:{f['line']} {f['description']} "
                       f"(`{f['evidence'][:80]}`)" for f in findings], ""]
            if security.get("invalid"):
                body += [(f"**{security['invalid']} finding(s) with an unrecognized severity: NOT verified, never "
                          "counted as a pass.**"), ""]
        if evaluation:
            decided = "decides" if evaluation.get("mode") == "active" else "shadow: legacy evaluator decided"
            body += [f"## Evaluation engine: {evaluation.get('status')} ({decided})", "",
                     "| Check | Status | Blocking | Detail |", "|---|---|---|---|",
                     *[f"| {c['name']} | {c['status']} | {'yes' if c.get('blocking') else 'no'} | "
                       f"{str(c.get('detail', '')).replace('|', '/')[:160]} |" for c in evaluation.get("checks", [])],
                     ""]
            if evaluation.get("unverified_blocking"):
                body += ["Blocking checks accepted without verification: "
                         + ", ".join(evaluation["unverified_blocking"]), ""]
        if issues:
            body += ["## Remaining issues (non-blocking)",
                     *[f"- [{_severity_label(i)}/{i.get('category')}] {i.get('file') or '-'}: {i.get('description')}"
                       for i in issues]]
        self._write(f"{self.phase_dir(phase)}/VERIFICATION.md", "\n".join(body))

    @staticmethod
    def _dependency_section(dependency: dict | None) -> list[str]:
        if not dependency:
            return ["## Dependency audit", "- not run (security review disabled)"]
        lines = ["## Dependency audit", f"- Status: **{dependency.get('status')}** - {dependency.get('detail', '')}"]
        for audit in dependency.get("audits", []):
            lines.append(f"- {audit.get('ecosystem')}: {audit.get('status')} - {audit.get('detail')}"
                         + (f" (`{audit['command']}`)" if audit.get("command") else ""))
        for f in dependency.get("findings", []):
            lines.append(f"  - [{f['severity']}] {f['description']} -> {f.get('suggested_fix') or '-'}")
        return lines

    def write_report(self, roadmap: Roadmap, state, tests: dict, findings: list[dict], commits: list[str], *,
                     knowledge: str = "", skills: str = "", dependency: dict | None = None) -> None:
        """Final report with the Definition of Done checklist."""
        done = [p for p in roadmap.phases if p.status == "completed"]
        blocking = [f for f in findings if f["severity"] in ("critical", "high")]
        checks = tests.get("checks") or []
        verifications = all((self.workspace.root / ROOT / self.phase_dir(p) / "VERIFICATION.md").is_file() for p in done)
        dod = [
            ("Requirements covered by completed phases", len(done) == len(roadmap.phases)),
            ("Implementation done in every phase", len(done) == len(roadmap.phases)),
            ("Automated tests exist", tests.get("passed") is not None),
            ("Tests pass on the final state", tests.get("passed") is True),
            ("Lint/typecheck run (when available)", all(c.get("passed") is not False for c in checks)),
            ("Every phase reviewed and verified", verifications),
            ("No critical/high security findings", not blocking),
            # SKIPPED / UNAVAILABLE never tick this box: the audit did not really run.
            ("Dependency audit ran with no new critical/high vulnerabilities",
             (dependency or {}).get("status") == "PASS"),
            ("Git checkpoints created", bool(commits)),
            ("State and plan documentation updated", True),
        ]
        steps = [it for it in getattr(state, "iterations", [])]
        providers = sorted({f"{it['developer'].get('provider')}/{it['developer'].get('model')}"
                            for it in steps if it.get("developer")})
        body = [f"# Final report\n", f"**Goal:** {roadmap.goal}\n",
                f"- Run: {state.run_id} | iterations: {state.iteration} | phases: {len(done)}/{len(roadmap.phases)}",
                f"- Developer models used: {', '.join(providers) or '-'}",
                f"- Knowledge: {knowledge or '-'} | Skills: {skills or '-'}", "",
                "## Definition of Done", *[f"- [{'x' if ok else ' '}] {label}" for label, ok in dod], "",
                "## Phases", *[f"- {p.id} ({p.status}, {p.iterations} it.): {p.verification[:200] or p.goal}"
                               for p in roadmap.phases], "",
                "## Final tests", f"- passed={tests.get('passed')} via {', '.join(tests.get('commands', [])) or '-'}",
                *[f"- {c['name']}: {'ok' if c.get('passed') else 'FAILED' if c.get('passed') is False else 'n/a'}"
                  for c in checks], "",
                "## Security (full static scan)",
                *([f"- [{f['severity']}/{f['category']}] {f['file']}:{f['line']} {f['description']}" for f in findings]
                  or ["- No findings"]), "",
                *self._dependency_section(dependency), "",
                "## Commits", *[f"- {c}" for c in commits[:30]]]
        self._write("REPORT.md", "\n".join(body))

    def write_state(self, roadmap: Roadmap, run_id: str, status: str, current: str | None, iteration: int) -> None:
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        done = sum(p.status == "completed" for p in roadmap.phases)
        body = [f"# State\n", f"- Run: {run_id}", f"- Status: {status}", f"- Current phase: {current or '-'}",
                f"- Progress: {done}/{len(roadmap.phases)} phases", f"- Total iterations: {iteration}",
                f"- Updated: {now}", "", "## Phases", roadmap.overview(current)]
        self._write("STATE.md", "\n".join(body))
        self._write("roadmap.json", json.dumps(roadmap.to_dict(), indent=2, ensure_ascii=False))
