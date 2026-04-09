"""Read file contents tool."""

import asyncio
from pathlib import Path

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult

logger = structlog.get_logger()


class ReadParameters(ToolParameters):
    """Parameters for the read tool."""

    path: str = Field(..., description="Path to the file to read")
    offset: int | None = Field(None, description="Line number to start reading from (1-indexed)")
    limit: int | None = Field(None, description="Maximum number of lines to read")


class ReadTool(Tool):
    """Tool for reading file contents."""

    tool_id = "read"
    description = "Read the contents of a file. Use offset and limit to read specific portions."
    parameters = ReadParameters

    async def execute(self, params: ReadParameters, ctx: ToolContext) -> ToolResult:
        """Read a file and return its contents."""
        try:
            file_path = Path(params.path)
            if not file_path.is_absolute():
                file_path = Path(ctx.working_dir) / file_path

            file_path = file_path.resolve()

            # Security check - allow working_dir and extra_allowed_dirs
            from fmuscoder.config.loader import get_config

            config = get_config()
            allowed_dirs = [Path(ctx.working_dir).resolve()]

            if hasattr(config.tools, "extra_allowed_dirs"):
                for extra_dir in config.tools.extra_allowed_dirs:
                    allowed_dirs.append(Path(extra_dir).expanduser().resolve())

            is_allowed = False
            for allowed_dir in allowed_dirs:
                try:
                    file_path.relative_to(allowed_dir)
                    is_allowed = True
                    break
                except ValueError:
                    continue

            if not is_allowed:
                return ToolResult(
                    output=f"Error: Path '{params.path}' is outside the working directory. Add it to [tools.extra_allowed_dirs] in config to allow access.",
                    success=False,
                )

            if not file_path.exists():
                return ToolResult(
                    output=f"Error: File not found: {params.path}",
                    success=False,
                )

            if not file_path.is_file():
                return ToolResult(
                    output=f"Error: Path is not a file: {params.path}",
                    success=False,
                )

            # Read file content
            content = await asyncio.to_thread(file_path.read_text, encoding="utf-8")
            lines = content.splitlines()

            # Apply offset and limit
            start = (params.offset - 1) if params.offset else 0
            start = max(0, start)

            if params.limit:
                end = start + params.limit
                lines = lines[start:end]
            else:
                lines = lines[start:]

            # Format output with line numbers
            result_lines = []
            for i, line in enumerate(lines, start=start + 1):
                result_lines.append(f"{i:4d}: {line}")

            output = "\n".join(result_lines)
            total_lines = len(content.splitlines())

            metadata = {
                "path": str(file_path),
                "total_lines": total_lines,
                "displayed_lines": len(lines),
                "start_line": start + 1,
            }

            return ToolResult(output=output, metadata=metadata)

        except UnicodeDecodeError:
            return ToolResult(
                output=f"Error: File '{params.path}' is not a text file",
                success=False,
            )
        except Exception as e:
            return ToolResult(
                output=f"Error reading file: {e}",
                success=False,
            )
