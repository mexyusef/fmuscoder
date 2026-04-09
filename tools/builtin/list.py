"""List directory contents tool."""

import asyncio
from pathlib import Path

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult

logger = structlog.get_logger()


class ListParameters(ToolParameters):
    """Parameters for the list tool."""

    path: str = Field(".", description="Path to the directory to list")
    recursive: bool = Field(False, description="List recursively")
    show_hidden: bool = Field(False, description="Show hidden files")


class ListTool(Tool):
    """Tool for listing directory contents."""

    tool_id = "list"
    description = "List the contents of a directory. Shows files and subdirectories."
    parameters = ListParameters

    async def execute(self, params: ListParameters, ctx: ToolContext) -> ToolResult:
        """List directory contents."""
        try:
            dir_path = Path(params.path)
            if not dir_path.is_absolute():
                dir_path = Path(ctx.working_dir) / dir_path

            dir_path = dir_path.resolve()

            # Security check - allow working_dir and extra_allowed_dirs
            from fmuscoder.config.loader import get_config

            config = get_config()
            allowed_dirs = [Path(ctx.working_dir).resolve()]

            # Add extra allowed dirs from config
            if hasattr(config.tools, "extra_allowed_dirs"):
                for extra_dir in config.tools.extra_allowed_dirs:
                    allowed_dirs.append(Path(extra_dir).expanduser().resolve())

            # Check if path is within any allowed directory
            is_allowed = False
            for allowed_dir in allowed_dirs:
                try:
                    dir_path.relative_to(allowed_dir)
                    is_allowed = True
                    break
                except ValueError:
                    continue

            if not is_allowed:
                return ToolResult(
                    output=f"Error: Path '{params.path}' is outside the working directory. Add it to [tools.extra_allowed_dirs] in config to allow access.",
                    success=False,
                )

            if not dir_path.exists():
                return ToolResult(
                    output=f"Error: Directory not found: {params.path}",
                    success=False,
                )

            if not dir_path.is_dir():
                return ToolResult(
                    output=f"Error: Path is not a directory: {params.path}",
                    success=False,
                )

            # List contents
            if params.recursive:
                lines = await self._list_recursive(dir_path, params.show_hidden)
            else:
                lines = await self._list_dir(dir_path, params.show_hidden)

            output = "\n".join(lines)

            return ToolResult(
                output=output,
                metadata={
                    "path": str(dir_path),
                    "recursive": params.recursive,
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error listing directory: {e}",
                success=False,
            )

    async def _list_dir(self, path: Path, show_hidden: bool) -> list[str]:
        """List a single directory."""
        entries = await asyncio.to_thread(list, path.iterdir())

        # Sort: directories first, then files
        dirs = []
        files = []

        for entry in sorted(entries, key=lambda e: e.name.lower()):
            if entry.name.startswith(".") and not show_hidden:
                continue

            if entry.is_dir():
                dirs.append(f"📁 {entry.name}/")
            else:
                size = await asyncio.to_thread(lambda: entry.stat().st_size)
                size_str = self._format_size(size)
                files.append(f"📄 {entry.name} ({size_str})")

        return dirs + files

    async def _list_recursive(self, path: Path, show_hidden: bool, prefix: str = "") -> list[str]:
        """List directory recursively."""
        lines = [f"{prefix}📂 {path.name or '.'}/"]

        entries = await asyncio.to_thread(list, path.iterdir())
        entries = sorted(entries, key=lambda e: (not e.is_dir(), e.name.lower()))

        for i, entry in enumerate(entries):
            if entry.name.startswith(".") and not show_hidden:
                continue

            is_last = i == len(entries) - 1
            branch = "└── " if is_last else "├── "

            if entry.is_dir():
                sub_lines = await self._list_recursive(
                    entry, show_hidden, prefix + ("    " if is_last else "│   ")
                )
                lines.append(f"{prefix}{branch}📁 {entry.name}/")
            else:
                size = await asyncio.to_thread(lambda: entry.stat().st_size)
                size_str = self._format_size(size)
                lines.append(f"{prefix}{branch}📄 {entry.name} ({size_str})")

        return lines

    def _format_size(self, size: int) -> str:
        """Format file size for display."""
        for unit in ["B", "KB", "MB", "GB"]:
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"
