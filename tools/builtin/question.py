"""Question tool - interactive multi-choice questions for agents."""

from typing import Literal

from pydantic import Field
from rich.console import Console
from rich.panel import Panel
from rich.prompt import Prompt, Confirm
from rich.text import Text

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult


class QuestionOption(ToolParameters):
    """Single option for a question."""

    label: str = Field(..., description="Display text (1-5 words, concise)")
    description: str = Field(..., description="Explanation of choice")


class Question(ToolParameters):
    """Single question to ask."""

    question: str = Field(..., description="Complete question text")
    header: str = Field(..., description="Very short label (max 30 chars)")
    options: list[QuestionOption] = Field(..., description="Available choices")
    multiple: bool = Field(default=False, description="Allow selecting multiple choices")
    allow_custom: bool = Field(default=True, description="Allow typing a custom answer")


class QuestionParameters(ToolParameters):
    """Parameters for the question tool."""

    questions: list[Question] = Field(..., description="Questions to ask")


class QuestionTool(Tool):
    """Tool for asking interactive questions with multiple choice answers.

    This is more sophisticated than the basic 'ask' tool. It supports:
    - Multiple questions in one call
    - Multiple choice options with descriptions
    - Multi-select (checkbox style)
    - Custom answers (optional)
    - Formatted output for agent consumption

    Use this when you need structured user input during complex workflows.

    Example:
      {
        "questions": [
          {
            "question": "Would you like to switch to build agent?",
            "header": "Build Agent",
            "options": [
              {"label": "Yes", "description": "Switch to build agent"},
              {"label": "No", "description": "Stay with plan agent"}
            ]
          }
        ]
      }
    """

    tool_id = "question"
    description = """Ask interactive questions with multiple choice answers.

This tool is for structured user input during complex workflows.

Features:
- Multiple questions in one call
- Multiple choice options with descriptions
- Multi-select support (set multiple: true)
- Custom answers (set allow_custom: true)

Use this instead of 'ask' when you need:
- Guided decision points
- Multiple options with explanations
- Multi-select capability

Example:
  {
    "questions": [
      {
        "question": "What would you like to do?",
        "header": "Next Action",
        "options": [
          {"label": "Fix", "description": "Fix the bug automatically"},
          {"label": "Skip", "description": "Skip this issue"},
          {"label": "Explain", "description": "Explain the issue in detail"}
        ]
      }
    ]
  }
"""
    parameters = QuestionParameters

    async def execute(self, params: QuestionParameters, ctx: ToolContext) -> ToolResult:
        """Ask interactive questions and collect answers."""
        try:
            console = Console()
            answers = []

            console.print()
            console.print(
                Panel("[bold blue]The agent has questions for you[/bold blue]", border_style="blue")
            )
            console.print()

            for i, q in enumerate(params.questions, 1):
                # Display question header and text
                console.print(f"[bold cyan]{i}. {q.header}[/bold cyan]")
                console.print(q.question)
                console.print()

                # Build option display
                option_labels = [opt.label for opt in q.options]

                for idx, opt in enumerate(q.options, 1):
                    console.print(f"  [{idx}] [bold]{opt.label}[/bold] - {opt.description}")

                if q.allow_custom:
                    console.print(f"  [0] [italic]Type your own answer...[/italic]")

                console.print()

                # Get answer
                if q.multiple:
                    # Multi-select mode
                    console.print(
                        "[dim]Enter numbers separated by commas (e.g., '1,3') or '0' for custom[/dim]"
                    )
                    response = Prompt.ask("Your selection(s)")

                    selected = []
                    if response.strip() == "0" and q.allow_custom:
                        custom = Prompt.ask("Your custom answer")
                        selected.append(custom)
                    else:
                        try:
                            indices = [int(x.strip()) - 1 for x in response.split(",")]
                            for idx in indices:
                                if 0 <= idx < len(q.options):
                                    selected.append(q.options[idx].label)
                        except ValueError:
                            # Treat as custom input
                            if q.allow_custom:
                                selected.append(response.strip())

                    answers.append(selected)
                    console.print(f"[dim]Selected: {', '.join(selected)}[/dim]")
                else:
                    # Single select mode
                    if q.allow_custom:
                        response = Prompt.ask("Your selection (number or type custom)")
                    else:
                        valid_choices = [str(i) for i in range(1, len(q.options) + 1)]
                        response = Prompt.ask(
                            "Your selection", choices=valid_choices, show_choices=False
                        )

                    selected = None
                    if response.strip() == "0" and q.allow_custom:
                        selected = Prompt.ask("Your custom answer")
                    else:
                        try:
                            idx = int(response.strip()) - 1
                            if 0 <= idx < len(q.options):
                                selected = q.options[idx].label
                            elif q.allow_custom:
                                selected = response.strip()
                        except ValueError:
                            if q.allow_custom:
                                selected = response.strip()

                    answers.append([selected] if selected else [])
                    console.print(f"[dim]Selected: {selected}[/dim]")

                console.print()

            # Format output
            output_lines = ["## User Answers\n"]
            for i, (q, ans) in enumerate(zip(params.questions, answers)):
                output_lines.append(f"**{q.header}**: {', '.join(ans) if ans else 'No answer'}")

            return ToolResult(
                output="\n".join(output_lines),
                metadata={
                    "answers": answers,
                    "questions": [q.question for q in params.questions],
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error asking questions: {e}",
                success=False,
            )
