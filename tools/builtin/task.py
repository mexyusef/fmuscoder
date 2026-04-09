"""Task tool for invoking sub-agents."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass

from pydantic import Field

from fmuscoder.agents.base import Agent, AgentConfig, get_agent, list_subagents
from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


def _current_subagents(working_dir: str | None = None) -> list[AgentConfig]:
    return list_subagents(working_dir=working_dir)


class TaskParameters(ToolParameters):
    """Parameters for the task tool."""

    description: str = Field(description="A short (3-5 words) description of the task")
    prompt: str = Field(description="The task for the sub-agent to perform")
    subagent_type: str = Field(
        description="The sub-agent to use"
    )
    task_id: str | None = Field(
        default=None, description="Task ID to resume a previous task (optional)"
    )


class TaskTool(Tool):
    """Tool for delegating tasks to specialized sub-agents.

    Use this tool when:
    - User wants fast codebase exploration -> use explore agent
    - User wants multi-step research -> use general agent
    - Task matches a sub-agent's specialization

    Available sub-agents:
    """

    tool_id = "task"
    description = """Delegate tasks to specialized sub-agents.

Use this when:
- User wants fast codebase exploration -> use explore agent
- User wants multi-step research -> use general agent
- Task matches a sub-agent's specialization"""

    parameters = TaskParameters

    async def execute(self, params: TaskParameters, ctx: ToolContext) -> ToolResult:
        description = params.description
        prompt = params.prompt
        subagent_type = params.subagent_type
        task_id = params.task_id

        # Validate subagent
        agent_config = get_agent(subagent_type, working_dir=ctx.working_dir)
        if not agent_config:
            available = ", ".join(a.name for a in _current_subagents(ctx.working_dir))
            return ToolResult(
                output=json.dumps(
                    {
                        "error": f"Unknown subagent: {subagent_type}. Available: {available}"
                    }
                ),
                success=False,
            )

        if agent_config.mode not in {"subagent", "all"}:
            return ToolResult(
                output=json.dumps(
                    {
                        "error": f"Agent '{subagent_type}' is not a subagent. Use primary agents differently."
                    }
                ),
                success=False,
            )

        # Generate task ID
        new_task_id = task_id or f"task-{asyncio.get_event_loop().time()}"

        try:
            # Create subagent instance
            agent = Agent(agent_config)

            # Create agent loop
            loop = agent.create_loop(
                session_id=new_task_id,
                working_dir=ctx.working_dir,
            )

            # Run the subagent with the prompt
            result_content = ""

            async for chunk in loop.stream(prompt):
                result_content += chunk

            # Return the result
            output = "\n".join(
                [
                    f"task_id: {new_task_id}",
                    "",
                    "<task_result>",
                    result_content.strip() or "(no output)",
                    "</task_result>",
                ]
            )

            return ToolResult(output=output)
        except Exception as e:
            return ToolResult(
                output=json.dumps(
                    {
                        "error": f"Subagent failed: {str(e)}",
                        "task_id": new_task_id,
                    }
                ),
                success=False,
            )
