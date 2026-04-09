"""Worktree management tools for FmusCoder."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Literal

from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


class WorktreeListParameters(ToolParameters):
    """Parameters for listing worktrees."""


class WorktreeTool(Tool):
    """Tool for managing git worktrees."""

    tool_id = "worktree"
    description = "Manage git worktrees. Use to list, create, or remove worktrees."
    parameters = WorktreeListParameters

    async def execute(self, params: WorktreeListParameters, ctx: ToolContext) -> ToolResult:
        """List git worktrees."""
        try:
            result = subprocess.run(
                ["git", "worktree", "list", "--porcelain"],
                cwd=ctx.working_dir,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                return ToolResult(
                    output=f"Error: Not a git repository or git worktree not supported",
                    success=False,
                )

            worktrees = self._parse_worktree_list(result.stdout)
            if not worktrees:
                return ToolResult(output="No worktrees found")

            lines = ["Git Worktrees:\n"]
            for wt in worktrees:
                lines.append(f"  {wt['path']}")
                if wt.get("branch"):
                    lines.append(f"    Branch: {wt['branch']}")
                if wt.get("HEAD"):
                    lines.append(f"    HEAD: {wt['HEAD']}")
                lines.append("")

            return ToolResult(output="\n".join(lines))

        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)

    def _parse_worktree_list(self, output: str) -> list[dict]:
        """Parse git worktree list output."""
        worktrees = []
        current = {}

        for line in output.split("\n"):
            if line.startswith("worktree "):
                if current:
                    worktrees.append(current)
                current = {"path": line[9:].strip()}
            elif line.startswith("branch "):
                current["branch"] = line[7:].strip()
            elif line.startswith("HEAD "):
                current["HEAD"] = line[5:].strip()

        if current:
            worktrees.append(current)

        return worktrees


class WorktreeCreateParameters(ToolParameters):
    """Parameters for creating a worktree."""

    path: str = Field(..., description="Path for the new worktree")
    branch: str | None = Field(None, description="Branch to create worktree from")
    create_branch: bool = Field(False, description="Create a new branch")


class WorktreeCreateTool(Tool):
    """Tool for creating git worktrees."""

    tool_id = "worktree_create"
    description = "Create a new git worktree."
    parameters = WorktreeCreateParameters

    async def execute(self, params: WorktreeCreateParameters, ctx: ToolContext) -> ToolResult:
        """Create a new worktree."""
        try:
            cmd = ["git", "worktree", "add"]

            if params.create_branch and params.branch:
                cmd.extend(["-b", params.branch])
            elif params.branch:
                cmd.extend(["-b", params.branch or "main"])

            cmd.append(params.path)

            result = subprocess.run(
                cmd,
                cwd=ctx.working_dir,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                return ToolResult(
                    output=f"Error creating worktree: {result.stderr}",
                    success=False,
                )

            return ToolResult(
                output=f"Created worktree at {params.path}",
                metadata={"path": params.path, "branch": params.branch},
            )

        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)


class WorktreeRemoveParameters(ToolParameters):
    """Parameters for removing a worktree."""

    path: str = Field(..., description="Path of the worktree to remove")
    force: bool = Field(False, description="Force removal")


class WorktreeRemoveTool(Tool):
    """Tool for removing git worktrees."""

    tool_id = "worktree_remove"
    description = "Remove a git worktree."
    parameters = WorktreeRemoveParameters

    async def execute(self, params: WorktreeRemoveParameters, ctx: ToolContext) -> ToolResult:
        """Remove a worktree."""
        try:
            cmd = ["git", "worktree", "remove"]
            if params.force:
                cmd.append("--force")
            cmd.append(params.path)

            result = subprocess.run(
                cmd,
                cwd=ctx.working_dir,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                return ToolResult(
                    output=f"Error removing worktree: {result.stderr}",
                    success=False,
                )

            return ToolResult(
                output=f"Removed worktree at {params.path}",
                metadata={"path": params.path},
            )

        except Exception as e:
            return ToolResult(output=f"Error: {e}", success=False)
