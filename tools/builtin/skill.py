"""Skill tools for FmusCoder."""

from pydantic import Field

from fmuscoder.skills import get_skill, list_skills, load_skills
from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


class SkillListParameters(ToolParameters):
    """Parameters for listing skills."""

    scope: str | None = Field(
        None,
        description="Filter by scope: 'global', 'project', or 'all' (default)",
    )


class SkillTool(Tool):
    """Tool for listing and retrieving skills.

    Skills are reusable capabilities loaded from SKILL.md files
    in configured skill directories. Use this tool to discover
    available skills that can help with specific tasks.
    """

    tool_id = "skill"
    description = "List available skills or get details about a specific skill. Skills are reusable capabilities loaded from SKILL.md files."
    parameters = SkillListParameters

    async def execute(self, params: SkillListParameters, ctx: ToolContext) -> ToolResult:
        """List or show skill details."""
        try:
            # Load skills for current working directory
            load_skills(ctx.working_dir)

            skills = list_skills()

            if not skills:
                return ToolResult(
                    output="No skills found. Skills are loaded from:\n"
                    "  - ~/.fmuscoder/skills/\n"
                    "  - .fmuscoder/skills/ (project)\n"
                    "  - .claude/skills/ (compatibility)\n"
                    "  - .agents/skills/ (compatibility)\n"
                    "\nEach skill directory should contain SKILL.md files.",
                )

            # Format skills list
            lines = [f"Available Skills ({len(skills)}):\n"]

            for skill in skills:
                lines.append(f"## {skill.name}")
                if skill.description:
                    lines.append(f"   {skill.description}")
                lines.append(f"   Location: {skill.location}")
                lines.append("")

            return ToolResult(
                output="\n".join(lines),
                metadata={"skill_count": len(skills), "skills": [s.name for s in skills]},
            )

        except Exception as e:
            return ToolResult(
                output=f"Error listing skills: {e}",
                success=False,
            )


class SkillShowParameters(ToolParameters):
    """Parameters for showing skill details."""

    name: str = Field(..., description="Name of the skill to show")
    show_content: bool = Field(
        False,
        description="Whether to show the full skill content",
    )


class SkillShowTool(Tool):
    """Tool for showing skill details and content."""

    tool_id = "skill_show"
    description = "Show detailed information about a specific skill, including its full content."
    parameters = SkillShowParameters

    async def execute(self, params: SkillShowParameters, ctx: ToolContext) -> ToolResult:
        """Show skill details."""
        try:
            # Load skills for current working directory
            load_skills(ctx.working_dir)

            skill = get_skill(params.name)

            if not skill:
                available = [s.name for s in list_skills()]
                available_str = ", ".join(available) if available else "none"
                return ToolResult(
                    output=f"Skill '{params.name}' not found.\n"
                    f"Available skills: {available_str}",
                    success=False,
                )

            lines = [f"# Skill: {skill.name}\n"]
            lines.append(f"**Description:** {skill.description}\n")
            lines.append(f"**Location:** {skill.location}\n")

            if params.show_content:
                lines.append("\n---\n")
                lines.append("## Content\n")
                lines.append(skill.content)
            else:
                # Show first 500 chars of content
                preview = skill.content[:500]
                if len(skill.content) > 500:
                    preview += "\n... (use show_content=true for full content)"
                lines.append("\n---\n")
                lines.append("## Preview\n")
                lines.append(preview)

            return ToolResult(
                output="\n".join(lines),
                metadata={"skill_name": skill.name, "location": skill.location},
            )

        except Exception as e:
            return ToolResult(
                output=f"Error showing skill: {e}",
                success=False,
            )
