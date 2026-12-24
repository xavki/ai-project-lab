"""Planner agent: goal -> requirements, phases, acceptance criteria, risks. Never writes code."""

from __future__ import annotations

from dataclasses import dataclass

from ..errors import AgentOutputError
from ..planning.roadmap import Phase, Requirement, Roadmap, slugify
from .base import Agent, extract_json

MAX_PHASES = 8

SYSTEM_PROMPT = f"""You are the Planner agent of AI Project Lab. You turn a software goal into an executable plan.
You never write code.

Principles:
- Extract concrete, testable requirements (REQ-01, REQ-02...). Do not invent features the goal does not imply.
- Split the work into 1-{MAX_PHASES} phases. Each phase is a small vertical slice that leaves the project
  working and testable. The first phase sets up the foundation (structure, tooling, test setup).
  Small goals need a single phase - do not over-plan.
- Order phases by dependency. Every requirement must be covered by at least one phase.
- Acceptance criteria must be objectively verifiable, preferably by automated tests.
- List real risks and the assumptions you made where the goal is ambiguous.
- Prefer the simplest stack that satisfies the goal. Respect the existing project if there is one.

Reply with ONLY one JSON object:
{{
  "summary": "one paragraph: what will be built and how",
  "requirements": [{{"id": "REQ-01", "text": "..."}}],
  "phases": [
    {{"title": "Foundation", "goal": "what this phase delivers",
      "requirements": ["REQ-01"],
      "acceptance_criteria": ["verifiable statement"],
      "tasks": ["concrete step"]}}
  ],
  "risks": ["..."],
  "assumptions": ["..."]
}}
"""


@dataclass
class PlanningInput:
    goal: str
    files: list[str]
    knowledge: str = ""


def parse_plan(text: str, goal: str) -> Roadmap:
    data = extract_json(text)
    raw_phases = data.get("phases")
    if not isinstance(raw_phases, list) or not raw_phases:
        raise AgentOutputError('"phases" must be a non-empty list')
    requirements = []
    for i, r in enumerate(data.get("requirements") or [], 1):
        if isinstance(r, dict) and r.get("text"):
            requirements.append(Requirement(str(r.get("id") or f"REQ-{i:02d}"), str(r["text"])))
        elif isinstance(r, str) and r.strip():
            requirements.append(Requirement(f"REQ-{i:02d}", r.strip()))
    known = {r.id for r in requirements}
    phases = []
    for i, p in enumerate(raw_phases[:MAX_PHASES], 1):
        if not isinstance(p, dict) or not (p.get("title") or p.get("goal")):
            raise AgentOutputError(f"phase {i} needs a title and a goal")
        title = str(p.get("title") or p.get("goal"))[:80]
        phases.append(Phase(
            id=f"{i:02d}-{slugify(title)}", title=title, goal=str(p.get("goal") or title),
            requirements=[str(x) for x in p.get("requirements") or [] if str(x) in known],
            acceptance_criteria=[str(x) for x in p.get("acceptance_criteria") or []][:12],
            tasks=[str(x) for x in p.get("tasks") or []][:15],
        ))
    as_list = lambda v: [str(x) for x in v] if isinstance(v, list) else []  # noqa: E731
    return Roadmap(goal=goal, summary=str(data.get("summary", "")), requirements=requirements, phases=phases,
                   risks=as_list(data.get("risks")), assumptions=as_list(data.get("assumptions")),
                   planned_by="planner")


class PlannerAgent(Agent):
    name = "planner"

    async def run(self, context: PlanningInput) -> Roadmap:
        parts = [f"# GOAL\n{context.goal}"]
        if context.files:
            parts.append("# EXISTING PROJECT FILES\n" + "\n".join(context.files[:300]))
            if context.knowledge:
                parts.append("# STRUCTURE\n" + context.knowledge[:8000])
        else:
            parts.append("# EXISTING PROJECT FILES\n(empty - new project)")
        system = SYSTEM_PROMPT + (f"\nPROJECT RULES the plan must respect\n{self.rules}\n" if self.rules else "")
        system += f"\n{self.guidance}\n" if self.guidance else ""
        roadmap, response = await self._ask([{"role": "user", "content": "\n\n".join(parts)}], system,
                                            lambda text: parse_plan(text, context.goal), json_mode=True)
        roadmap.planned_by = f"planner ({response.provider}/{response.model})"
        return roadmap
