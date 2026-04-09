"""GSD (Get Shit Done) Workflow System for FmusCoder

Phase-based workflow: discuss -> plan -> execute -> verify
Quick mode for ad-hoc tasks
State management with PROJECT.md, ROADMAP.md, STATE.md
"""

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import uuid


@dataclass
class GSDConfig:
    """GSD configuration."""

    mode: str = "interactive"  # yolo, interactive
    depth: str = "standard"  # quick, standard, comprehensive
    workflow_research: bool = True
    workflow_plan_check: bool = True
    workflow_verifier: bool = True
    workflow_auto_advance: bool = False
    parallelization_enabled: bool = True
    planning_commit_docs: bool = True
    git_branching_strategy: str = "none"


@dataclass
class Phase:
    """Phase in a milestone."""

    number: int
    name: str
    description: str
    status: str = "pending"  # pending, discussing, planning, executing, verifying, completed
    context: str = ""
    plans: list = field(default_factory=list)


@dataclass
class Plan:
    """Plan for a phase."""

    id: str
    phase: int
    name: str
    files: list
    action: str
    verify: str
    done: str
    status: str = "pending"  # pending, executing, completed, failed
    wave: int = 1
    summary: str = ""


@dataclass
class Milestone:
    """Milestone containing phases."""

    name: str
    version: str
    phases: list = field(default_factory=list)
    status: str = "active"  # active, completed, archived


@dataclass
class ProjectState:
    """Project state."""

    name: str = ""
    description: str = ""
    tech_stack: list = field(default_factory=list)
    milestones: list = field(default_factory=list)
    current_milestone: int = 0
    current_phase: int = 0
    decisions: list = field(default_factory=list)
    blockers: list = field(default_factory=list)
    todos: list = field(default_factory=list)


class GSDWorkflow:
    """GSD Workflow manager."""

    def __init__(self, workspace: str | None = None):
        self.workspace = workspace or os.getcwd()
        self.planning_dir = Path(self.workspace) / ".planning"
        self._ensure_planning_dir()

    def _ensure_planning_dir(self) -> None:
        """Ensure planning directory exists."""
        self.planning_dir.mkdir(parents=True, exist_ok=True)

    def _get_config(self) -> GSDConfig:
        """Load config."""
        config_path = self.planning_dir / "config.json"
        if config_path.exists():
            try:
                data = json.loads(config_path.read_text())
                return GSDConfig(
                    mode=data.get("mode", "interactive"),
                    depth=data.get("depth", "standard"),
                    workflow_research=data.get("workflow", {}).get("research", True),
                    workflow_plan_check=data.get("workflow", {}).get("plan_check", True),
                    workflow_verifier=data.get("workflow", {}).get("verifier", True),
                    workflow_auto_advance=data.get("workflow", {}).get("auto_advance", False),
                    parallelization_enabled=data.get("parallelization", {}).get("enabled", True),
                    planning_commit_docs=data.get("planning", {}).get("commit_docs", True),
                    git_branching_strategy=data.get("git", {}).get("branching_strategy", "none"),
                )
            except Exception:
                pass
        return GSDConfig()

    def _save_config(self, config: GSDConfig) -> None:
        """Save config."""
        self._ensure_planning_dir()
        data = {
            "mode": config.mode,
            "depth": config.depth,
            "workflow": {
                "research": config.workflow_research,
                "plan_check": config.workflow_plan_check,
                "verifier": config.workflow_verifier,
                "auto_advance": config.workflow_auto_advance,
            },
            "parallelization": {
                "enabled": config.parallelization_enabled,
            },
            "planning": {
                "commit_docs": config.planning_commit_docs,
            },
            "git": {
                "branching_strategy": config.git_branching_strategy,
            },
        }
        (self.planning_dir / "config.json").write_text(json.dumps(data, indent=2))

    def _get_state(self) -> ProjectState | None:
        """Load project state."""
        state_path = self.planning_dir / "STATE.md"
        if not state_path.exists():
            return None

        content = state_path.read_text()
        return self._parse_state_file(content)

    def _parse_state_file(self, content: str) -> ProjectState:
        """Parse STATE.md file."""
        state = ProjectState()
        lines = content.split("\n")
        current_section = ""

        for line in lines:
            if line.startswith("# "):
                current_section = line[2:].lower()
            elif line.startswith("- "):
                item = line[2:]
                if current_section == "decisions":
                    state.decisions.append(item)
                elif current_section == "blockers":
                    state.blockers.append(item)
                elif current_section == "todos":
                    state.todos.append(item)

        return state

    def _save_state(self, state: ProjectState) -> None:
        """Save project state."""
        self._ensure_planning_dir()

        lines = ["# Project State", ""]
        lines.append(f"## {state.name}")
        lines.append("")
        lines.append(state.description)
        lines.append("")

        if state.tech_stack:
            lines.append("## Tech Stack")
            lines.append("")
            for t in state.tech_stack:
                lines.append(f"- {t}")
            lines.append("")

        if state.decisions:
            lines.append("## Decisions")
            lines.append("")
            for d in state.decisions:
                lines.append(f"- {d}")
            lines.append("")

        if state.blockers:
            lines.append("## Blockers")
            lines.append("")
            for b in state.blockers:
                lines.append(f"- {b}")
            lines.append("")

        if state.todos:
            lines.append("## Todos")
            lines.append("")
            for t in state.todos:
                lines.append(f"- {t}")
            lines.append("")

        (self.planning_dir / "STATE.md").write_text("\n".join(lines))

    def new_project(self, name: str, description: str, tech_stack: list[str]) -> str:
        """Initialize a new project."""
        self._ensure_planning_dir()

        state = ProjectState(
            name=name,
            description=description,
            tech_stack=tech_stack,
            milestones=[Milestone(name="v1", version="1.0.0", phases=[], status="active")],
            current_milestone=0,
            current_phase=0,
            decisions=[],
            blockers=[],
            todos=[],
        )

        self._save_state(state)

        # Create REQUIREMENTS.md
        requirements = """# Requirements

## v1

- 

## v2

- 

## Out of Scope

- 
"""
        (self.planning_dir / "REQUIREMENTS.md").write_text(requirements)

        # Create ROADMAP.md
        roadmap = """# Roadmap

## Milestone: v1

### Phase 1

- 
"""
        (self.planning_dir / "ROADMAP.md").write_text(roadmap)

        # Create PROJECT.md
        project = f"""# {name}

{description}

## Tech Stack
"""
        project += "\n".join(f"- {t}" for t in tech_stack)
        (self.planning_dir / "PROJECT.md").write_text(project)

        return f"""✅ Project "{name}" initialized!

Created:
- .planning/STATE.md
- .planning/PROJECT.md
- .planning/REQUIREMENTS.md
- .planning/ROADMAP.md

Next: Use /gsd:discuss-phase 1 to capture implementation decisions"""

    def discuss_phase(self, phase_num: int, decisions: list[str]) -> str:
        """Capture implementation decisions for a phase."""
        state = self._get_state()
        if not state:
            return "❌ No project found. Run /gsd:new-project first."

        context_path = self.planning_dir / f"{phase_num}-CONTEXT.md"
        content = f"""# Phase {phase_num} Context

## Implementation Decisions

"""
        for d in decisions:
            content += f"- {d}\n"

        context_path.write_text(content)

        state.decisions.extend(decisions)
        self._save_state(state)

        return f"""✅ Phase {phase_num} context saved!

Created: {phase_num}-CONTEXT.md

Decisions captured:
{chr(10).join(f"- {d}" for d in decisions)}

Next: Use /gsd:plan-phase {phase_num} to create plans"""

    def plan_phase(self, phase_num: int, plans: list[dict]) -> str:
        """Create plans for a phase."""
        state = self._get_state()
        if not state:
            return "❌ No project found. Run /gsd:new-project first."

        phase_dir = self.planning_dir / f"phase-{phase_num}"
        phase_dir.mkdir(parents=True, exist_ok=True)

        created = []
        for i, plan in enumerate(plans):
            plan_id = uuid.uuid4().hex[:8]
            plan_path = phase_dir / f"{phase_num}-{i + 1}-PLAN.md"

            content = f"""<task type="auto">
  <name>{plan['name']}</name>
  <files>{chr(10).join(plan['files'])}</files>
  <action>
{plan['action']}
  </action>
  <verify>{plan['verify']}</verify>
  <done>{plan['done']}</done>
</task>"""

            plan_path.write_text(content)
            created.append(plan_path.name)

        return f"""✅ Phase {phase_num} plans created!

Created {len(plans)} plan(s):
{chr(10).join(f"- {p}" for p in created)}

Next: Use /gsd:execute-phase {phase_num} to execute plans"""

    def execute_phase(self, phase_num: int) -> str:
        """Execute phase plans."""
        phase_dir = self.planning_dir / f"phase-{phase_num}"
        if not phase_dir.exists():
            return f"❌ Phase {phase_num} not found. Run /gsd:plan-phase {phase_num} first."

        files = [f for f in os.listdir(phase_dir) if f.endswith("-PLAN.md")]
        if not files:
            return f"❌ No plans found for phase {phase_num}."

        waves = self._group_into_waves(files)

        result = f"🚀 Executing Phase {phase_num}\n\n"
        result += f"Found {len(files)} plan(s) in {len(waves)} wave(s)\n\n"

        for w, wave in enumerate(waves):
            result += f"### Wave {w + 1} (parallel)\n"
            for plan_file in wave:
                result += f"- {plan_file}\n"
            result += "\n"

        result += """📝 Execution would run plans in parallel within each wave.
Each plan gets its own commit after completion.

To execute, the agent would:
1. Load each plan's XML task
2. Execute in parallel within waves
3. Verify each task's <verify> condition
4. Create atomic commit per task
5. Generate SUMMARY.md after completion"""

        return result

    def _group_into_waves(self, plans: list[str]) -> list[list[str]]:
        """Group plans into waves based on dependencies."""
        return [plans]  # Simple: all in wave 1

    def verify_phase(self, phase_num: int) -> str:
        """Verify phase completion."""
        phase_dir = self.planning_dir / f"phase-{phase_num}"
        if not phase_dir.exists():
            return f"❌ Phase {phase_num} not found."

        summary_files = [f for f in os.listdir(phase_dir) if "SUMMARY.md" in f]

        if not summary_files:
            return f"""⚠️ No execution summaries found for phase {phase_num}.

Run /gsd:execute-phase {phase_num} first."""

        result = f"🔍 Verification for Phase {phase_num}\n\n"
        result += f"Found {len(summary_files)} completed task(s):\n\n"

        for f in summary_files:
            content = (phase_dir / f).read_text()
            lines = [l for l in content.split("\n") if l.startswith("- ")]
            result += f"### {f}\n"
            result += "\n".join(lines[:5]) + "\n\n"

        result += """## Manual Verification

Please verify each deliverable manually:
1. Can you log in with email?
2. Does the UI match expectations?
3. Are there any bugs?

If something is broken, describe what's wrong and I'll create fix plans."""

        return result

    def quick_task(self, description: str) -> str:
        """Create a quick task."""
        self._ensure_planning_dir()

        quick_dir = self.planning_dir / "quick"
        quick_dir.mkdir(parents=True, exist_ok=True)

        task_id = uuid.uuid4().hex[:8]
        safe_desc = "".join(c if c.isalnum() or c in "- " else "-" for c in description)[:30]
        task_dir = quick_dir / f"{task_id}-{safe_desc}"
        task_dir.mkdir(parents=True, exist_ok=True)

        plan_path = task_dir / "PLAN.md"
        plan_path.write_text(f"""# Quick Task

## Description
{description}

## Plan
- [ ] 

## Verify

## Done
""")

        return f"""✅ Quick task created!

Directory: quick/{task_dir.name}/

This task will be executed with:
- Atomic commit after completion
- Summary saved to quick/{task_dir.name}/SUMMARY.md

Next: The agent will execute this task"""

    def add_todo(self, todo: str) -> str:
        """Add a todo."""
        state = self._get_state()
        if not state:
            return "❌ No project found."

        state.todos.append(todo)
        self._save_state(state)

        return f"✅ Todo added: {todo}"

    def check_todos(self) -> str:
        """List todos."""
        state = self._get_state()
        if not state or not state.todos:
            return "No todos found."

        result = "## Todos\n\n"
        for i, t in enumerate(state.todos, 1):
            result += f"{i}. {t}\n"

        return result

    def progress(self) -> str:
        """Show project progress."""
        state = self._get_state()
        if not state:
            return "❌ No project found. Run /gsd:new-project first."

        result = f"## {state.name}\n\n"
        result += f"{state.description}\n\n"

        result += f"### Milestone: {state.milestones[state.current_milestone].name if state.milestones else 'N/A'}\n\n"

        if state.milestones:
            for phase in state.milestones[state.current_milestone].phases:
                icon = {
                    "completed": "✅",
                    "executing": "🔄",
                    "pending": "⏳",
                }.get(phase.status, "📋")
                result += f"{icon} Phase {phase.number}: {phase.name} ({phase.status})\n"

        if state.blockers:
            result += "\n### Blockers\n\n"
            for b in state.blockers:
                result += f"- {b}\n"

        return result

    def health(self) -> str:
        """Check planning directory health."""
        required = ["STATE.md", "PROJECT.md", "REQUIREMENTS.md", "ROADMAP.md", "config.json"]

        result = "## GSD Health Check\n\n"
        result += "### Required Files\n\n"

        all_good = True
        for f in required:
            exists = (self.planning_dir / f).exists()
            icon = "✅" if exists else "❌"
            result += f"{icon} {f}\n"
            if not exists:
                all_good = False

        result += "\n### Optional Directories\n\n"
        for d in [".research"]:
            exists = (self.planning_dir / d).exists()
            result += f"{'📁' if exists else '📭'} {d}\n"

        if all_good:
            result += "\n✅ All checks passed!"
        else:
            result += "\n❌ Some required files are missing.\nRun /gsd:new-project to initialize or repair manually."

        return result

    def pause_work(self) -> str:
        """Pause work."""
        state = self._get_state()
        if not state:
            return "❌ No project found."

        pause_data = {
            "saved_at": str(Path(__file__).stat().st_mtime),
            "current_milestone": state.current_milestone,
            "current_phase": state.current_phase,
            "blockers": state.blockers,
        }

        (self.planning_dir / ".pause.json").write_text(json.dumps(pause_data, indent=2))

        return """✅ Work paused!

Session saved to .planning/.pause.json

Use /gsd:resume-work to continue"""

    def resume_work(self) -> str:
        """Resume work."""
        pause_path = self.planning_dir / ".pause.json"
        if not pause_path.exists():
            return "❌ No paused work found."

        try:
            pause_data = json.loads(pause_path.read_text())

            state = self._get_state()
            if state:
                state.current_milestone = pause_data["current_milestone"]
                state.current_phase = pause_data["current_phase"]
                state.blockers = pause_data["blockers"]
                self._save_state(state)

            pause_path.unlink()

            return f"""✅ Work resumed!

Resumed from: {pause_data['saved_at']}
"""
        except Exception as e:
            return f"❌ Failed to resume. Pause file may be corrupted: {e}"


def get_gsd_workflow(workspace: str | None = None) -> GSDWorkflow:
    """Get GSD workflow instance."""
    return GSDWorkflow(workspace)
