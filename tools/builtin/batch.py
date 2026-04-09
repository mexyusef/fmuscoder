"""Batch execution tool for FmusCoder.

Allows running multiple tools in parallel.
"""

from __future__ import annotations

import asyncio
from typing import Any

from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


class BatchParameters(ToolParameters):
    """Parameters for batch execution."""

    tasks: list[dict[str, Any]] = Field(
        ...,
        description="List of tasks to execute. Each task should have 'tool' and 'params'.",
    )
    parallel: bool = Field(True, description="Execute tasks in parallel (default: true)")


class BatchTool(Tool):
    """Tool for executing multiple tools in parallel or sequence."""

    tool_id = "batch"
    description = "Execute multiple tool calls in parallel or sequence. Each task should specify the tool name and parameters."
    parameters = BatchParameters

    async def execute(self, params: BatchParameters, ctx: ToolContext) -> ToolResult:
        """Execute multiple tasks."""
        from fmuscoder.tools.registry import get_registry

        registry = get_registry()
        results: list[dict[str, Any]] = []

        if params.parallel:
            # Execute in parallel
            tasks = []
            for task in params.tasks:
                tool_name = task.get("tool")
                tool_params = task.get("params", {})
                if tool_name:
                    tasks.append(self._execute_single(tool_name, tool_params, ctx, registry))

            task_results = await asyncio.gather(*tasks, return_exceptions=True)

            for i, result in enumerate(task_results):
                task = params.tasks[i]
                if isinstance(result, Exception):
                    results.append(
                        {
                            "tool": task.get("tool"),
                            "success": False,
                            "error": str(result),
                        }
                    )
                else:
                    results.append(
                        {
                            "tool": task.get("tool"),
                            "success": result.success,
                            "output": result.output[:500]
                            if len(result.output) > 500
                            else result.output,
                        }
                    )
        else:
            # Execute sequentially
            for task in params.tasks:
                tool_name = task.get("tool")
                tool_params = task.get("params", {})
                if tool_name:
                    result = await self._execute_single(tool_name, tool_params, ctx, registry)
                    results.append(
                        {
                            "tool": tool.get("tool"),
                            "success": result.success,
                            "output": result.output[:500]
                            if len(result.output) > 500
                            else result.output,
                        }
                    )

        # Format output
        success_count = sum(1 for r in results if r.get("success"))
        output = f"Batch complete: {success_count}/{len(results)} tasks succeeded\n\n"

        for r in results:
            status = "✓" if r.get("success") else "✗"
            output += f"{status} {r.get('tool')}: {r.get('output', r.get('error', ''))[:100]}\n"

        return ToolResult(
            output=output,
            metadata={"results": results, "total": len(results), "success": success_count},
        )

    async def _execute_single(
        self,
        tool_name: str,
        tool_params: dict,
        ctx: ToolContext,
        registry: Any,
    ) -> ToolResult:
        """Execute a single tool."""
        return await registry.execute(tool_name, tool_params, ctx)
