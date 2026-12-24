"""Roadmap model (GSD concepts: goal, requirements, roadmap, phases, verification).

The orchestrator stays the only authority: a Roadmap is data it executes,
not a second orchestrator.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import asdict, dataclass, field

PHASE_STATUSES = ("pending", "in_progress", "completed", "failed")
CRITERION_NUMBER = re.compile(r"-c(\d+)$")


def slugify(text: str, max_len: int = 40) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
    return (slug[:max_len].rstrip("-")) or "phase"


@dataclass
class Requirement:
    id: str
    text: str


@dataclass
class Phase:
    id: str  # "01-foundation"
    title: str
    goal: str
    requirements: list[str] = field(default_factory=list)  # requirement ids
    acceptance_criteria: list[str] = field(default_factory=list)
    tasks: list[str] = field(default_factory=list)
    status: str = "pending"
    iterations: int = 0
    verification: str = ""
    evaluation: dict | None = None  # last EvaluationEngine report for this phase
    # Stable acceptance-criterion ids, parallel to acceptance_criteria ("" = not assigned yet). In JSON each
    # criterion is {"id", "text"}, so reordering or editing roadmap.json by hand keeps id and text together.
    criteria_ids: list[str] = field(default_factory=list)
    criteria_seq: int = 0  # highest criterion number ever handed out in this phase: only grows, ids are never reused

    def __post_init__(self) -> None:
        self.criteria_ids = [cid for cid, _ in self.criteria()]  # always one (possibly empty) id per criterion

    @property
    def criterion_prefix(self) -> str:
        number = self.id.split("-", 1)[0]
        return f"phase-{number}" if number.isdigit() else f"phase-{slugify(self.id)}"

    def criteria(self) -> list[tuple[str, str]]:
        """[(id, text)] - id is "" only before assign_criteria_ids() ran."""
        ids = (self.criteria_ids + [""] * len(self.acceptance_criteria))[: len(self.acceptance_criteria)]
        return list(zip(ids, self.acceptance_criteria, strict=True))

    def assign_criteria_ids(self) -> list[str]:
        """Give a new id to every criterion without one (or with a duplicate). Ids already assigned never change.
        Deterministic: the same persisted phase always gets the same new ids. Returns the ids assigned."""
        ids = [cid for cid, _ in self.criteria()]
        prefix = self.criterion_prefix
        used = [int(m.group(1)) for cid in ids if cid.startswith(prefix + "-c") and (m := CRITERION_NUMBER.search(cid))]
        seq = max([self.criteria_seq, *used])
        seen: set[str] = set()
        assigned = []
        for i, cid in enumerate(ids):
            if not cid or cid in seen:
                seq += 1
                ids[i] = cid = f"{prefix}-c{seq:02d}"
                assigned.append(cid)
            seen.add(cid)
        self.criteria_ids, self.criteria_seq = ids, seq
        return assigned

    def to_dict(self) -> dict:
        data = asdict(self)
        data.pop("criteria_ids")
        data["acceptance_criteria"] = [{"id": cid, "text": text} if cid else {"text": text}
                                       for cid, text in self.criteria()]
        return data

    @classmethod
    def from_dict(cls, data: dict) -> Phase:
        """Accepts criteria as plain strings (plans written before ids existed) or {"id", "text"} objects."""
        texts, ids = [], []
        for item in data.get("acceptance_criteria") or []:
            if isinstance(item, dict):
                texts.append(str(item.get("text") or item.get("criterion") or ""))
                ids.append(str(item.get("id") or ""))
            else:
                texts.append(str(item))
                ids.append("")
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__
                 and k not in ("acceptance_criteria", "criteria_ids")}
        return cls(**known, acceptance_criteria=texts, criteria_ids=ids)

    def brief(self, requirements: dict[str, str]) -> str:
        """What the Developer/Reviewer must know about this phase."""
        lines = [f"Phase {self.id}: {self.title}", f"Phase goal: {self.goal}"]
        if self.requirements:
            lines.append("Requirements covered:")
            lines += [f"- {rid}: {requirements.get(rid, '(unknown)')}" for rid in self.requirements]
        if self.acceptance_criteria:
            lines.append("Acceptance criteria (all must hold, ideally proven by tests):")
            lines += [f"- [{cid}] {text}" if cid else f"- {text}" for cid, text in self.criteria()]
        if self.tasks:
            lines.append("Planned tasks:")
            lines += [f"- {t}" for t in self.tasks]
        return "\n".join(lines)


@dataclass
class Roadmap:
    goal: str
    summary: str = ""
    requirements: list[Requirement] = field(default_factory=list)
    phases: list[Phase] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    planned_by: str = "single-phase"

    @property
    def requirement_map(self) -> dict[str, str]:
        return {r.id: r.text for r in self.requirements}

    def to_dict(self) -> dict:
        data = asdict(self)
        data["phases"] = [p.to_dict() for p in self.phases]
        return data

    def assign_criteria_ids(self) -> list[str]:
        """Ids for criteria that have none yet (new plans, plans saved before ids existed, hand edits)."""
        return [cid for p in self.phases for cid in p.assign_criteria_ids()]

    @classmethod
    def from_dict(cls, data: dict) -> Roadmap:
        return cls(
            goal=data["goal"],
            summary=data.get("summary", ""),
            requirements=[Requirement(**r) for r in data.get("requirements", [])],
            phases=[Phase.from_dict(p) for p in data.get("phases", [])],
            risks=list(data.get("risks", [])),
            assumptions=list(data.get("assumptions", [])),
            planned_by=data.get("planned_by", "single-phase"),
        )

    @classmethod
    def single_phase(cls, goal: str) -> Roadmap:
        """Used when planning is disabled or no planner is configured."""
        return cls(goal=goal, summary="Single phase (no planner).",
                   requirements=[Requirement("REQ-01", goal)],
                   phases=[Phase("01-implementation", "Implementation", goal, ["REQ-01"],
                                 ["The goal is fully implemented", "Automated tests cover the main behaviour and pass"])])

    def overview(self, current: str | None = None) -> str:
        marks = {"completed": "[x]", "in_progress": "[>]", "failed": "[!]", "pending": "[ ]"}
        lines = []
        for p in self.phases:
            here = "  <- CURRENT (only implement this phase)" if p.id == current else ""
            lines.append(f"{marks.get(p.status, '[ ]')} {p.id}: {p.title}{here}")
        return "\n".join(lines)
