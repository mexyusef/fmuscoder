"""Grep text search tool."""

import asyncio
import re
from pathlib import Path

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult

logger = structlog.get_logger()


class GrepParameters(ToolParameters):
    """Parameters for the grep tool."""

    pattern: str = Field(..., description="Pattern to search for (regex supported)")
    path: str = Field(".", description="File or directory to search in")
    recursive: bool = Field(True, description="Search recursively in directories")
    case_sensitive: bool = Field(False, description="Case-sensitive search")
    file_pattern: str | None = Field(
        None, description="Only search files matching this glob pattern"
    )
    max_results: int = Field(50, description="Maximum number of results to return")


class GrepTool(Tool):
    """Tool for searching text in files."""

    tool_id = "grep"
    description = "Search for text patterns in files using regex."
    parameters = GrepParameters

    async def execute(self, params: GrepParameters, ctx: ToolContext) -> ToolResult:
        """Search for pattern in files."""
        try:
            search_path = Path(params.path)
            if not search_path.is_absolute():
                search_path = Path(ctx.working_dir) / search_path

            search_path = search_path.resolve()

            # Security check
            try:
                search_path.relative_to(Path(ctx.working_dir).resolve())
            except ValueError:
                return ToolResult(
                    output=f"Error: Path '{params.path}' is outside the working directory",
                    success=False,
                )

            # Compile regex
            flags = 0 if params.case_sensitive else re.IGNORECASE
            try:
                regex = re.compile(params.pattern, flags)
            except re.error as e:
                return ToolResult(
                    output=f"Error: Invalid regex pattern: {e}",
                    success=False,
                )

            # Search
            if search_path.is_file():
                matches = await self._search_file(search_path, regex, params.max_results)
            elif search_path.is_dir():
                matches = await self._search_directory(
                    search_path, regex, params.recursive, params.file_pattern, params.max_results
                )
            else:
                return ToolResult(
                    output=f"Error: Path not found: {params.path}",
                    success=False,
                )

            if not matches:
                return ToolResult(output=f"No matches found for '{params.pattern}'")

            # Format output
            lines = [f"Found {len(matches)} match(es) for '{params.pattern}':"]
            lines.append("")

            for match in matches[: params.max_results]:
                lines.append(f"{match['path']}:{match['line']}:")
                lines.append(f"  {match['content']}")
                lines.append("")

            if len(matches) > params.max_results:
                lines.append(f"... and {len(matches) - params.max_results} more matches")

            return ToolResult(
                output="\n".join(lines),
                metadata={
                    "pattern": params.pattern,
                    "total_matches": len(matches),
                    "shown_matches": min(len(matches), params.max_results),
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error searching files: {e}",
                success=False,
            )

    async def _search_file(
        self, file_path: Path, regex: re.Pattern, max_results: int
    ) -> list[dict]:
        """Search a single file."""
        matches = []

        try:
            content = await asyncio.to_thread(
                file_path.read_text, encoding="utf-8", errors="ignore"
            )
            lines = content.splitlines()

            for i, line in enumerate(lines, 1):
                if regex.search(line):
                    matches.append(
                        {
                            "path": str(file_path),
                            "line": i,
                            "content": line.strip(),
                        }
                    )
                    if len(matches) >= max_results:
                        break
        except Exception:
            pass

        return matches

    async def _search_directory(
        self,
        dir_path: Path,
        regex: re.Pattern,
        recursive: bool,
        file_pattern: str | None,
        max_results: int,
    ) -> list[dict]:
        """Search all files in a directory."""
        matches = []

        def should_search(file_path: Path) -> bool:
            if file_pattern and not file_path.match(file_pattern):
                return False
            # Skip binary files
            if file_path.suffix in {".exe", ".dll", ".so", ".dylib", ".bin"}:
                return False
            return True

        def scan():
            nonlocal matches
            if recursive:
                files = list(dir_path.rglob("*"))
            else:
                files = list(dir_path.iterdir())

            for file_path in files:
                if file_path.is_file() and should_search(file_path):
                    try:
                        content = file_path.read_text(encoding="utf-8", errors="ignore")
                        lines = content.splitlines()

                        for i, line in enumerate(lines, 1):
                            if regex.search(line):
                                matches.append(
                                    {
                                        "path": str(file_path.relative_to(dir_path)),
                                        "line": i,
                                        "content": line.strip(),
                                    }
                                )
                                if len(matches) >= max_results:
                                    return
                    except Exception:
                        pass

        await asyncio.to_thread(scan)
        return matches
