"""Tool registry for managing available tools."""

from __future__ import annotations

import importlib
import pkgutil
from typing import Any

import structlog

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult

logger = structlog.get_logger()


class ToolRegistry:
    """Registry for managing and executing tools.

    The registry is a singleton that holds all available tools.
    Tools can be registered manually or auto-discovered.

    Example:
        registry = ToolRegistry()
        registry.register(ReadTool())

        # Execute a tool
        result = await registry.execute("read", {"path": "file.txt"}, ctx)
    """

    _instance: ToolRegistry | None = None

    def __new__(cls) -> ToolRegistry:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._tools: dict[str, Tool] = {}
            cls._instance._aliases: dict[str, str] = {
                "codesearch": "code_search",
                "web_search": "websearch",
                "web_fetch": "webfetch",
                "ls": "list",
            }
        return cls._instance

    def register(self, tool: Tool) -> None:
        """Register a tool.

        Args:
            tool: Tool instance to register

        Raises:
            ValueError: If a tool with the same ID is already registered
        """
        if tool.tool_id in self._tools:
            raise ValueError(f"Tool '{tool.tool_id}' is already registered")

        self._tools[tool.tool_id] = tool
        logger.debug(f"Registered tool: {tool.tool_id}")

    def unregister(self, tool_id: str) -> None:
        """Unregister a tool.

        Args:
            tool_id: ID of the tool to unregister
        """
        if tool_id in self._tools:
            del self._tools[tool_id]
            logger.debug(f"Unregistered tool: {tool_id}")

    def get(self, tool_id: str) -> Tool | None:
        """Get a tool by ID.

        Args:
            tool_id: Tool ID

        Returns:
            Tool instance or None if not found
        """
        return self._tools.get(tool_id)

    def list_tools(self) -> list[str]:
        """List all registered tool IDs.

        Returns:
            List of tool IDs
        """
        return list(self._tools.keys()) + list(self._aliases.keys())

    def get_all_schemas(self) -> list[dict[str, Any]]:
        """Get JSON schemas for all registered tools.

        Returns:
            List of JSON schema objects for LLM function calling
        """
        schemas = [tool.get_schema() for tool in self._tools.values()]
        for alias, target in self._aliases.items():
            tool = self._tools.get(target)
            if not tool:
                continue
            schema = tool.get_schema()
            schema = {
                **schema,
                "function": {
                    **schema.get("function", {}),
                    "name": alias,
                },
            }
            schemas.append(schema)
        return schemas

    async def execute(
        self,
        tool_id: str,
        params: dict[str, Any],
        ctx: ToolContext,
    ) -> ToolResult:
        """Execute a tool by ID.

        Args:
            tool_id: ID of the tool to execute
            params: Tool parameters
            ctx: Execution context

        Returns:
            ToolResult

        Raises:
            ValueError: If tool is not found
        """
        tool = self.get(tool_id)
        if tool is None and tool_id in self._aliases:
            tool = self.get(self._aliases[tool_id])
        if tool is None:
            return ToolResult(
                output=f"Error: Tool '{tool_id}' not found",
                success=False,
            )

        logger.debug(f"Executing tool: {tool_id}", params=params)
        result = await tool.run(params, ctx)
        logger.debug(f"Tool {tool_id} completed", success=result.success)
        return result

    def auto_discover(self, package_name: str = "fmuscoder.tools.builtin") -> None:
        """Auto-discover and register tools from a package.

        This imports all modules in the package and registers
        any Tool subclasses found.

        Args:
            package_name: Package to search for tools
        """
        try:
            package = importlib.import_module(package_name)
        except ImportError:
            logger.warning(f"Could not import package: {package_name}")
            return

        for _, module_name, _ in pkgutil.iter_modules(package.__path__, package.__name__ + "."):
            try:
                module = importlib.import_module(module_name)

                # Find Tool subclasses in the module
                for attr_name in dir(module):
                    attr = getattr(module, attr_name)
                    if (
                        isinstance(attr, type)
                        and issubclass(attr, Tool)
                        and attr is not Tool
                        and hasattr(attr, "tool_id")
                    ):
                        try:
                            tool = attr()
                            self.register(tool)
                        except ValueError:
                            # Already registered, skip
                            pass
                        except Exception as e:
                            logger.warning(f"Failed to register tool {attr_name}: {e}")

            except Exception as e:
                logger.warning(f"Failed to import module {module_name}: {e}")


def get_registry() -> ToolRegistry:
    """Get the global tool registry instance."""
    return ToolRegistry()
