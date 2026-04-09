"""LSP Client for FmusCoder.

Language Server Protocol client for code intelligence.
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, unquote

import structlog

logger = structlog.get_logger()


@dataclass
class LSPCompletion:
    """LSP completion item."""

    label: str
    kind: int | None = None
    detail: str | None = None
    documentation: str | None = None
    insert_text: str | None = None


@dataclass
class LSPDiagnostic:
    """LSP diagnostic (error, warning, etc.)."""

    message: str
    severity: int
    line: int
    column: int


class LSPClient:
    """Client for connecting to LSP servers."""

    def __init__(
        self, command: str, args: list[str] | None = None, env: dict[str, str] | None = None
    ) -> None:
        self.command = command
        self.args = args or []
        self.env = env or {}
        self.process: asyncio.subprocess.Process | None = None
        self._request_id = 0
        self._capabilities: dict[str, Any] = {}
        self._initialized = False
        self._pending: dict[int, asyncio.Future] = {}
        self._buffer = b""
        self._reader_task: asyncio.Task | None = None
        self._diagnostics: dict[str, list[LSPDiagnostic]] = {}
        self._open_versions: dict[str, int] = {}

    async def start(self) -> None:
        """Start the LSP server."""
        self.process = await asyncio.create_subprocess_exec(
            self.command,
            *self.args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=self.env,
        )
        if self.process.stdout:
            self._reader_task = asyncio.create_task(self._read_messages())
        logger.info(f"Started LSP server: {self.command}")

    async def stop(self) -> None:
        """Stop the LSP server."""
        if self.process:
            await self._send_request("shutdown")
            await self._send_notification("exit")
            self.process.terminate()
            await self.process.wait()
            self.process = None
        if self._reader_task:
            self._reader_task.cancel()
            self._reader_task = None
        self._initialized = False
        logger.info("Stopped LSP server")

    async def initialize(self, root_path: str) -> dict[str, Any]:
        """Initialize the LSP server."""
        self._request_id += 1

        params = {
            "processId": None,
            "rootUri": f"file://{root_path}",
            "capabilities": {},
        }

        response = await self._send_request("initialize", params)
        self._capabilities = response.get("capabilities", {})
        self._initialized = True

        await self._send_notification("initialized")

        return self._capabilities

    async def did_open(self, file_path: str, language_id: str, content: str) -> None:
        """Notify server that a file was opened."""
        params = {
            "textDocument": {
                "uri": f"file://{file_path}",
                "languageId": language_id,
                "version": 1,
                "text": content,
            }
        }
        await self._send_notification("textDocument/didOpen", params)
        self._open_versions[file_path] = 1

    async def did_change(self, file_path: str, content: str, version: int = 1) -> None:
        """Notify server that a file was changed."""
        params = {
            "textDocument": {
                "uri": f"file://{file_path}",
                "version": version,
            },
            "contentChanges": [{"text": content}],
        }
        await self._send_notification("textDocument/didChange", params)
        self._open_versions[file_path] = version

    async def open_or_change(self, file_path: str, language_id: str, content: str) -> None:
        """Open or change a document based on whether it's already open."""
        version = self._open_versions.get(file_path)
        if version is None:
            await self.did_open(file_path, language_id, content)
        else:
            await self.did_change(file_path, content, version + 1)

    async def did_close(self, file_path: str) -> None:
        """Notify server that a file was closed."""
        params = {"textDocument": {"uri": f"file://{file_path}"}}
        await self._send_notification("textDocument/didClose", params)

    async def completion(self, file_path: str, line: int, column: int) -> list[LSPCompletion]:
        """Get completions at a position."""
        params = {
            "textDocument": {"uri": f"file://{file_path}"},
            "position": {"line": line, "character": column},
        }

        response = await self._send_request("textDocument/completion", params)

        items = []
        if isinstance(response, dict) and "items" in response:
            items = response["items"]
        elif isinstance(response, list):
            items = response

        return [
            LSPCompletion(
                label=item.get("label", ""),
                kind=item.get("kind"),
                detail=item.get("detail"),
                documentation=item.get("documentation"),
                insert_text=item.get("insertText"),
            )
            for item in items
        ]

    async def definition(self, file_path: str, line: int, column: int) -> list[dict]:
        """Go to definition at a position."""
        params = {
            "textDocument": {"uri": f"file://{file_path}"},
            "position": {"line": line, "character": column},
        }

        response = await self._send_request("textDocument/definition", params)
        return response if isinstance(response, list) else [response]

    async def diagnostics(self, file_path: str) -> list[LSPDiagnostic]:
        """Get diagnostics for a file."""
        params = {
            "textDocument": {"uri": f"file://{file_path}"},
        }
        diagnostics: list[LSPDiagnostic] = []

        try:
            response = await self._send_request("textDocument/diagnostic", params)
            if isinstance(response, dict) and "items" in response:
                for item in response["items"]:
                    if "range" in item:
                        diagnostics.append(
                            LSPDiagnostic(
                                message=item.get("message", ""),
                                severity=item.get("severity", 1),
                                line=item["range"]["start"]["line"],
                                column=item["range"]["start"]["character"],
                            )
                        )
        except Exception:
            diagnostics = []

        if diagnostics:
            return diagnostics

        cached = self._diagnostics.get(file_path)
        return cached or []

    async def hover(self, file_path: str, line: int, column: int) -> str | None:
        """Get hover information at a position."""
        params = {
            "textDocument": {"uri": f"file://{file_path}"},
            "position": {"line": line, "character": column},
        }

        response = await self._send_request("textDocument/hover", params)

        if isinstance(response, dict) and "contents" in response:
            contents = response["contents"]
            if isinstance(contents, str):
                return contents
            elif isinstance(contents, dict) and "value" in contents:
                return contents["value"]

        return None

    async def workspace_symbol(self, query: str) -> list[dict]:
        """Search for symbols across the entire workspace.

        Args:
            query: Symbol name query (supports wildcards)

        Returns:
            List of symbol locations with kind and container info
        """
        params = {"query": query}
        response = await self._send_request("workspace/symbol", params)
        return response if isinstance(response, list) else []

    async def document_symbol(self, file_path: str) -> list[dict]:
        """Get all symbols in a document.

        Args:
            file_path: Path to the file

        Returns:
            Hierarchical list of symbols (functions, classes, variables)
        """
        params = {"textDocument": {"uri": f"file://{file_path}"}}
        response = await self._send_request("textDocument/documentSymbol", params)
        return response if isinstance(response, list) else []

    async def implementation(self, file_path: str, line: int, column: int) -> list[dict]:
        """Go to implementation of an interface or abstract method.

        Args:
            file_path: Path to the file
            line: Line number (0-based)
            column: Column number (0-based)

        Returns:
            List of implementation locations
        """
        params = {
            "textDocument": {"uri": f"file://{file_path}"},
            "position": {"line": line, "character": column},
        }
        response = await self._send_request("textDocument/implementation", params)
        return response if isinstance(response, list) else [response] if response else []

    async def prepare_call_hierarchy(self, file_path: str, line: int, column: int) -> list[dict]:
        """Prepare call hierarchy at a position.

        Args:
            file_path: Path to the file
            line: Line number (0-based)
            column: Column number (0-based)

        Returns:
            List of call hierarchy items
        """
        params = {
            "textDocument": {"uri": f"file://{file_path}"},
            "position": {"line": line, "character": column},
        }
        response = await self._send_request("textDocument/prepareCallHierarchy", params)
        return response if isinstance(response, list) else [response] if response else []

    async def incoming_calls(self, item: dict) -> list[dict]:
        """Get incoming calls for a call hierarchy item.

        Args:
            item: Call hierarchy item from prepare_call_hierarchy

        Returns:
            List of incoming call items (who calls this function)
        """
        params = {"item": item}
        response = await self._send_request("callHierarchy/incomingCalls", params)
        return response if isinstance(response, list) else []

    async def outgoing_calls(self, item: dict) -> list[dict]:
        """Get outgoing calls for a call hierarchy item.

        Args:
            item: Call hierarchy item from prepare_call_hierarchy

        Returns:
            List of outgoing call items (what this function calls)
        """
        params = {"item": item}
        response = await self._send_request("callHierarchy/outgoingCalls", params)
        return response if isinstance(response, list) else []

    async def _send_request(self, method: str, params: dict | None = None) -> dict:
        """Send a request to the LSP server."""
        if not self.process or not self.process.stdin or not self.process.stdout:
            raise RuntimeError("LSP server not running")

        self._request_id += 1
        request = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": method,
            "params": params or {},
        }
        loop = asyncio.get_running_loop()
        future: asyncio.Future = loop.create_future()
        self._pending[self._request_id] = future
        message = json.dumps(request)
        header = f"Content-Length: {len(message)}\r\n\r\n"
        self.process.stdin.write(header.encode() + message.encode())
        await self.process.stdin.drain()
        result = await future
        return result if isinstance(result, dict) else {}

    async def _send_notification(self, method: str, params: dict | None = None) -> None:
        """Send a notification to the LSP server."""
        if not self.process or not self.process.stdin:
            return

        notification = {
            "jsonrpc": "2.0",
            "method": method,
            "params": params or {},
        }
        message = json.dumps(notification)
        header = f"Content-Length: {len(message)}\r\n\r\n"
        self.process.stdin.write(header.encode() + message.encode())
        await self.process.stdin.drain()

    async def _read_messages(self) -> None:
        """Read and dispatch LSP messages from stdout."""
        assert self.process and self.process.stdout
        while True:
            chunk = await self.process.stdout.read(4096)
            if not chunk:
                await asyncio.sleep(0.01)
                continue
            self._buffer += chunk

            while True:
                header_end = self._buffer.find(b"\r\n\r\n")
                if header_end == -1:
                    break
                header_bytes = self._buffer[:header_end].decode(errors="ignore")
                match = re.search(r"Content-Length: (\d+)", header_bytes)
                if not match:
                    self._buffer = self._buffer[header_end + 4 :]
                    continue
                length = int(match.group(1))
                message_start = header_end + 4
                if len(self._buffer) < message_start + length:
                    break
                body = self._buffer[message_start : message_start + length]
                self._buffer = self._buffer[message_start + length :]
                try:
                    message = json.loads(body.decode())
                    self._handle_message(message)
                except Exception as e:
                    logger.error(f"Failed to parse LSP message: {e}")

    def _handle_message(self, message: dict) -> None:
        if "id" in message and isinstance(message["id"], int):
            future = self._pending.pop(message["id"], None)
            if future and not future.done():
                if "error" in message:
                    future.set_exception(Exception(f"LSP error: {message['error']}"))
                else:
                    future.set_result(message.get("result", {}))
            return

        if message.get("method") == "textDocument/publishDiagnostics":
            params = message.get("params", {})
            uri = params.get("uri")
            diagnostics = params.get("diagnostics", [])
            if uri:
                parsed = urlparse(uri)
                file_path = unquote(parsed.path or "")
                if file_path.startswith("/") and ":" in file_path:
                    file_path = file_path.lstrip("/")
                parsed_list: list[LSPDiagnostic] = []
                for item in diagnostics:
                    rng = item.get("range") or {}
                    start = rng.get("start") or {}
                    parsed_list.append(
                        LSPDiagnostic(
                            message=item.get("message", ""),
                            severity=item.get("severity", 1),
                            line=start.get("line", 0),
                            column=start.get("character", 0),
                        )
                    )
                self._diagnostics[file_path] = parsed_list


_lsp_clients: dict[str, LSPClient] = {}


def get_lsp_client(language: str) -> LSPClient | None:
    """Get an LSP client for a language."""
    return _lsp_clients.get(language)


def register_lsp_client(language: str, client: LSPClient) -> None:
    """Register an LSP client for a language."""
    _lsp_clients[language] = client
