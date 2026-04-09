"""MCP Client for FmusCoder.

Supports both stdio and HTTP/SSE transports.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import structlog

logger = structlog.get_logger()


@dataclass
class MCPTool:
    """Represents a tool from an MCP server."""

    name: str
    description: str
    input_schema: dict = field(default_factory=dict)


@dataclass
class MCPServer:
    """Represents an MCP server connection."""

    name: str
    command: str | None = None
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    url: str | None = None
    headers: dict[str, str] = field(default_factory=dict)
    process: asyncio.subprocess.Process | None = None


class MCPClient:
    """Client for connecting to MCP servers."""

    def __init__(self) -> None:
        self.servers: dict[str, MCPServer] = {}
        self.tools: dict[str, MCPTool] = {}
        self._request_id = 0

    async def connect(
        self,
        name: str,
        command: str | None = None,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        url: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        """Connect to an MCP server (stdio or HTTP)."""
        server = MCPServer(
            name=name,
            command=command,
            args=args or [],
            env=env or {},
            url=url,
            headers=headers or {},
        )

        if url:
            await self._connect_http(server)
        elif command:
            await self._connect_stdio(server)
        else:
            raise ValueError(f"MCP server {name} must have either 'command' or 'url'")

    async def _connect_stdio(self, server: MCPServer) -> None:
        """Connect via stdio."""
        if not server.command:
            raise ValueError(f"MCP server {server.name} requires a command for stdio transport")

        try:
            server.process = await asyncio.create_subprocess_exec(
                server.command,
                *server.args,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                env=server.env,
            )
            self.servers[server.name] = server
            logger.info(f"Connected to MCP server (stdio): {server.name}")
        except Exception as e:
            logger.error(f"Failed to connect to MCP server {server.name}: {e}")
            raise

    async def _connect_http(self, server: MCPServer) -> None:
        """Connect via HTTP/SSE."""
        self.servers[server.name] = server
        logger.info(f"Connected to MCP server (HTTP): {server.name}")

    async def disconnect(self, name: str) -> None:
        """Disconnect from an MCP server."""
        if name not in self.servers:
            return

        server = self.servers[name]
        if server.process:
            server.process.terminate()
            await server.process.wait()
        del self.servers[name]
        logger.info(f"Disconnected from MCP server: {name}")

    async def list_tools(self, server_name: str) -> list[MCPTool]:
        """List available tools from a server."""
        if server_name not in self.servers:
            raise ValueError(f"Server not connected: {server_name}")

        server = self.servers[server_name]

        if server.url:
            return await self._list_tools_http(server)
        else:
            return await self._list_tools_stdio(server)

    async def _list_tools_stdio(self, server: MCPServer) -> list[MCPTool]:
        """List tools via stdio."""
        self._request_id += 1

        request = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": "tools/list",
        }

        if server.process and server.process.stdin and server.process.stdout:
            server.process.stdin.write(json.dumps(request).encode() + b"\n")
            await server.process.stdin.drain()

            line = await server.process.stdout.readline()
            response = json.loads(line.decode())

            if "result" in response and "tools" in response["result"]:
                tools = []
                for t in response["result"]["tools"]:
                    tool = MCPTool(
                        name=t["name"],
                        description=t.get("description", ""),
                        input_schema=t.get("inputSchema", {}),
                    )
                    tools.append(tool)
                    self.tools[tool.name] = tool

                return tools

        return []

    async def _list_tools_http(self, server: MCPServer) -> list[MCPTool]:
        """List tools via HTTP."""
        import aiohttp

        self._request_id += 1

        request = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": "tools/list",
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{server.url}/jsonrpc",
                json=request,
                headers=server.headers,
            ) as resp:
                response = await resp.json()

                if "result" in response and "tools" in response["result"]:
                    tools = []
                    for t in response["result"]["tools"]:
                        tool = MCPTool(
                            name=t["name"],
                            description=t.get("description", ""),
                            input_schema=t.get("inputSchema", {}),
                        )
                        tools.append(tool)
                        self.tools[tool.name] = tool

                    return tools

        return []

    async def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> Any:
        """Call a tool on an MCP server."""
        if tool_name not in self.tools:
            raise ValueError(f"Tool not found: {tool_name}")

        # Find which server has this tool
        for server in self.servers.values():
            if server.url:
                return await self._call_tool_http(server, tool_name, arguments)
            else:
                return await self._call_tool_stdio(server, tool_name, arguments)

        return None

    async def _call_tool_stdio(
        self, server: MCPServer, tool_name: str, arguments: dict[str, Any]
    ) -> Any:
        """Call tool via stdio."""
        self._request_id += 1

        request = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments,
            },
        }

        if server.process and server.process.stdin and server.process.stdout:
            server.process.stdin.write(json.dumps(request).encode() + b"\n")
            await server.process.stdin.drain()

            line = await server.process.stdout.readline()
            response = json.loads(line.decode())

            if "result" in response:
                return response["result"].get("content", "")

        return None

    async def _call_tool_http(
        self, server: MCPServer, tool_name: str, arguments: dict[str, Any]
    ) -> Any:
        """Call tool via HTTP."""
        import aiohttp

        self._request_id += 1

        request = {
            "jsonrpc": "2.0",
            "id": self._request_id,
            "method": "tools/call",
            "params": {
                "name": tool_name,
                "arguments": arguments,
            },
        }

        async with aiohttp.ClientSession() as session:
            async with session.post(
                f"{server.url}/jsonrpc",
                json=request,
                headers=server.headers,
            ) as resp:
                response = await resp.json()

                if "result" in response:
                    return response["result"].get("content", "")

        return None

    async def disconnect_all(self) -> None:
        """Disconnect from all servers."""
        for name in list(self.servers.keys()):
            await self.disconnect(name)


_mcp_client: MCPClient | None = None


def get_mcp_client() -> MCPClient:
    """Get the global MCP client instance."""
    global _mcp_client
    if _mcp_client is None:
        _mcp_client = MCPClient()
    return _mcp_client
