"""Git utilities for FmusCoder."""

from __future__ import annotations

import subprocess
from pathlib import Path


def get_diff(path: str, compare_with: str | None = None, cwd: str | None = None) -> str:
    """Get git diff for a file.

    Args:
        path: Path to the file
        compare_with: Optional path to compare against
        cwd: Working directory

    Returns:
        Diff output as string
    """
    try:
        cmd = ["git", "diff"]
        if compare_with:
            cmd.extend([compare_with, path])
        else:
            cmd.append(path)

        result = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
        )

        return result.stdout
    except Exception:
        return ""


def get_untracked_files(cwd: str | None = None) -> list[str]:
    """Get list of untracked files.

    Args:
        cwd: Working directory

    Returns:
        List of untracked file paths
    """
    try:
        result = subprocess.run(
            ["git", "ls-files", "--others", "--exclude-standard"],
            cwd=cwd,
            capture_output=True,
            text=True,
        )
        return [f for f in result.stdout.strip().split("\n") if f]
    except Exception:
        return []


def is_git_repo(cwd: str | None = None) -> bool:
    """Check if directory is a git repository.

    Args:
        cwd: Working directory

    Returns:
        True if git repo
    """
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--is-inside-work-tree"],
            cwd=cwd,
            capture_output=True,
            text=True,
        )
        return result.stdout.strip() == "true"
    except Exception:
        return False
