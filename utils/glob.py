"""Glob utility for file pattern matching."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Generator


def glob_scan(
    pattern: str,
    cwd: str | None = None,
    include: str = "all",
) -> Generator[str, None, None]:
    """Scan for files matching a glob pattern.

    Args:
        pattern: Glob pattern (e.g., "**/*.py", "src/**/*.ts")
        cwd: Working directory to search in
        include: What to include ("all", "file", "dir")

    Yields:
        Matching file paths
    """
    import fnmatch

    base_dir = Path(cwd) if cwd else Path.cwd()

    # Handle brace expansion
    if "{" in pattern:
        # Simple brace expansion
        import re

        matches = re.findall(r"\{([^}]+)\}", pattern)
        for alternatives in matches:
            for alt in alternatives.split(","):
                new_pattern = pattern.replace("{" + alternatives + "}", alt)
                yield from glob_scan(new_pattern, cwd, include)
        return

    # Convert glob to regex
    # Handle **
    regex_pattern = pattern.replace("**/", "**")
    if "**" in regex_pattern:
        regex_pattern = regex_pattern.replace("**", "**")
    else:
        # Add base directory
        pass

    # Simple recursive walk for **
    if "**" in pattern:
        # Get the directory part and file pattern
        parts = pattern.split("/**", 1)
        if len(parts) == 2:
            search_dir = parts[0] if parts[0] else "."
            file_pattern = parts[1].lstrip("/")
        else:
            search_dir = "."
            file_pattern = "**"

        for root, dirs, files in os.walk(base_dir / search_dir):
            root_path = Path(root)

            if file_pattern == "*" or file_pattern == "**":
                for f in files:
                    yield str((root_path / f).relative_to(base_dir))
            elif file_pattern:
                for f in files:
                    if fnmatch.fnmatch(f, file_pattern):
                        yield str((root_path / f).relative_to(base_dir))
    else:
        # Simple glob
        from pathlib import Path

        # Get directory and pattern
        if "/" in pattern:
            dir_part, file_pattern = pattern.rsplit("/", 1)
            search_dir = base_dir / dir_part
        else:
            file_pattern = pattern
            search_dir = base_dir

        if not search_dir.exists():
            return

        for item in search_dir.iterdir():
            if fnmatch.fnmatch(item.name, file_pattern):
                if include == "file" and item.is_file():
                    yield str(item.relative_to(base_dir))
                elif include == "dir" and item.is_dir():
                    yield str(item.relative_to(base_dir))
                elif include == "all":
                    yield str(item.relative_to(base_dir))


def glob_scan_sync(pattern: str, cwd: str | None = None) -> list[str]:
    """Synchronous version of glob_scan.

    Args:
        pattern: Glob pattern
        cwd: Working directory

    Returns:
        List of matching paths
    """
    return list(glob_scan(pattern, cwd))
