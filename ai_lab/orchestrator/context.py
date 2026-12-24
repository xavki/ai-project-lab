"""ContextBuilder: minimal-but-sufficient prompt for the Developer.

Priority: goal > current phase (requirements, acceptance criteria) > current
problems (test failures, review issues, rejected actions) > file tree >
structural context (Graphify / repo map) > relevant file contents, within a
character budget. Rules go in the system prompt, which stays constant.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..editing import content_hash
from ..execution.workspace import Workspace
from ..knowledge.base import KnowledgeResult
from ..secret_guard import Redactor, redaction_note

MAX_FILE_CHARS = 20000
PATH_IN_TEXT = re.compile(r"[\w./\\-]+\.[A-Za-z0-9]{1,6}")

# Hybrid context priority (1 = most important). Trimming always starts from the highest number.
PRIORITY = {"goal": 1, "requirements": 2, "phase": 3, "failures": 4, "review": 5, "summary": 5.5,
            "relevant_files": 6, "research": 6.5, "graph": 7, "rules": 8, "documentation": 9}
# summary / research: auxiliary, untrusted model output (OLLAMA_SUMMARY_ENABLED / OLLAMA_RESEARCH_ENABLED).
PROTECTED = ("goal", "requirements", "phase")  # truncated only as a last resort, never dropped


@dataclass
class BudgetedContext:
    text: str
    chars: int
    budget_chars: int
    included: list[str]
    trimmed: list[str]  # human-readable record of everything omitted or shortened


def fit_sections(sections: list[tuple[str, str]], budget_chars: int) -> BudgetedContext:
    """Assemble (name, text) sections within budget: drop/shorten from the lowest priority, record it."""
    parts = {name: text for name, text in sections if text}
    trimmed: list[str] = []

    def size() -> int:
        return sum(len(t) + 2 for t in parts.values())

    for name in sorted(parts, key=lambda n: -PRIORITY[n]):
        if size() <= budget_chars:
            break
        excess = size() - budget_chars
        text = parts[name]
        if name in PROTECTED:
            continue
        if len(text) - excess > 200:  # keep a useful head of the section
            parts[name] = text[:len(text) - excess - 60].rstrip() + f"\n[... {name} shortened to fit the budget]"
            trimmed.append(f"{name}: shortened by {excess + 60} chars")
        else:
            del parts[name]
            trimmed.append(f"{name}: omitted ({len(text)} chars)")
    for name in PROTECTED:  # last resort, still recorded
        if size() > budget_chars and name in parts:
            keep = max(200, len(parts[name]) - (size() - budget_chars) - 60)
            if keep < len(parts[name]):
                trimmed.append(f"{name}: truncated to {keep} chars (budget too small)")
                parts[name] = parts[name][:keep] + f"\n[... {name} truncated]"
    ordered = [n for n in sorted(parts, key=lambda n: PRIORITY[n])]
    if trimmed:
        parts["_note"] = "# CONTEXT NOTE\nTo stay within the context budget this was omitted or shortened: " + \
                         "; ".join(trimmed) + ". Use the tools to fetch anything you need."
        ordered.append("_note")
    text = "\n\n".join(parts[n] for n in ordered)
    return BudgetedContext(text, len(text), budget_chars, [n for n in ordered if n != "_note"], trimmed)


@dataclass
class Feedback:
    """Everything the Developer must know about the previous iteration."""
    test_failures: list[str] = field(default_factory=list)
    test_output: str = ""
    review_summary: str = ""
    review_issues: list[dict] = field(default_factory=list)
    rejected: list[str] = field(default_factory=list)  # denied commands / refused paths
    command_errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    debug_hypotheses: str = ""  # OLLAMA_DEBUG_ENABLED: untrusted hypotheses about the failing tests

    def is_empty(self) -> bool:
        return not any((self.test_failures, self.review_issues, self.rejected, self.command_errors, self.notes,
                        self.review_summary))

    def mentioned_paths(self) -> list[str]:
        paths = [i["file"] for i in self.review_issues if i.get("file")]
        paths += PATH_IN_TEXT.findall("\n".join(self.test_failures) + "\n" + self.test_output[-3000:])
        return [p.replace("\\", "/").removeprefix("./") for p in paths]


class ContextBuilder:
    def __init__(self, workspace: Workspace, max_chars: int = 60000, redactor: Redactor | None = None):
        self.workspace = workspace
        self.max_chars = max_chars
        # File contents go to the Developer's provider: secrets written in workspace files are masked first.
        self.redactor = redactor or Redactor()
        self.last_files_included = 0
        self.show_hashes = False  # PATCH_EDITING_ENABLED: headers carry the sha the model sees

    def build(self, goal: str, feedback: Feedback | None = None, iteration: int = 1, *,
              phase_brief: str = "", roadmap_overview: str = "", knowledge: KnowledgeResult | None = None,
              research: str = "", summary: str = "") -> str:
        files = self.workspace.list_files()
        sections = [f"# GOAL\n{goal}"]
        if phase_brief:
            sections.append(f"# CURRENT PHASE (implement only this phase)\n{phase_brief}")
        if roadmap_overview:
            sections.append(f"# ROADMAP\n{roadmap_overview}")
        sections.append(f"# ITERATION\n{iteration}")
        if feedback and not feedback.is_empty():
            sections.append(self._problems(feedback))
        sections += [s for s in (summary, research) if s]  # auxiliary (disabled by default: both empty)
        sections.append("# PROJECT FILES\n" + ("\n".join(files[:500]) if files else "(empty project - start from scratch)"))
        if knowledge and knowledge.text:
            sections.append(f"# STRUCTURAL CONTEXT ({knowledge.source})\n{knowledge.text}")
        budget = self.max_chars - sum(len(s) for s in sections)
        contents = self._relevant_contents(files, feedback, budget, knowledge.files if knowledge else [])
        if contents:
            sections.append("# RELEVANT FILE CONTENTS\n" + contents)
        return "\n\n".join(sections)

    def build_hybrid(self, goal: str, feedback: Feedback | None = None, iteration: int = 1, *,
                     phase_brief: str = "", roadmap_overview: str = "", knowledge: KnowledgeResult | None = None,
                     budget_chars: int = 48000, max_files: int = 12, research: str = "",
                     summary: str = "") -> BudgetedContext:
        """Small initial context: no file contents, the agent fetches what it needs with tools."""
        files = self.workspace.list_files()
        relevant: list[str] = []
        known = set(files)
        for path in (feedback.mentioned_paths() if feedback else []) + list(knowledge.files if knowledge else []):
            match = path if path in known else next((f for f in files if f.endswith("/" + path)), None)
            if match and match not in relevant:
                relevant.append(match)
        relevant = relevant[:max_files]
        failures = review = ""
        if feedback and not feedback.is_empty():
            fb_fail = Feedback(test_failures=feedback.test_failures, test_output=feedback.test_output,
                               rejected=feedback.rejected, command_errors=feedback.command_errors, notes=feedback.notes,
                               debug_hypotheses=feedback.debug_hypotheses)
            fb_review = Feedback(review_summary=feedback.review_summary, review_issues=feedback.review_issues)
            failures = self._problems(fb_fail) if not fb_fail.is_empty() else ""
            review = self._problems(fb_review).replace("# CURRENT PROBLEMS (fix these first)",
                                                       "# REVIEW FEEDBACK (fix these first)") \
                if not fb_review.is_empty() else ""
        tree = "\n".join(files[:300]) + (f"\n[{len(files) - 300} more files: use list_files]" if len(files) > 300 else "")
        sections = [
            ("goal", f"# GOAL\n{goal}\n\n# ITERATION\n{iteration}"),
            ("phase", f"# CURRENT PHASE (implement only this phase)\n{phase_brief}" if phase_brief else ""),
            ("failures", failures),
            ("review", review),
            ("relevant_files", "# FILES\nProject files (contents NOT included: read what you need with the tools):\n"
             + (tree or "(empty project - start from scratch)")
             + ("\n\nMost likely relevant: " + ", ".join(relevant) if relevant else "")),
            ("graph", f"# STRUCTURAL CONTEXT ({knowledge.source})\n{knowledge.text}" if knowledge and knowledge.text else ""),
            ("documentation", f"# ROADMAP\n{roadmap_overview}" if roadmap_overview else ""),
            ("summary", summary), ("research", research),  # auxiliary; empty unless enabled
        ]
        return fit_sections(sections, budget_chars)

    def _problems(self, fb: Feedback) -> str:
        lines = ["# CURRENT PROBLEMS (fix these first)"]
        if fb.test_failures:
            lines.append("## Failing tests\n" + "\n".join(fb.test_failures[:30]))
        if fb.test_output:
            lines.append("## Test output (tail)\n```\n" + fb.test_output[-4000:] + "\n```")
        if fb.review_summary or fb.review_issues:
            lines.append(f"## Reviewer feedback\n{fb.review_summary}")
            for issue in fb.review_issues[:25]:
                loc = f"{issue.get('file')}:{issue.get('line')}" if issue.get("line") else (issue.get("file") or "-")
                fix = f" -> fix: {issue['suggested_fix']}" if issue.get("suggested_fix") else ""
                lines.append(f"- [{issue.get('severity')}/{issue.get('category')}] {loc}: {issue.get('description')}{fix}")
        if fb.rejected:
            lines.append("## Actions rejected by the security policy (do not retry them as-is)\n" + "\n".join(f"- {r}" for r in fb.rejected))
        if fb.command_errors:
            lines.append("## Command errors\n" + "\n".join(fb.command_errors[:10]))
        if fb.notes:
            lines.append("## Notes\n" + "\n".join(f"- {n}" for n in fb.notes))
        if fb.debug_hypotheses:  # after the facts above, which remain the source of truth
            lines.append(fb.debug_hypotheses)
        return "\n\n".join(lines)

    def _relevant_contents(self, files: list[str], feedback: Feedback | None, budget: int,
                           knowledge_files: list[str] | None = None) -> str:
        known = set(files)
        ordered: list[str] = []
        for path in (feedback.mentioned_paths() if feedback else []) + list(knowledge_files or []):
            match = path if path in known else next((f for f in files if f.endswith("/" + path) or path.endswith(f)), None)
            if match and match not in ordered:
                ordered.append(match)
        # Then the rest, smallest first: more files fit, and small files are usually config/entry points.
        rest = sorted((f for f in files if f not in ordered), key=lambda f: self._size(f))
        chunks: list[str] = []
        redactions = 0
        for path in ordered + rest:
            text = self.workspace.read_file(path, MAX_FILE_CHARS)
            if text is None:
                continue
            header = f"{path} (sha256:{content_hash(text)})" if self.show_hashes else path  # sha of the real file
            text, count = self.redactor.apply(text)
            chunk = f"## {header}\n```\n{text}\n```"
            if len(chunk) > budget:
                if path in ordered:  # still show a problem file partially
                    chunks.append(chunk[: max(budget, 0)] + "\n... [truncated]")
                break
            chunks.append(chunk)
            redactions += count
            budget -= len(chunk)
        self.last_files_included = len(chunks)  # metric only: how many files legacy mode pushed
        note = redaction_note(redactions, "file content") if redactions else ""
        return note + "\n\n".join(chunks)

    def _size(self, rel: str) -> int:
        try:
            return (self.workspace.root / rel).stat().st_size
        except OSError:
            return 1 << 30
