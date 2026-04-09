"""Todo tools - structured todo list management."""

import json
from datetime import datetime
from enum import Enum
from pathlib import Path

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult
from fmuscoder.session.store import SessionStore

logger = structlog.get_logger()


class TodoStatus(str, Enum):
    """Todo status values."""

    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class TodoPriority(str, Enum):
    """Todo priority values."""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class TodoItem(ToolParameters):
    """Single todo item."""

    id: str = Field(..., description="Unique identifier for the todo")
    content: str = Field(..., description="Todo content/description")
    status: TodoStatus = Field(default=TodoStatus.PENDING, description="Current status")
    priority: TodoPriority = Field(default=TodoPriority.MEDIUM, description="Priority level")


class TodoReadParameters(ToolParameters):
    """Parameters for the todo read tool."""

    pass  # No parameters needed


class TodoWriteParameters(ToolParameters):
    """Parameters for the todo write tool."""

    todos: list[TodoItem] = Field(..., description="The updated todo list")


class TodoReadTool(Tool):
    """Tool for reading the current todo list.

    Use this to check the current state of todos, including:
    - Pending tasks
    - In-progress tasks
    - Completed tasks
    - Task priorities
    """

    tool_id = "todoread"
    description = """Read the current todo list for this session.

Use this tool to check the current state of todos, including pending tasks,
in-progress tasks, completed tasks, and their priorities.

Returns a JSON array of todo items with id, content, status, and priority.

Example output:
[
  {"id": "1", "content": "Fix bug in auth", "status": "in_progress", "priority": "high"},
  {"id": "2", "content": "Update docs", "status": "pending", "priority": "medium"}
]
"""
    parameters = TodoReadParameters

    def _get_todo_file(self, session_id: str) -> Path:
        """Get the path to the todo file for a session."""
        store = SessionStore()
        session_dir = Path(store.storage_path).parent / "todos"
        session_dir.mkdir(parents=True, exist_ok=True)
        return session_dir / f"{session_id}.json"

    async def execute(self, params: TodoReadParameters, ctx: ToolContext) -> ToolResult:
        """Read the todo list for the current session."""
        try:
            todo_file = self._get_todo_file(ctx.session_id)

            if not todo_file.exists():
                return ToolResult(
                    output="No todos yet. The list is empty.",
                    metadata={"todos": [], "count": 0},
                )

            todos = json.loads(todo_file.read_text())

            pending = sum(1 for t in todos if t.get("status") != "completed")
            completed = len(todos) - pending

            output_lines = [f"## Todos ({pending} pending, {completed} completed)\n"]

            # Group by status
            by_status = {
                "in_progress": [],
                "pending": [],
                "completed": [],
            }

            for todo in todos:
                status = todo.get("status", "pending")
                if status in by_status:
                    by_status[status].append(todo)

            # Output in-progress first
            if by_status["in_progress"]:
                output_lines.append("### In Progress")
                for todo in by_status["in_progress"]:
                    priority = todo.get("priority", "medium")
                    output_lines.append(f"  [{priority.upper()}] {todo['content']}")
                output_lines.append("")

            # Then pending
            if by_status["pending"]:
                output_lines.append("### Pending")
                for todo in by_status["pending"]:
                    priority = todo.get("priority", "medium")
                    output_lines.append(f"  [{priority.upper()}] {todo['content']}")
                output_lines.append("")

            # Then completed
            if by_status["completed"]:
                output_lines.append("### Completed")
                for todo in by_status["completed"]:
                    output_lines.append(f"  [✓] {todo['content']}")

            return ToolResult(
                output="\n".join(output_lines),
                metadata={
                    "todos": todos,
                    "count": len(todos),
                    "pending": pending,
                    "completed": completed,
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error reading todos: {e}",
                success=False,
            )


class TodoWriteTool(Tool):
    """Tool for writing/updating the todo list.

    Use this to create, update, or delete todos. The entire list is replaced
    with the provided todos array.
    """

    tool_id = "todowrite"
    description = """Update the todo list for this session.

Use this tool to create, update, or delete todos. Pass the complete updated
list - it will replace the existing todos.

Todo item structure:
- id: Unique identifier (string)
- content: Todo description (string)
- status: "pending" | "in_progress" | "completed"
- priority: "high" | "medium" | "low"

Examples:

Create new todos:
  {
    "todos": [
      {"id": "1", "content": "Fix bug", "status": "pending", "priority": "high"},
      {"id": "2", "content": "Write tests", "status": "pending", "priority": "medium"}
    ]
  }

Mark as complete:
  {
    "todos": [
      {"id": "1", "content": "Fix bug", "status": "completed", "priority": "high"}
    ]
  }

Clear all todos:
  {
    "todos": []
  }
"""
    parameters = TodoWriteParameters

    def _get_todo_file(self, session_id: str) -> Path:
        """Get the path to the todo file for a session."""
        store = SessionStore()
        session_dir = Path(store.storage_path).parent / "todos"
        session_dir.mkdir(parents=True, exist_ok=True)
        return session_dir / f"{session_id}.json"

    async def execute(self, params: TodoWriteParameters, ctx: ToolContext) -> ToolResult:
        """Write the todo list for the current session."""
        try:
            todo_file = self._get_todo_file(ctx.session_id)

            # Convert to dicts for JSON serialization
            todos_data = []
            for todo in params.todos:
                todos_data.append(
                    {
                        "id": todo.id,
                        "content": todo.content,
                        "status": todo.status,
                        "priority": todo.priority,
                    }
                )

            # Write to file
            todo_file.write_text(json.dumps(todos_data, indent=2))

            pending = sum(1 for t in todos_data if t["status"] != "completed")
            completed = len(todos_data) - pending

            return ToolResult(
                output=f"Updated todos: {len(todos_data)} total ({pending} pending, {completed} completed)",
                metadata={
                    "todos": todos_data,
                    "count": len(todos_data),
                    "pending": pending,
                    "completed": completed,
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error writing todos: {e}",
                success=False,
            )
