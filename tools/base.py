"""Tool system base classes and registry.

Tools are the primary way agents interact with the system.
Each tool has:
- A unique ID
- A description for the LLM
- JSON Schema parameters
- An execute method
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any, ClassVar

from pydantic import BaseModel


@dataclass
class ToolContext:
    """Context passed to tools during execution."""

    session_id: str
    working_dir: str
    agent_name: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class ToolResult:
    """Result of a tool execution."""

    output: str
    success: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return self.output


class ToolParameters(BaseModel):
    """Base class for tool parameters.

    All tool parameter classes should inherit from this.
    """

    pass


class Tool(abc.ABC):
    """Base class for all tools.

    To create a new tool:
    1. Subclass Tool
    2. Define tool_id, description, and parameters class
    3. Implement execute method

    Example:
        class ReadTool(Tool):
            tool_id = "read"
            description = "Read the contents of a file"
            parameters = ReadParameters

            async def execute(self, params: ReadParameters, ctx: ToolContext) -> ToolResult:
                content = await self._read_file(params.path)
                return ToolResult(output=content)
    """

    # Tool metadata (set by subclasses)
    tool_id: ClassVar[str]
    description: ClassVar[str]
    parameters: ClassVar[type[ToolParameters]]

    def __init__(self) -> None:
        """Initialize the tool."""
        self._validate()

    def _validate(self) -> None:
        """Validate that required class attributes are set."""
        if not hasattr(self, "tool_id") or not self.tool_id:
            raise ValueError(f"Tool {self.__class__.__name__} must define tool_id")
        if not hasattr(self, "description") or not self.description:
            raise ValueError(f"Tool {self.__class__.__name__} must define description")
        if not hasattr(self, "parameters") or self.parameters is None:
            raise ValueError(f"Tool {self.__class__.__name__} must define parameters")

    @abc.abstractmethod
    async def execute(self, params: ToolParameters, ctx: ToolContext) -> ToolResult:
        """Execute the tool with the given parameters.

        Args:
            params: Validated parameters for the tool
            ctx: Execution context

        Returns:
            ToolResult containing the output and metadata
        """
        raise NotImplementedError

    def get_schema(self) -> dict[str, Any]:
        """Get the JSON Schema for this tool's parameters.

        Returns:
            JSON Schema object for LLM function calling
        """
        schema = self.parameters.model_json_schema()
        return {
            "type": "function",
            "function": {
                "name": self.tool_id,
                "description": self.description,
                "parameters": schema,
            },
        }

    async def run(self, params_dict: dict[str, Any], ctx: ToolContext) -> ToolResult:
        """Run the tool with raw parameter dict.

        This validates parameters and calls execute.

        Args:
            params_dict: Raw parameters from LLM
            ctx: Execution context

        Returns:
            ToolResult
        """
        try:
            params = self.parameters.model_validate(params_dict)
            return await self.execute(params, ctx)
        except Exception as e:
            return ToolResult(
                output=f"Error: {type(e).__name__}: {e}",
                success=False,
            )
