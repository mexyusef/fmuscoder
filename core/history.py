"""Prompt history management for FmusCoder.

Saves prompt history per working directory.
"""

from __future__ import annotations

import json
from pathlib import Path

from fmuscoder.config.loader import get_config


HISTORY_DIR = Path.home() / ".fmuscoder" / "history"


def _get_history_file(cwd: str) -> Path:
    """Get history file path for a directory."""
    HISTORY_DIR.mkdir(parents=True, exist_ok=True)

    # Create safe filename from directory
    safe_name = "".join(c if c.isalnum() else "_" for c in cwd)[-50:]
    return HISTORY_DIR / f"{safe_name}.json"


def load_history(cwd: str) -> list[str]:
    """Load prompt history for a directory."""
    history_file = _get_history_file(cwd)

    if not history_file.exists():
        return []

    try:
        data = json.loads(history_file.read_text())
        return [entry["command"] for entry in data]
    except Exception:
        return []


def save_history(cwd: str, command: str) -> None:
    """Save a command to history."""
    if not command.strip():
        return

    history_file = _get_history_file(cwd)

    # Load existing history
    history = []
    if history_file.exists():
        try:
            data = json.loads(history_file.read_text())
            history = data
        except Exception:
            history = []

    # Remove duplicate if exists
    history = [h for h in history if h.get("command") != command]

    # Add new command at the beginning
    history.insert(
        0,
        {
            "command": command,
            "timestamp": int(Path().stat().st_mtime) if Path().exists() else 0,
        },
    )

    # Keep only last 1000 entries
    history = history[:1000]

    history_file.write_text(json.dumps(history, indent=2))


def clear_history(cwd: str) -> None:
    """Clear history for a directory."""
    history_file = _get_history_file(cwd)
    if history_file.exists():
        history_file.unlink()
