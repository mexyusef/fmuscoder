"""Write file contents tool."""

import asyncio
from pathlib import Path

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult
from fmuscoder.lsp.manager import diagnostics_for_file

logger = structlog.get_logger()


class WriteParameters(ToolParameters):
    """Parameters for the write tool."""

    path: str = Field(..., description="Path to the file to write")
    content: str = Field(..., description="Content to write to the file")
    overwrite: bool = Field(False, description="Whether to overwrite existing file")


class WriteTool(Tool):
    """Tool for writing file contents."""

    tool_id = "write"
    description = "Write content to a file. Creates parent directories if needed."
    parameters = WriteParameters

    async def execute(self, params: WriteParameters, ctx: ToolContext) -> ToolResult:
        """Write content to a file."""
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

            # Check if file exists and overwrite is not allowed
            if file_path.exists() and not params.overwrite:
                return ToolResult(
                    output=f"Error: File already exists. Use overwrite=true to replace it.",
                    success=False,
                )

            # Create parent directories
            await asyncio.to_thread(file_path.parent.mkdir, parents=True, exist_ok=True)

            # Write file
            await asyncio.to_thread(file_path.write_text, params.content, encoding="utf-8")

            action = "overwritten" if params.overwrite and file_path.exists() else "created"
            line_count = len(params.content.splitlines())

            diagnostics = await diagnostics_for_file(str(file_path))
            output = f"File {action}: {params.path} ({line_count} lines)"
            if diagnostics:
                output = output + f"\n\n{diagnostics}"

            return ToolResult(
                output=output,
                metadata={
                    "path": str(file_path),
                    "lines": line_count,
                    "action": action,
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error writing file: {e}",
                success=False,
            )
