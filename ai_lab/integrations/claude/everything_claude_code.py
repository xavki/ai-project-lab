"""Everything Claude Code (ECC) integration.

ECC is an optional, Claude-specific ecosystem. AI Project Lab only *reads* it:
- skills: a native skill with `ecc: <name>` can be backed by ECC's SKILL.md;
- rules: ECC's per-language rules (`rules/<lang>/*.md`, a few hundred bytes
  each, with `paths:` globs) are added for the languages present in the project.
Nothing here is required: without ECC every function returns empty results.
"""

from __future__ import annotations

import fnmatch
from pathlib import Path

from ...skills.registry import Skill, parse_frontmatter

RULE_FILES = ("coding-style.md", "security.md", "testing.md", "patterns.md")
LANGUAGE_DIRS = {
    ".py": "python", ".pyi": "python", ".ts": "typescript", ".tsx": "typescript", ".js": "typescript",
    ".jsx": "typescript", ".go": "golang", ".rs": "rust", ".java": "java", ".kt": "kotlin", ".cs": "csharp",
    ".php": "php", ".rb": "ruby", ".swift": "swift", ".dart": "dart", ".cpp": "cpp", ".cc": "cpp", ".vue": "vue",
}
MAX_RULE_CHARS = 2500


def find_ecc(explicit: str | None = None) -> Path | None:
    """Locate the ECC checkout: explicit path, or the newest Claude Code plugin cache version."""
    if explicit:
        path = Path(explicit).expanduser()
        return path if (path / "skills").is_dir() else None
    base = Path.home() / ".claude" / "plugins" / "cache" / "ecc" / "ecc"
    if not base.is_dir():
        return None
    versions = sorted((p for p in base.iterdir() if (p / "skills").is_dir()),
                      key=lambda p: [int(x) if x.isdigit() else x for x in p.name.split(".")])
    return versions[-1] if versions else None


class EverythingClaudeCode:
    def __init__(self, root: Path):
        self.root = root

    @property
    def version(self) -> str:
        return self.root.name

    def skill(self, name: str) -> Skill | None:
        path = self.root / "skills" / name / "SKILL.md"
        if not path.is_file() or ".." in name or "/" in name or "\\" in name:
            return None
        meta, body = parse_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
        return Skill(name=str(meta.get("name") or name), description=str(meta.get("description", "")), body=body,
                     source=f"ecc {self.version}")

    def rules_for(self, files: list[str]) -> str:
        """ECC language rules whose `paths:` globs match files in the project."""
        languages = sorted({LANGUAGE_DIRS[ext] for f in files
                            if (ext := "." + f.rsplit(".", 1)[-1].lower()) in LANGUAGE_DIRS})
        parts = []
        for lang in languages:
            for name in RULE_FILES:
                path = self.root / "rules" / lang / name
                if not path.is_file():
                    continue
                meta, body = parse_frontmatter(path.read_text(encoding="utf-8", errors="replace"))
                globs = meta.get("paths") if isinstance(meta.get("paths"), list) else []
                if globs and not any(fnmatch.fnmatch(f, g.replace("**/", "*")) or fnmatch.fnmatch(f, g) for f in files for g in globs):
                    continue
                parts.append(f"#### ECC {lang}/{name}\n{body.strip()[:MAX_RULE_CHARS]}")
        return "\n\n".join(parts)
