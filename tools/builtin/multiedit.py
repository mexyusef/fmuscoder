"""Multi-edit tool - apply multiple edits to a file in one operation."""

import asyncio
from pathlib import Path

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult
from fmuscoder.lsp.manager import diagnostics_for_file
from fmuscoder.tools.builtin.edit import EditTool

logger = structlog.get_logger()


class EditOperation(ToolParameters):
    """Single edit operation."""

    old_string: str = Field(..., description="String to replace (must match exactly)")
    new_string: str = Field(..., description="String to replace with")


class MultiEditParameters(ToolParameters):
    """Parameters for the multi-edit tool."""

    path: str = Field(..., description="Path to the file to edit")
    edits: list[EditOperation] = Field(
        ..., description="Array of edit operations to apply sequentially"
    )


class MultiEditTool(Tool):
    """Tool for applying multiple edits to a file in one operation.

    This is more efficient than calling edit multiple times, as it:
    1. Reads the file once
    2. Applies all edits sequentially
    3. Writes the file once
    4. Provides aggregated results

    If any edit fails, all changes are rolled back.
    """

    tool_id = "multiedit"
    description = """Apply multiple edits to a file in one operation.

This is more efficient than calling edit multiple times for complex changes.
Edits are applied sequentially - each edit sees the result of the previous one.
If any edit fails, no changes are made to the file.

Example:
  {
    "path": "src/main.py",
    "edits": [
      {"old_string": "def foo():", "new_string": "def foo() -> int:"},
      {"old_string": "return 42", "new_string": "return 42  # The answer"}
    ]
  }
"""
    parameters = MultiEditParameters

    async def execute(self, params: MultiEditParameters, ctx: ToolContext) -> ToolResult:
        """Apply multiple string replacements to a file."""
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

            # Read content once
            content = await asyncio.to_thread(file_path.read_text, encoding="utf-8")
            original_content = content

            applied_edits = []
            failed_edit = None

            # Apply edits sequentially
            for i, edit in enumerate(params.edits):
                if edit.old_string not in content:
                    failed_edit = {
                        "index": i,
                        "old_string": edit.old_string[:50] + "..."
                        if len(edit.old_string) > 50
                        else edit.old_string,
                        "error": "Could not find the specified text",
                    }
                    break

                occurrences = content.count(edit.old_string)
                if occurrences > 1:
                    failed_edit = {
                        "index": i,
                        "old_string": edit.old_string[:50] + "..."
                        if len(edit.old_string) > 50
                        else edit.old_string,
                        "error": f"Found {occurrences} occurrences - be more specific",
                    }
                    break

                # Apply this edit
                content = content.replace(edit.old_string, edit.new_string, 1)
                applied_edits.append(
                    {
                        "index": i,
                        "old_lines": len(edit.old_string.splitlines()),
                        "new_lines": len(edit.new_string.splitlines()),
                    }
                )

            # If any edit failed, rollback
            if failed_edit:
                return ToolResult(
                    output=f"Error on edit {failed_edit['index'] + 1}: {failed_edit['error']}\n"
                    f"No changes were made to the file.",
                    success=False,
                    metadata={
                        "failed_edit": failed_edit,
                        "applied_before_failure": len(applied_edits),
                    },
                )

            # All edits applied successfully - write back
            await asyncio.to_thread(file_path.write_text, content, encoding="utf-8")

            total_old_lines = sum(e["old_lines"] for e in applied_edits)
            total_new_lines = sum(e["new_lines"] for e in applied_edits)

            diagnostics = await diagnostics_for_file(str(file_path))
            output = (
                f"Applied {len(applied_edits)} edits to {params.path}\n"
                f"Total: {total_old_lines} lines replaced with {total_new_lines} lines"
            )
            if diagnostics:
                output = output + f"\n\n{diagnostics}"

            return ToolResult(
                output=output,
                metadata={
                    "path": str(file_path),
                    "edits_applied": len(applied_edits),
                    "total_old_lines": total_old_lines,
                    "total_new_lines": total_new_lines,
                    "edit_details": applied_edits,
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error applying multi-edit: {e}",
                success=False,
            )
