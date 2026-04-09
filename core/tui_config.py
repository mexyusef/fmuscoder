"""TUI configuration loader for themes and keybinds."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

try:
    import tomllib  # type: ignore
except Exception:  # pragma: no cover
    import tomli as tomllib  # type: ignore


DEFAULT_TUI_CONFIG: dict[str, Any] = {
    "theme": {
        "prompt": "ansicyan bold",
        "rprompt": "ansigray",
    },
    "keybinds": {
        "cancel": "c-c",
        "exit": "c-d",
        "clear": "c-l",
        "paste_image": "f5",
        "remove_image": "f6",
        "copy_response": "f7",
    },
}


def _load_toml(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return tomllib.loads(path.read_text())
    except Exception:
        return None


def _merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            base[key] = _merge(base.get(key, {}), value)
        else:
            base[key] = value
    return base


def load_tui_config() -> dict[str, Any]:
    """Load TUI config from ~/.fmuscoder/tui.toml and ./.fmuscoder/tui.toml."""
    config = dict(DEFAULT_TUI_CONFIG)
    config["theme"] = dict(DEFAULT_TUI_CONFIG["theme"])
    config["keybinds"] = dict(DEFAULT_TUI_CONFIG["keybinds"])

    paths = [
        Path.home() / ".fmuscoder" / "tui.toml",
        Path.cwd() / ".fmuscoder" / "tui.toml",
    ]

    env_path = os.getenv("FMUSCODER_TUI_CONFIG")
    if env_path:
        paths.append(Path(env_path).expanduser())

    for path in paths:
        data = _load_toml(path)
        if data:
            config = _merge(config, data)

    return config
