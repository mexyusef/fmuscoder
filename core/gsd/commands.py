"""GSD Commands for FmusCoder slash commands."""

from fmuscoder.core.gsd.workflow import GSDWorkflow, get_gsd_workflow

GSD_COMMANDS = [
    "gsd:new-project",
    "gsd:discuss-phase",
    "gsd:plan-phase",
    "gsd:execute-phase",
    "gsd:verify-work",
    "gsd:quick",
    "gsd:progress",
    "gsd:health",
    "gsd:pause-work",
    "gsd:resume-work",
    "gsd:add-todo",
    "gsd:check-todos",
    "gsd:help",
]


def is_gsd_command(cmd: str) -> bool:
    """Check if command is a GSD command."""
    return any(cmd.startswith(f"/{c}") for c in GSD_COMMANDS)


def handle_gsd_command(input_str: str, workspace: str | None = None) -> str:
    """Handle GSD command."""
    gsd = get_gsd_workflow(workspace)
    trimmed = input_str.strip()

    # Parse command and arguments
    parts = trimmed.split(" ", 1)
    cmd = parts[0]
    args = parts[1] if len(parts) > 1 else ""

    # Remove leading slash
    cmd = cmd.lstrip("/")

    if cmd == "gsd:new-project":
        # Usage: /gsd:new-project "Project Name" "Description" "tech1,tech2,tech3"
        import re

        match = re.match(r'^gsd:new-project\s+"([^"]+)"\s+"([^"]+)"\s+"([^"]+)"$', trimmed)
        if match:
            name, description, tech_stack = match.groups()
            return gsd.new_project(name, description, tech_stack.split(","))
        return 'Usage: /gsd:new-project "Project Name" "Description" "tech1,tech2"'

    elif cmd == "gsd:discuss-phase":
        phase_num = int(args) if args.isdigit() else 1
        return gsd.discuss_phase(phase_num, ["TBD: Implementation decisions"])

    elif cmd == "gsd:plan-phase":
        phase_num = int(args) if args.isdigit() else 1
        return gsd.plan_phase(
            phase_num,
            [
                {
                    "name": "Task 1",
                    "files": ["file1.ts"],
                    "action": "Implement feature",
                    "verify": "Test passes",
                    "done": "Feature works",
                }
            ],
        )

    elif cmd == "gsd:execute-phase":
        phase_num = int(args) if args.isdigit() else 1
        return gsd.execute_phase(phase_num)

    elif cmd == "gsd:verify-work":
        phase_num = int(args) if args.isdigit() else 1
        return gsd.verify_phase(phase_num)

    elif cmd == "gsd:quick":
        description = args or "Quick task"
        return gsd.quick_task(description)

    elif cmd == "gsd:progress":
        return gsd.progress()

    elif cmd == "gsd:health":
        return gsd.health()

    elif cmd == "gsd:pause-work":
        return gsd.pause_work()

    elif cmd == "gsd:resume-work":
        return gsd.resume_work()

    elif cmd == "gsd:add-todo":
        if not args:
            return 'Usage: /gsd:add-todo "Todo description"'
        return gsd.add_todo(args)

    elif cmd == "gsd:check-todos":
        return gsd.check_todos()

    elif cmd == "gsd:help":
        return """
## GSD Commands

### Core Workflow
- /gsd:new-project "Name" "Desc" "tech1,tech2" - Initialize project
- /gsd:discuss-phase [N] - Capture implementation decisions
- /gsd:plan-phase [N] - Research and create plans
- /gsd:execute-phase [N] - Execute plans in waves
- /gsd:verify-work [N] - Manual verification

### Quick Mode
- /gsd:quick "task description" - Fast ad-hoc task

### Navigation
- /gsd:progress - Show current progress
- /gsd:health - Check planning directory

### Session
- /gsd:pause-work - Save session
- /gsd:resume-work - Restore session

### Todos
- /gsd:add-todo "desc" - Add todo
- /gsd:check-todos - List todos
"""

    return f"Unknown GSD command: {cmd}"
