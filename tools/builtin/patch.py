"""Patch/Apply tool for FmusCoder.

Allows applying unified diffs to files.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


@dataclass
class Hunk:
    """A hunk in a unified diff."""

    old_start: int
    old_lines: int
    new_start: int
    new_lines: int
    content: str


@dataclass
class FilePatch:
    """A patch for a single file."""

    old_path: str
    new_path: str
    hunks: list[Hunk]


def parse_unified_diff(diff: str) -> list[FilePatch]:
    """Parse a unified diff string into file patches.

    Args:
        diff: Unified diff string

    Returns:
        List of FilePatch objects
    """
    patches: list[FilePatch] = []
    current_file: FilePatch | None = None
    current_hunk: Hunk | None = None

    lines = diff.split("\n")

    i = 0
    while i < len(lines):
        line = lines[i]

        # File header
        if line.startswith("--- "):
            # Get old file path
            old_path = line[4:].strip()
            if old_path == "/dev/null":
                old_path = ""

            # Look for new file path
            new_path = ""
            if i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
                new_path = lines[i + 1][4:].strip()
                if new_path == "/dev/null":
                    new_path = ""
                i += 1

            current_file = FilePatch(
                old_path=old_path,
                new_path=new_path,
                hunks=[],
            )
            patches.append(current_file)
            i += 1
            continue

        # Hunk header
        hunk_match = re.match(r"@@ -(\d+),?(\d*) \+(\d+),?(\d*) @@", line)
        if hunk_match:
            old_start = int(hunk_match.group(1))
            old_lines = int(hunk_match.group(2)) if hunk_match.group(2) else 1
            new_start = int(hunk_match.group(3))
            new_lines = int(hunk_match.group(4)) if hunk_match.group(4) else 1

            current_hunk = Hunk(
                old_start=old_start,
                old_lines=old_lines,
                new_start=new_start,
                new_lines=new_lines,
                content="",
            )
            if current_file:
                current_file.hunks.append(current_hunk)
            i += 1
            continue

        # Hunk content
        if (
            current_hunk
            and line
            and (line.startswith("+") or line.startswith("-") or line.startswith(" "))
        ):
            current_hunk.content += line[1:] + "\n"

        i += 1

    return patches


def apply_patch(content: str, patch: FilePatch) -> str:
    """Apply a patch to file content.

    Args:
        content: Original file content
        patch: FilePatch to apply

    Returns:
        Patched content
    """
    lines = content.split("\n") if content else []

    # Process hunks in reverse order to maintain line numbers
    for hunk in reversed(patch.hunks):
        old_start = hunk.old_start - 1  # Convert to 0-indexed
        old_lines = hunk.old_lines
        new_lines = hunk.new_lines

        # Parse the hunk content
        hunk_lines = hunk.content.strip().split("\n")
        added_lines: list[str] = []
        removed_count = 0

        for hunk_line in hunk_lines:
            if hunk_line.startswith("+"):
                added_lines.append(hunk_line[1:])
            elif hunk_line.startswith("-"):
                removed_count += 1
            elif hunk_line.startswith(" "):
                # Context line - skip in removed, keep in added
                if removed_count > 0:
                    removed_count -= 1
                else:
                    added_lines.append(hunk_line[1:])

        # Replace old lines with new lines
        new_lines_list = lines[:old_start] + added_lines + lines[old_start + removed_count :]
        lines = new_lines_list

    return "\n".join(lines)


class ApplyPatchParameters(ToolParameters):
    """Parameters for the apply_patch tool."""

    patch: str = Field(..., description="The unified diff/patch to apply")
    path: str | None = Field(
        None,
        description="Optional: specific file path to apply patch to (if patch contains multiple files)",
    )


class ApplyPatchTool(Tool):
    """Tool for applying unified diffs to files.

    Accepts unified diff format and applies the changes to the appropriate files.
    """

    tool_id = "apply_patch"
    description = (
        "Apply a unified diff/patch to files. Input should be a standard unified diff format."
    )
    parameters = ApplyPatchParameters

    async def execute(self, params: ApplyPatchParameters, ctx: ToolContext) -> ToolResult:
        """Apply a patch to files."""
        try:
            diff = params.patch.strip()

            if not diff:
                return ToolResult(
                    output="Error: Empty patch",
                    success=False,
                )

            # Parse the diff
            patches = parse_unified_diff(diff)

            if not patches:
                return ToolResult(
                    output="Error: Could not parse patch",
                    success=False,
                )

            results: list[str] = []

            for patch in patches:
                # Determine target file
                target_path = patch.new_path or patch.old_path
                if not target_path:
                    continue

                # Handle optional path filter
                if params.path and target_path != params.path:
                    continue

                # Resolve path relative to working directory
                if not target_path.startswith("/"):
                    target_path = str(Path(ctx.working_dir) / target_path)

                # Read existing file
                file_path = Path(target_path)
                if file_path.exists():
                    original_content = file_path.read_text(encoding="utf-8")
                else:
                    original_content = ""

                # Apply patch
                patched_content = apply_patch(original_content, patch)

                # Write the file
                file_path.parent.mkdir(parents=True, exist_ok=True)
                file_path.write_text(patched_content, encoding="utf-8")

                results.append(f"Applied patch to {target_path}")

            if not results:
                return ToolResult(
                    output="Error: No files were patched (check path filter)",
                    success=False,
                )

            return ToolResult(
                output="\n".join(results),
                metadata={
                    "files_patched": len(results),
                    "patches": [p.new_path or p.old_path for p in patches],
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error applying patch: {e}",
                success=False,
            )


class DiffParameters(ToolParameters):
    """Parameters for the diff tool."""

    path: str = Field(..., description="Path to the file to diff")
    compare_with: str | None = Field(None, description="Optional: path to compare against")


class DiffTool(Tool):
    """Tool for generating diffs between files or versions."""

    tool_id = "diff"
    description = "Generate a unified diff for a file. Can compare with another path or show unstaged changes."
    parameters = DiffParameters

    async def execute(self, params: DiffParameters, ctx: ToolContext) -> ToolResult:
        """Generate a diff."""
        try:
            from fmuscoder.utils.git import get_diff

            path = params.path
            compare_with = params.compare_with

            diff_output = get_diff(path, compare_with, ctx.working_dir)

            if not diff_output:
                return ToolResult(
                    output="No changes detected",
                )

            return ToolResult(
                output=diff_output,
                metadata={"path": path, "compare_with": compare_with},
            )

        except Exception as e:
            return ToolResult(
                output=f"Error generating diff: {e}",
                success=False,
            )
