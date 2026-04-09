"""Permission system for FmusCoder with pattern-based matching."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from typing import Literal

from fmuscoder.config.loader import PermissionRule, get_config


PermissionAction = Literal["allow", "ask", "deny"]


@dataclass
class PermissionCheckResult:
    """Result of a permission check."""

    allowed: bool
    needs_confirmation: bool
    tool_name: str
    message: str | None = None


def match_pattern(pattern: str, path: str) -> bool:
    """Match a path against a glob pattern."""
    return fnmatch.fnmatch(path, pattern)


def check_permission(
    tool_name: str,
    path: str | None = None,
    agent_name: str = "code",
) -> PermissionCheckResult:
    """Check if a tool is allowed to run.

    Args:
        tool_name: Name of the tool
        path: Optional file path for pattern matching
        agent_name: Agent name to get permissions for

    Returns:
        PermissionCheckResult with the decision
    """
    config = get_config()

    # Get agent config
    agent_config = getattr(config.agents, agent_name, None)
    if not agent_config:
        return PermissionCheckResult(
            allowed=True,
            needs_confirmation=False,
            tool_name=tool_name,
        )

    # Get permissions for this agent
    permissions = agent_config.permissions

    # Default to allow if no permissions defined
    if not permissions:
        return PermissionCheckResult(
            allowed=True,
            needs_confirmation=False,
            tool_name=tool_name,
        )

    # Find matching permission rule
    # Rules are evaluated in order, first match wins
    default_action: PermissionAction = "allow"

    for rule in permissions:
        # Check tool match
        tool_matches = rule.tool == "*" or rule.tool == tool_name
        if not tool_matches:
            continue

        # If path provided, check pattern
        if path and rule.pattern and rule.pattern != "*":
            if not match_pattern(path, rule.pattern):
                continue

        # Found matching rule
        action = rule.action

        if action == "allow":
            return PermissionCheckResult(
                allowed=True,
                needs_confirmation=False,
                tool_name=tool_name,
            )
        elif action == "deny":
            return PermissionCheckResult(
                allowed=False,
                needs_confirmation=False,
                tool_name=tool_name,
                message=f"Tool '{tool_name}' denied by permission policy",
            )
        elif action == "ask":
            return PermissionCheckResult(
                allowed=False,
                needs_confirmation=True,
                tool_name=tool_name,
                message=f"Tool '{tool_name}' requires confirmation",
            )

    # No matching rule, allow by default
    return PermissionCheckResult(
        allowed=True,
        needs_confirmation=False,
        tool_name=tool_name,
    )


def is_allowed(tool_name: str, path: str | None = None, agent_name: str = "code") -> bool:
    """Check if a tool is allowed without confirmation."""
    result = check_permission(tool_name, path, agent_name)
    return result.allowed


def needs_confirmation(tool_name: str, path: str | None = None, agent_name: str = "code") -> bool:
    """Check if a tool needs user confirmation."""
    result = check_permission(tool_name, path, agent_name)
    return result.needs_confirmation


async def confirm(tool_name: str) -> bool:
    """Ask user for confirmation."""
    from rich.console import Console
    from rich.prompt import Confirm

    console = Console()
    return await Confirm.ask(f"Allow '{tool_name}' to execute?")
