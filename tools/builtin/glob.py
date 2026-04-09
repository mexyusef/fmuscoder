"""Glob file pattern matching tool."""

import asyncio
import fnmatch
from pathlib import Path

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult

logger = structlog.get_logger()


class GlobParameters(ToolParameters):
    """Parameters for the glob tool."""

    pattern: str = Field(..., description="Glob pattern to match (e.g., '*.py', 'src/**/*.ts')")
    path: str = Field(".", description="Base directory to search from")


class GlobTool(Tool):
    """Tool for finding files matching a glob pattern."""

    tool_id = "glob"
    description = "Find files matching a glob pattern. Supports ** for recursive matching."
    parameters = GlobParameters

    async def execute(self, params: GlobParameters, ctx: ToolContext) -> ToolResult:
        """Find files matching the glob pattern."""
        try:
            base_path = Path(params.path)
            if not base_path.is_absolute():
                base_path = Path(ctx.working_dir) / base_path

            base_path = base_path.resolve()

            # Security check
            try:
                base_path.relative_to(Path(ctx.working_dir).resolve())
            except ValueError:
                return ToolResult(
                    output=f"Error: Path '{params.path}' is outside the working directory",
                    success=False,
                )

            if not base_path.exists():
                return ToolResult(
                    output=f"Error: Directory not found: {params.path}",
                    success=False,
                )

            # Handle recursive patterns
            if "**" in params.pattern:
                matches = await self._glob_recursive(base_path, params.pattern)
            else:
                matches = await self._glob_simple(base_path, params.pattern)

            if not matches:
                return ToolResult(output=f"No files matching '{params.pattern}' found")

            # Format output
            lines = [f"Found {len(matches)} file(s) matching '{params.pattern}':"]
            for match in sorted(matches):
                rel_path = match.relative_to(base_path)
                lines.append(f"  {rel_path}")

            return ToolResult(
                output="\n".join(lines),
                metadata={
                    "pattern": params.pattern,
                    "count": len(matches),
                    "files": [str(m) for m in matches],
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error searching files: {e}",
                success=False,
            )

    async def _glob_simple(self, base_path: Path, pattern: str) -> list[Path]:
        """Simple glob without recursion."""
        matches = []

        def scan():
            for file_path in base_path.rglob(pattern):
                if file_path.is_file():
                    matches.append(file_path)

        await asyncio.to_thread(scan)
        return matches

    async def _glob_recursive(self, base_path: Path, pattern: str) -> list[Path]:
        """Recursive glob with ** support."""
        # Convert ** pattern to a more manageable form
        parts = pattern.split("**")

        if len(parts) == 1:
            return await self._glob_simple(base_path, pattern)

        matches = []

        def scan():
            prefix = parts[0].rstrip("/")
            suffix = parts[1].lstrip("/") if len(parts) > 1 else ""

            start_path = base_path / prefix if prefix else base_path

            if not start_path.exists():
                return

            for root, dirs, files in start_path.walk():
                for file in files:
                    if suffix:
                        if fnmatch.fnmatch(file, suffix):
                            matches.append(Path(root) / file)
                    else:
                        matches.append(Path(root) / file)

        await asyncio.to_thread(scan)
        return matches
