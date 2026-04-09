"""Ask user for input tool."""

from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


class AskParameters(ToolParameters):
    """Parameters for the ask tool."""

    question: str = Field(..., description="Question to ask the user")
    choices: list[str] | None = Field(None, description="Optional list of choices")


class AskTool(Tool):
    """Tool for asking the user for input.

    Note: This tool requires interactive mode.
    """

    tool_id = "ask"
    description = "Ask the user a question and wait for their response. Use this when you need clarification or more information."
    parameters = AskParameters

    async def execute(self, params: AskParameters, ctx: ToolContext) -> ToolResult:
        """Ask the user a question."""
        try:
            from rich.console import Console
            from rich.panel import Panel
            from rich.prompt import Confirm, Prompt

            console = Console()

            # Display the question
            console.print()
            console.print(
                Panel(
                    params.question,
                    title="[bold yellow]Question from Assistant[/bold yellow]",
                    border_style="yellow",
                )
            )

            # Get response
            if params.choices:
                response = Prompt.ask(
                    "Your answer",
                    choices=params.choices,
                    show_choices=True,
                )
            else:
                response = Prompt.ask("Your answer")

            console.print()

            return ToolResult(
                output=f"User answered: {response}",
                metadata={"question": params.question, "response": response},
            )

        except Exception as e:
            return ToolResult(
                output=f"Error asking question: {e}",
                success=False,
            )
