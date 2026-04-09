"""Invalid tool - allow agent to signal invalid tool calls."""

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


class InvalidParameters(ToolParameters):
    """Parameters for the invalid tool."""

    reason: str


class InvalidTool(Tool):
    """Tool that allows the agent to signal it made an invalid tool call.

    When the agent realizes it has made an invalid tool call (wrong parameters,
    wrong tool choice, etc.), it can call this tool to signal the error clearly
    rather than trying to recover or making another incorrect call.

    This provides better error messages and helps with debugging agent behavior.
    """

    tool_id = "invalid"
    description = """Call this tool when you realize you made an invalid tool call.

This allows you to signal that you've recognized an error in your previous
action, providing a clear explanation of what went wrong.

Use cases:
- Wrong tool selected for the task
- Invalid parameters provided
- Tool call that doesn't make sense in context
- Recognition of a mistake before execution

Example:
  {
    "reason": "I should have used the edit tool instead of write to preserve existing content"
  }
"""
    parameters = InvalidParameters

    async def execute(self, params: InvalidParameters, ctx: ToolContext) -> ToolResult:
        """Signal an invalid tool call."""
        # This tool always "fails" by design - it's meant to signal errors
        return ToolResult(
            output=f"Invalid tool call recognized: {params.reason}",
            success=False,
            metadata={
                "reason": params.reason,
                "type": "invalid_tool_call",
            },
        )
