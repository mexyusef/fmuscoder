"""PermissionNext - Advanced permission system with pattern-based matching.

This is an enhanced permission system inspired by OpenCode that provides:
- Pattern-based permission rules (glob-style matching)
- Per-agent permission configuration
- Evaluation of permissions before tool execution
- Support for allow/ask/deny actions

Example configuration:
    permission_rules = [
        PermissionRule(tool="bash", pattern="rm -rf", action="deny"),
        PermissionRule(tool="write", pattern="*.md", action="ask"),
        PermissionRule(tool="read", pattern="*", action="allow"),
    ]
"""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from typing import Literal
from pathlib import Path

PermissionAction = Literal["allow", "ask", "deny"]


@dataclass
class PermissionRule:
    """A single permission rule.

    Attributes:
        permission: Tool name to match (e.g., "bash", "write", "*")
        pattern: Path/command pattern to match (e.g., "*.env", "rm -rf", "*")
        action: Action to take ("allow", "ask", "deny")
    """

    permission: str
    pattern: str
    action: PermissionAction


@dataclass
class PermissionEvaluation:
    """Result of permission evaluation.

    Attributes:
        action: The determined action ("allow", "ask", "deny")
        rule: The rule that matched (if any)
        message: Optional message explaining the decision
    """

    action: PermissionAction
    rule: PermissionRule | None = None
    message: str | None = None


class PermissionNext:
    """Advanced permission evaluator with pattern matching.

    This class evaluates permission rules to determine if a tool operation
    should be allowed, denied, or require user confirmation.

    Rules are evaluated in order, and the first matching rule wins.

    Usage:
        rules = [
            PermissionRule("bash", "rm -rf", "deny"),
            PermissionRule("write", "*.env", "ask"),
            PermissionRule("read", "*", "allow"),
        ]

        evaluator = PermissionNext(rules)
        result = evaluator.evaluate("bash", "rm -rf /home")
        # result.action == "deny"
    """

    def __init__(self, rules: list[PermissionRule] | None = None):
        """Initialize with a list of permission rules.

        Args:
            rules: List of PermissionRule objects, evaluated in order
        """
        self.rules = rules or []

    def evaluate(
        self,
        permission: str,
        pattern: str,
    ) -> PermissionEvaluation:
        """Evaluate permission for a tool operation.

        Args:
            permission: Tool name (e.g., "bash", "write")
            pattern: Resource being accessed (e.g., file path, command)

        Returns:
            PermissionEvaluation with the determined action
        """
        for rule in self.rules:
            if self._matches(rule, permission, pattern):
                return PermissionEvaluation(
                    action=rule.action,
                    rule=rule,
                    message=self._get_message(rule, permission, pattern),
                )

        # Default: allow if no rules match
        return PermissionEvaluation(
            action="allow",
            rule=None,
            message=f"No matching rule for '{permission}' on '{pattern}', allowing by default",
        )

    def is_allowed(self, permission: str, pattern: str) -> bool:
        """Check if operation is allowed without confirmation.

        Args:
            permission: Tool name
            pattern: Resource pattern

        Returns:
            True if action is "allow", False otherwise
        """
        result = self.evaluate(permission, pattern)
        return result.action == "allow"

    def is_denied(self, permission: str, pattern: str) -> bool:
        """Check if operation is denied.

        Args:
            permission: Tool name
            pattern: Resource pattern

        Returns:
            True if action is "deny", False otherwise
        """
        result = self.evaluate(permission, pattern)
        return result.action == "deny"

    def needs_ask(self, permission: str, pattern: str) -> bool:
        """Check if operation needs user confirmation.

        Args:
            permission: Tool name
            pattern: Resource pattern

        Returns:
            True if action is "ask", False otherwise
        """
        result = self.evaluate(permission, pattern)
        return result.action == "ask"

    def _matches(self, rule: PermissionRule, permission: str, pattern: str) -> bool:
        """Check if a rule matches the given permission and pattern.

        Args:
            rule: PermissionRule to check
            permission: Tool name
            pattern: Resource pattern

        Returns:
            True if rule matches
        """
        # Check tool permission match
        if rule.permission != "*" and rule.permission != permission:
            return False

        # Check pattern match (glob-style)
        if rule.pattern != "*":
            if not fnmatch.fnmatch(pattern, rule.pattern):
                return False

        return True

    def _get_message(self, rule: PermissionRule, permission: str, pattern: str) -> str:
        """Generate a message explaining the permission decision.

        Args:
            rule: The matching rule
            permission: Tool name
            pattern: Resource pattern

        Returns:
            Human-readable message
        """
        action_desc = {
            "allow": "allowed",
            "ask": "requires confirmation",
            "deny": "denied",
        }

        return (
            f"Tool '{permission}' on '{pattern}' is {action_desc[rule.action]} "
            f"by rule: {rule.permission}:{rule.pattern} -> {rule.action}"
        )

    @classmethod
    def from_config(cls, config: dict) -> "PermissionNext":
        """Create PermissionNext from configuration dictionary.

        Args:
            config: Dictionary with "rules" key containing list of rule dicts

        Returns:
            PermissionNext instance
        """
        rules = []
        for rule_dict in config.get("rules", []):
            rules.append(
                PermissionRule(
                    permission=rule_dict.get("permission", "*"),
                    pattern=rule_dict.get("pattern", "*"),
                    action=rule_dict.get("action", "allow"),
                )
            )
        return cls(rules)

    def to_config(self) -> dict:
        """Convert to configuration dictionary.

        Returns:
            Dictionary representation of rules
        """
        return {
            "rules": [
                {
                    "permission": rule.permission,
                    "pattern": rule.pattern,
                    "action": rule.action,
                }
                for rule in self.rules
            ]
        }


# Default permission rules
DEFAULT_PERMISSION_RULES = [
    # Dangerous operations - deny
    PermissionRule("bash", "rm -rf*", "deny"),
    PermissionRule("bash", "sudo*", "ask"),
    # Sensitive files - ask
    PermissionRule("write", "*.env*", "ask"),
    PermissionRule("write", "*password*", "ask"),
    PermissionRule("write", "*secret*", "ask"),
    PermissionRule("write", "*key*", "ask"),
    # Configuration files - ask
    PermissionRule("write", "*.toml", "ask"),
    PermissionRule("write", "*.yaml", "ask"),
    PermissionRule("write", "*.yml", "ask"),
    PermissionRule("write", "*.json", "ask"),
    # Git operations - ask
    PermissionRule("bash", "git push*", "ask"),
    PermissionRule("bash", "git reset*", "ask"),
    PermissionRule("bash", "git checkout*", "ask"),
    # Read operations - allow
    PermissionRule("read", "*", "allow"),
    # Default - ask for unknown
    PermissionRule("*", "*", "ask"),
]


# Predefined permission sets
class PermissionSets:
    """Predefined permission rule sets for different agent types."""

    @staticmethod
    def build_agent() -> list[PermissionRule]:
        """Permissions for build agent (full access)."""
        return [
            PermissionRule("*", "*", "allow"),
        ]

    @staticmethod
    def plan_agent() -> list[PermissionRule]:
        """Permissions for plan agent (read-only)."""
        return [
            PermissionRule("read", "*", "allow"),
            PermissionRule("glob", "*", "allow"),
            PermissionRule("grep", "*", "allow"),
            PermissionRule("*", "*", "deny"),
        ]

    @staticmethod
    def debug_agent() -> list[PermissionRule]:
        """Permissions for debug agent (read + limited write)."""
        return [
            PermissionRule("read", "*", "allow"),
            PermissionRule("write", "*test*", "allow"),
            PermissionRule("write", "*debug*", "allow"),
            PermissionRule("write", "*.log", "allow"),
            PermissionRule("edit", "*", "ask"),
            PermissionRule("write", "*", "ask"),
            PermissionRule("bash", "*", "ask"),
        ]

    @staticmethod
    def safe_defaults() -> list[PermissionRule]:
        """Safe default permissions with explicit asks for dangerous operations."""
        return DEFAULT_PERMISSION_RULES.copy()


# Global evaluator instance
_default_evaluator: PermissionNext | None = None


def get_default_evaluator() -> PermissionNext:
    """Get the default permission evaluator."""
    global _default_evaluator
    if _default_evaluator is None:
        _default_evaluator = PermissionNext(DEFAULT_PERMISSION_RULES)
    return _default_evaluator


def evaluate_permission(
    permission: str,
    pattern: str,
    rules: list[PermissionRule] | None = None,
) -> PermissionEvaluation:
    """Evaluate permission using default or provided rules.

    Convenience function for quick permission checks.

    Args:
        permission: Tool name
        pattern: Resource pattern
        rules: Optional custom rules (uses defaults if not provided)

    Returns:
        PermissionEvaluation result
    """
    if rules:
        evaluator = PermissionNext(rules)
    else:
        evaluator = get_default_evaluator()

    return evaluator.evaluate(permission, pattern)
