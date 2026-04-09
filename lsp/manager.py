"""LSP manager with auto-download and diagnostics helpers."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

from fmuscoder.lsp.client import LSPClient, LSPDiagnostic, get_lsp_client, register_lsp_client

DISABLE_AUTO = os.getenv("FMUSCODER_DISABLE_LSP_DOWNLOAD") == "1"


def _command_exists(cmd: str) -> bool:
    return shutil.which(cmd) is not None


def _resolve_server(language: str) -> tuple[str, list[str], str] | None:
    """Return (command, args, language_id) or None if unsupported."""
    if language == "python":
        if _command_exists("pylsp"):
            return ("pylsp", [], "python")
        if not DISABLE_AUTO:
            try:
                subprocess.run(
                    [sys.executable, "-m", "pip", "install", "--user", "python-lsp-server"],
                    check=False,
                    capture_output=True,
                    text=True,
                )
            except Exception:
                return None
            if _command_exists("pylsp"):
                return ("pylsp", [], "python")
    return None


def _language_from_path(path: str) -> str:
    ext = Path(path).suffix.lower()
    mapping = {
        ".py": "python",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".js": "javascript",
        ".jsx": "javascript",
    }
    return mapping.get(ext, "unknown")


async def _ensure_client(file_path: str) -> tuple[LSPClient, str] | None:
    language = _language_from_path(file_path)
    server = _resolve_server(language)
    if not server:
        return None

    client = get_lsp_client(language)
    if not client:
        cmd, args, _lang_id = server
        client = LSPClient(cmd, args)
        register_lsp_client(language, client)
        await client.start()
        await client.initialize(str(Path(file_path).parent))
    return client, server[2]


def _format_diagnostics(diags: list[LSPDiagnostic]) -> str:
    if not diags:
        return ""
    lines = []
    for item in diags[:20]:
        level = "error" if item.severity == 1 else "warn" if item.severity == 2 else "info"
        lines.append(f"{level} @ {item.line + 1}:{item.column + 1} {item.message}")
    suffix = f"\n... and {len(diags) - 20} more" if len(diags) > 20 else ""
    return "LSP diagnostics:\n" + "\n".join(lines) + suffix


async def diagnostics_for_file(file_path: str) -> str | None:
    info = await _ensure_client(file_path)
    if not info:
        return None
    client, language_id = info
    try:
        content = Path(file_path).read_text(encoding="utf-8")
    except Exception:
        return None
    await client.open_or_change(file_path, language_id, content)
    diags = await client.diagnostics(file_path)
    if not diags:
        return None
    return _format_diagnostics(diags)
