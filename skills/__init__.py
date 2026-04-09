"""Skills system for FmusCoder.

Allows loading custom skills from SKILL.md files in:
- Global: ~/.fmuscoder/skills/
- Project: .fmuscoder/skills/
- Compatibility: .claude/skills/, .agents/skills/
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import AsyncIterator

import structlog

logger = structlog.get_logger()

# External skill directories to search (compatible with Claude, etc.)
EXTERNAL_DIRS = [".claude", ".agents"]
EXTERNAL_SKILL_PATTERN = "skills/**/SKILL.md"

# FmusCoder specific
OPENCODE_SKILL_PATTERN = "{skill,skills}/**/SKILL.md"
SKILL_PATTERN = "**/SKILL.md"


@dataclass
class SkillInfo:
    """Information about a skill."""

    name: str
    description: str
    location: str
    content: str


class SkillManager:
    """Manages skills for FmusCoder."""

    def __init__(self) -> None:
        self._skills: dict[str, SkillInfo] = {}
        self._skill_dirs: list[str] = []

    def load_skills(self, working_dir: str | None = None) -> None:
        """Load all skills from configured directories."""
        self._skills = {}
        self._skill_dirs = []

        # Load global skills
        global_dirs = [
            Path.home() / ".fmuscoder" / "skills",
            Path.home() / ".fmuscoder" / "skill",
        ]
        for global_dir in global_dirs:
            if global_dir.exists():
                self._scan_directory(str(global_dir), "global")

        # Load project skills
        if working_dir:
            project_dirs = [
                Path(working_dir) / ".fmuscoder" / "skills",
                Path(working_dir) / ".fmuscoder" / "skill",
            ]
            for project_dir in project_dirs:
                if project_dir.exists():
                    self._scan_directory(str(project_dir), "project")

            # Also check .claude and .agents for compatibility
            for ext_dir in EXTERNAL_DIRS:
                ext_path = Path(working_dir) / ext_dir / "skills"
                if ext_path.exists():
                    self._scan_directory(str(ext_path), "external")

        logger.info(f"Loaded {len(self._skills)} skills from {len(self._skill_dirs)} directories")

    def _scan_directory(self, directory: str, scope: str) -> None:
        """Scan a directory for SKILL.md files."""
        from fmuscoder.utils.glob import glob_scan

        skill_dir = Path(directory)
        self._skill_dirs.append(directory)

        # Find all SKILL.md files
        for skill_file in skill_dir.rglob("SKILL.md"):
            try:
                skill = self._parse_skill_file(str(skill_file))
                if skill:
                    # Warn on duplicate
                    if skill.name in self._skills:
                        logger.warning(
                            "duplicate_skill_name",
                            name=skill.name,
                            existing=self._skills[skill.name].location,
                            duplicate=skill_file,
                        )
                    self._skills[skill.name] = skill
            except Exception as e:
                logger.error("failed_to_load_skill", path=skill_file, error=str(e))

    def _parse_skill_file(self, filepath: str) -> SkillInfo | None:
        """Parse a SKILL.md file."""
        from fmuscoder.utils.markdown import parse_frontmatter

        content = Path(filepath).read_text(encoding="utf-8")
        frontmatter, body = parse_frontmatter(content)

        name = frontmatter.get("name", "")
        description = frontmatter.get("description", "")

        if not name:
            logger.warning("skill_missing_name", path=filepath)
            return None

        return SkillInfo(
            name=name,
            description=description,
            location=filepath,
            content=body.strip(),
        )

    def get(self, name: str) -> SkillInfo | None:
        """Get a skill by name."""
        return self._skills.get(name)

    def list(self) -> list[SkillInfo]:
        """List all skills."""
        return list(self._skills.values())

    def list_names(self) -> list[str]:
        """List all skill names."""
        return list(self._skills.keys())

    def dirs(self) -> list[str]:
        """List all skill directories."""
        return self._skill_dirs


# Global skill manager instance
_skill_manager: SkillManager | None = None


def get_skill_manager() -> SkillManager:
    """Get the global skill manager instance."""
    global _skill_manager
    if _skill_manager is None:
        _skill_manager = SkillManager()
    return _skill_manager


def load_skills(working_dir: str | None = None) -> None:
    """Load all skills."""
    manager = get_skill_manager()
    manager.load_skills(working_dir)


def get_skill(name: str) -> SkillInfo | None:
    """Get a skill by name."""
    return get_skill_manager().get(name)


def list_skills() -> list[SkillInfo]:
    """List all skills."""
    return get_skill_manager().list()
