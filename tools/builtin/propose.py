"""Propose-before-apply tools for FmusCoder.

These tools allow previewing changes before applying them, similar to Codebuff.
This provides safety and allows for review before committing changes.

Tools:
- propose_edit: Preview a string replacement as a diff
- propose_write: Preview a new file
- propose_multiedit: Preview multiple edits as a combined diff
- apply_changes: Apply a previously proposed change

Usage:
    # Step 1: Propose the change
    result = await propose_edit_tool.execute({
        "path": "src/main.py",
        "old_string": "def foo():",
        "new_string": "def foo() -> int:",
    })
    # Shows unified diff, returns a proposal_id

    # Step 2: Review the diff (user or agent reviews)

    # Step 3: Apply the change
    await apply_changes_tool.execute({
        "proposal_id": result.metadata["proposal_id"],
    })
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Literal

import structlog
from pydantic import Field

from fmuscoder.tools.base import Tool, ToolContext, ToolParameters, ToolResult

logger = structlog.get_logger()

# In-memory store for proposals (in production, use Redis or database)
_proposal_store: dict[str, "Proposal"] = {}


@dataclass
class Proposal:
    """A proposed change waiting to be applied or rejected."""

    id: str
    type: Literal["edit", "write", "multiedit"]
    path: str
    description: str
    diff: str
    old_content: str | None
    new_content: str
    created_at: str
    working_dir: str
    # For multiedit
    edits: list[dict] | None = None


def _generate_proposal_id(content: str) -> str:
    """Generate a unique proposal ID from content hash."""
    return hashlib.sha256(f"{content}{datetime.now().isoformat()}".encode()).hexdigest()[:16]


def _unified_diff(old_content: str, new_content: str, path: str, n: int = 3) -> str:
    """Generate unified diff between old and new content."""
    import difflib

    old_lines = old_content.splitlines(keepends=True)
    new_lines = new_content.splitlines(keepends=True)

    # Ensure lines end with newline for proper diff
    if old_lines and not old_lines[-1].endswith("\n"):
        old_lines[-1] += "\n"
    if new_lines and not new_lines[-1].endswith("\n"):
        new_lines[-1] += "\n"

    diff = difflib.unified_diff(
        old_lines,
        new_lines,
        fromfile=f"a/{path}",
        tofile=f"b/{path}",
        n=n,
    )

    return "".join(diff)


class ProposeEditParameters(ToolParameters):
    """Parameters for propose_edit tool."""

    path: str = Field(..., description="Path to the file to edit")
    old_string: str = Field(..., description="String to replace")
    new_string: str = Field(..., description="String to replace with")
    description: str | None = Field(None, description="Optional description of the change")


class ProposeEditTool(Tool):
    """Preview an edit as a diff without applying it.

    Use this tool to review changes before applying them.
    Returns a proposal_id that can be used with apply_changes.

    Example:
      {
        "path": "src/main.py",
        "old_string": "def foo():",
        "new_string": "def foo() -> int:",
        "description": "Add return type annotation"
      }

    Returns a unified diff showing the proposed change.
    """

    tool_id = "propose_edit"
    description = """Preview an edit as a diff without applying it.

Use this tool to review changes before committing them.
Returns a proposal_id that can be used with apply_changes to actually apply the edit.

Example:
  {
    "path": "src/main.py",
    "old_string": "def foo():",
    "new_string": "def foo() -> int:",
    "description": "Add return type annotation"
  }

Returns a unified diff showing the proposed change.
"""
    parameters = ProposeEditParameters

    async def execute(self, params: ProposeEditParameters, ctx: ToolContext) -> ToolResult:
        """Preview an edit without applying it."""
        try:
            file_path = Path(params.path)
            if not file_path.is_absolute():
                file_path = Path(ctx.working_dir) / file_path
            file_path = file_path.resolve()

            # Security check
            try:
                file_path.relative_to(Path(ctx.working_dir).resolve())
            except ValueError:
                return ToolResult(
                    output="Error: Path is outside working directory",
                    success=False,
                )

            if not file_path.exists():
                return ToolResult(
                    output=f"Error: File not found: {params.path}",
                    success=False,
                )

            # Read current content
            old_content = file_path.read_text(encoding="utf-8")

            # Validate old_string exists
            if params.old_string not in old_content:
                return ToolResult(
                    output=f"Error: Could not find the specified text in {params.path}",
                    success=False,
                )

            occurrences = old_content.count(params.old_string)
            if occurrences > 1:
                return ToolResult(
                    output=f"Error: Found {occurrences} occurrences - be more specific",
                    success=False,
                )

            # Generate new content
            new_content = old_content.replace(params.old_string, params.new_string, 1)

            # Generate diff
            diff = _unified_diff(old_content, new_content, params.path)

            # Create proposal
            proposal = Proposal(
                id=_generate_proposal_id(diff),
                type="edit",
                path=str(file_path),
                description=params.description or f"Edit {params.path}",
                diff=diff,
                old_content=old_content,
                new_content=new_content,
                created_at=datetime.now().isoformat(),
                working_dir=ctx.working_dir,
            )

            # Store proposal
            _proposal_store[proposal.id] = proposal

            # Format output
            output_lines = [
                f"## Proposed Edit: {params.path}",
                f"Description: {proposal.description}",
                f"Proposal ID: {proposal.id}",
                "",
                "---",
                "",
                diff if diff else "(no changes)",
                "",
                "---",
                "",
                "To apply this change, use the apply_changes tool with:",
                f'  {{"proposal_id": "{proposal.id}"}}',
            ]

            return ToolResult(
                output="\n".join(output_lines),
                metadata={
                    "proposal_id": proposal.id,
                    "path": str(file_path),
                    "type": "edit",
                    "diff": diff,
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error proposing edit: {e}",
                success=False,
            )


class ProposeWriteParameters(ToolParameters):
    """Parameters for propose_write tool."""

    path: str = Field(..., description="Path for the new file")
    content: str = Field(..., description="Content to write")
    description: str | None = Field(None, description="Optional description")


class ProposeWriteTool(Tool):
    """Preview writing a new file without actually creating it.

    Shows what would be written and returns a proposal_id.

    Example:
      {
        "path": "src/utils.py",
        "content": "def helper(): pass",
        "description": "Create utility module"
      }
    """

    tool_id = "propose_write"
    description = """Preview writing a new file without actually creating it.

Shows what would be written and returns a proposal_id for apply_changes.

Example:
  {
    "path": "src/utils.py",
    "content": "def helper(): pass",
    "description": "Create utility module"
  }
"""
    parameters = ProposeWriteParameters

    async def execute(self, params: ProposeWriteParameters, ctx: ToolContext) -> ToolResult:
        """Preview writing a file without actually writing it."""
        try:
            file_path = Path(params.path)
            if not file_path.is_absolute():
                file_path = Path(ctx.working_dir) / file_path
            file_path = file_path.resolve()

            # Check if file already exists
            existing_content = None
            if file_path.exists():
                existing_content = file_path.read_text(encoding="utf-8")
                diff = _unified_diff(existing_content, params.content, params.path)
                change_type = "overwrite"
            else:
                # Simulate empty file
                diff = _unified_diff("", params.content, params.path)
                change_type = "create"

            # Create proposal
            proposal = Proposal(
                id=_generate_proposal_id(params.content),
                type="write",
                path=str(file_path),
                description=params.description or f"{change_type.capitalize()} {params.path}",
                diff=diff,
                old_content=existing_content,
                new_content=params.content,
                created_at=datetime.now().isoformat(),
                working_dir=ctx.working_dir,
            )

            _proposal_store[proposal.id] = proposal

            output_lines = [
                f"## Proposed Write: {params.path}",
                f"Description: {proposal.description}",
                f"Type: {change_type}",
                f"Proposal ID: {proposal.id}",
                "",
                "---",
                "",
                diff if diff else "(empty file)",
                "",
                "---",
                "",
                "To apply this change, use the apply_changes tool with:",
                f'  {{"proposal_id": "{proposal.id}"}}',
            ]

            return ToolResult(
                output="\n".join(output_lines),
                metadata={
                    "proposal_id": proposal.id,
                    "path": str(file_path),
                    "type": change_type,
                    "diff": diff,
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error proposing write: {e}",
                success=False,
            )


class ApplyChangesParameters(ToolParameters):
    """Parameters for apply_changes tool."""

    proposal_id: str = Field(..., description="ID of the proposal to apply")
    confirm: bool = Field(
        default=True,
        description="Must be true to confirm application",
    )


class ApplyChangesTool(Tool):
    """Apply a previously proposed change.

    Takes a proposal_id from propose_edit or propose_write and actually
    applies the change to the filesystem.

    Example:
      {
        "proposal_id": "abc123...",
        "confirm": true
      }
    """

    tool_id = "apply_changes"
    description = """Apply a previously proposed change.

Takes a proposal_id from propose_edit or propose_write and actually
applies the change to the filesystem.

Example:
  {
    "proposal_id": "abc123...",
    "confirm": true
  }
"""
    parameters = ApplyChangesParameters

    async def execute(self, params: ApplyChangesParameters, ctx: ToolContext) -> ToolResult:
        """Apply a previously proposed change."""
        try:
            if not params.confirm:
                return ToolResult(
                    output="Error: Must set confirm=true to apply changes",
                    success=False,
                )

            # Look up proposal
            proposal = _proposal_store.get(params.proposal_id)
            if not proposal:
                return ToolResult(
                    output=f"Error: Proposal not found: {params.proposal_id}",
                    success=False,
                )

            # Apply the change
            file_path = Path(proposal.path)

            # Ensure directory exists
            file_path.parent.mkdir(parents=True, exist_ok=True)

            # Write the new content
            file_path.write_text(proposal.new_content, encoding="utf-8")

            # Remove from store after applying
            del _proposal_store[params.proposal_id]

            action = "Created" if proposal.old_content is None else "Modified"

            return ToolResult(
                output=f"{action} {proposal.path}\nApplied proposal {params.proposal_id}",
                metadata={
                    "path": proposal.path,
                    "action": action.lower(),
                    "proposal_id": params.proposal_id,
                },
            )

        except Exception as e:
            return ToolResult(
                output=f"Error applying changes: {e}",
                success=False,
            )


class ListProposalsParameters(ToolParameters):
    """Parameters for list_proposals tool."""

    pass


class ListProposalsTool(Tool):
    """List all pending proposals."""

    tool_id = "list_proposals"
    description = "List all pending proposals waiting to be applied."
    parameters = ListProposalsParameters

    async def execute(self, params: ListProposalsParameters, ctx: ToolContext) -> ToolResult:
        """List all pending proposals."""
        if not _proposal_store:
            return ToolResult(output="No pending proposals.")

        lines = ["## Pending Proposals", ""]

        for proposal in _proposal_store.values():
            lines.append(f"ID: {proposal.id}")
            lines.append(f"  Type: {proposal.type}")
            lines.append(f"  Path: {proposal.path}")
            lines.append(f"  Description: {proposal.description}")
            lines.append(f"  Created: {proposal.created_at}")
            lines.append("")

        return ToolResult(
            output="\n".join(lines),
            metadata={
                "count": len(_proposal_store),
                "proposals": [
                    {
                        "id": p.id,
                        "type": p.type,
                        "path": p.path,
                        "description": p.description,
                    }
                    for p in _proposal_store.values()
                ],
            },
        )


class DiscardProposalParameters(ToolParameters):
    """Parameters for discard_proposal tool."""

    proposal_id: str = Field(..., description="ID of the proposal to discard")


class DiscardProposalTool(Tool):
    """Discard a proposal without applying it."""

    tool_id = "discard_proposal"
    description = "Discard a proposal without applying it."
    parameters = DiscardProposalParameters

    async def execute(self, params: DiscardProposalParameters, ctx: ToolContext) -> ToolResult:
        """Discard a proposal."""
        if params.proposal_id not in _proposal_store:
            return ToolResult(
                output=f"Proposal not found: {params.proposal_id}",
                success=False,
            )

        proposal = _proposal_store.pop(params.proposal_id)

        return ToolResult(
            output=f"Discarded proposal {params.proposal_id} for {proposal.path}",
            metadata={"proposal_id": params.proposal_id},
        )
