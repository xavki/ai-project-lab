"""Guidance = selected skills (+ ECC implementations and language rules when available)."""

from __future__ import annotations

from dataclasses import replace

from ..config import Settings
from .registry import Skill, SkillRegistry, load_skill_file, parse_frontmatter

ECC_MODES = ("off", "append", "prefer")


class Guidance:
    def __init__(self, settings: Settings):
        self.registry = SkillRegistry.from_dir(settings.skills_dir)
        self.max_chars = settings.skills_max_chars
        self.ecc_mode = (settings.get("ECC_SKILLS", "append") or "append").lower()
        self.ecc_rules = (settings.get("ECC_RULES", "true") or "true").lower() == "true"
        self.ecc = None
        if settings.ecc_enabled and self.ecc_mode in ECC_MODES:
            from ..integrations.claude.everything_claude_code import EverythingClaudeCode, find_ecc
            root = find_ecc(settings.get("ECC_PATH"))
            self.ecc = EverythingClaudeCode(root) if root else None

    def status(self) -> str:
        ecc = f", ECC {self.ecc.version} ({self.ecc_mode})" if self.ecc else ""
        return f"{len(self.registry.skills)} native skills{ecc}"

    def _implementation(self, skill: Skill) -> Skill:
        """Native skill, optionally backed by its ECC implementation."""
        if not (self.ecc and skill.ecc and self.ecc_mode != "off"):
            return skill
        ecc_skill = self.ecc.skill(skill.ecc)
        if ecc_skill is None:
            return skill
        if self.ecc_mode == "prefer":
            return replace(skill, body=ecc_skill.body, source=ecc_skill.source)
        return replace(skill, body=skill.body.rstrip() + f"\n\n#### From ECC `{skill.ecc}`\n" + ecc_skill.body,
                       source=f"native + {ecc_skill.source}")

    def for_role(self, role: str, text: str, files: list[str]) -> tuple[str, list[str]]:
        """(guidance text for the system prompt, names of the skills used)."""
        chosen = [self._implementation(s) for s in self.registry.select(text, files, role, max_chars=self.max_chars)]
        parts = []
        if chosen:
            parts.append("SKILLS (apply them where relevant)\n" + self.registry.render(chosen, self.max_chars))
        if self.ecc and self.ecc_rules and role in ("developer", "reviewer"):
            rules = self.ecc.rules_for(files)
            if rules:
                parts.append("LANGUAGE RULES (Everything Claude Code)\n" + rules)
        return "\n\n".join(parts), [s.name for s in chosen]


__all__ = ["Guidance", "Skill", "SkillRegistry", "load_skill_file", "parse_frontmatter"]
