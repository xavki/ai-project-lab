"""Skills: model-independent guidance injected into agents when relevant.

A skill is a Markdown file with a small frontmatter:

    ---
    name: fastapi
    description: FastAPI service patterns
    triggers: fastapi, uvicorn, pydantic      # keywords in goal/phase/problems/file names
    roles: developer, reviewer                 # who receives it
    ecc: fastapi-patterns                      # optional Everything Claude Code skill that backs it
    ---
    body...

Native skills live in `skills/<category>/*.md`. When an ECC implementation is
available (see integrations/claude/everything_claude_code.py) its content can
replace or extend the native body - AI Project Lab keeps working without it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

FRONTMATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.S)
WORD = re.compile(r"[a-z0-9_.+#-]+")


def parse_frontmatter(text: str) -> tuple[dict[str, str | list[str]], str]:
    """Tolerant subset of YAML: top-level `key: value` and `key:` + `- item` lists."""
    match = FRONTMATTER.match(text)
    if not match:
        return {}, text
    meta: dict[str, str | list[str]] = {}
    current_list: str | None = None
    for line in match.group(1).splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if line.startswith((" ", "\t")):
            item = line.strip()
            if current_list and item.startswith("- "):
                value = meta.setdefault(current_list, [])
                if isinstance(value, list):
                    value.append(item[2:].strip().strip("\"'"))
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        current_list = key if not value else None
        if value:
            meta[key] = value.strip("\"'")
    return meta, text[match.end():]


def _as_list(value: str | list[str] | None) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [v.strip().lower() for v in value if v.strip()]
    return [v.strip().lower() for v in value.strip("[]").split(",") if v.strip()]


@dataclass
class Skill:
    name: str
    description: str
    body: str
    category: str = ""
    triggers: list[str] = field(default_factory=list)
    roles: list[str] = field(default_factory=lambda: ["developer"])
    ecc: str | None = None
    source: str = "native"

    def render(self, max_chars: int) -> str:
        body = self.body.strip()
        if len(body) > max_chars:
            cut = body[:max_chars]
            boundary = cut.rfind("\n## ")
            body = (cut[:boundary] if boundary > max_chars // 2 else cut).rstrip() + "\n[...skill truncated]"
        return f"### Skill: {self.name} ({self.source})\n{self.description}\n\n{body}"


def load_skill_file(path: Path, category: str = "") -> Skill | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    meta, body = parse_frontmatter(text)
    name = str(meta.get("name") or path.stem)
    return Skill(name=name, description=str(meta.get("description", "")), body=body, category=category,
                 triggers=_as_list(meta.get("triggers")), roles=_as_list(meta.get("roles")) or ["developer"],
                 ecc=str(meta["ecc"]) if meta.get("ecc") else None)


class SkillRegistry:
    def __init__(self, skills: list[Skill] | None = None):
        self.skills = list(skills or [])

    @classmethod
    def from_dir(cls, root: Path) -> SkillRegistry:
        skills = []
        if root.is_dir():
            for path in sorted(root.rglob("*.md")):
                if path.name.lower() == "readme.md":
                    continue
                skill = load_skill_file(path, path.parent.name if path.parent != root else "")
                if skill:
                    skills.append(skill)
        return cls(skills)

    def names(self) -> list[str]:
        return [s.name for s in self.skills]

    def select(self, text: str, files: list[str], role: str, *, max_skills: int = 3,
               max_chars: int = 6000) -> list[Skill]:
        """Skills whose triggers appear in the task text or in the project's file names/extensions."""
        haystack = set(WORD.findall(text.lower()))
        exts = {"." + f.rsplit(".", 1)[-1].lower() for f in files if "." in f.rsplit("/", 1)[-1]}
        names = {f.rsplit("/", 1)[-1].lower() for f in files}
        scored = []
        for skill in self.skills:
            if role not in skill.roles:
                continue
            score = 0
            for trigger in skill.triggers:
                if trigger == "*":
                    score += 0.5
                elif trigger.startswith(".") and trigger in exts:
                    score += 1
                elif trigger in haystack or trigger in names:
                    score += 2
            if score > 0:
                scored.append((score, skill.name, skill))
        scored.sort(key=lambda s: (-s[0], s[1]))
        chosen, used = [], 0
        for _, _, skill in scored[:max_skills]:
            size = min(len(skill.body), max_chars // max(1, max_skills))
            if used + size > max_chars:
                break
            chosen.append(skill)
            used += size
        return chosen

    def render(self, skills: list[Skill], max_chars: int = 6000) -> str:
        if not skills:
            return ""
        per_skill = max_chars // len(skills)
        return "\n\n".join(s.render(per_skill) for s in skills)
