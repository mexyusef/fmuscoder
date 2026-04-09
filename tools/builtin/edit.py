"""Edit file tool - apply string replacements."""

import asyncio
from pathlib import Path

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult
from fmuscoder.lsp.manager import diagnostics_for_file

logger = structlog.get_logger()


class EditParameters(ToolParameters):
    """Parameters for the edit tool."""

    path: str = Field(..., description="Path to the file to edit")
    old_string: str = Field(..., description="String to replace (must match exactly)")
    new_string: str = Field(..., description="String to replace with")


class EditTool(Tool):
    """Tool for editing files by replacing strings."""

    tool_id = "edit"
    description = "Edit a file by replacing a specific string with another. The old_string must match exactly."
    parameters = EditParameters

    async def execute(self, params: EditParameters, ctx: ToolContext) -> ToolResult:
        """Apply a string replacement to a file."""
        try:
            file_path = Path(params.path)
            if not file_path.is_absolute():
                file_path = Path(ctx.working_dir) / file_path

            file_path = file_path.resolve()

            # Security check
            try:
                file_path.relative_to(Path(ctx.working_dir).resolve())
            except ValueError:
                return ToolResult(
                    output=f"Error: Path '{params.path}' is outside the working directory",
                    success=False,
                )

            if not file_path.exists():
                return ToolResult(
                    output=f"Error: File not found: {params.path}",
                    success=False,
                )

            # Read content
            content = await asyncio.to_thread(file_path.read_text, encoding="utf-8")

            # Check if old_string exists
            if params.old_string not in content:
                return ToolResult(
                    output=f"Error: Could not find the specified text in {params.path}",
                    success=False,
                )

            # Count occurrences
            occurrences = content.count(params.old_string)
            if occurrences > 1:
                return ToolResult(
                    output=f"Error: Found {occurrences} occurrences of the text. Please be more specific.",
                    success=False,
                )

            # Apply replacement
            new_content = content.replace(params.old_string, params.new_string, 1)

            # Write back
            await asyncio.to_thread(file_path.write_text, new_content, encoding="utf-8")

            old_lines = len(params.old_string.splitlines())
            new_lines = len(params.new_string.splitlines())

            diagnostics = await diagnostics_for_file(str(file_path))
            output = (
                f"Edited {params.path}: replaced {old_lines} lines with {new_lines} lines"
            )
            if diagnostics:
                output = output + f"\n\n{diagnostics}"

            return ToolResult(
                output=output,
                metadata={
                    "path": str(file_path),
                    "old_lines": old_lines,
                    "new_lines": new_lines,
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error editing file: {e}",
                success=False,
            )
