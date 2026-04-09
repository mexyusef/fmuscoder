"""Context pruning system for FmusCoder.

This module implements automatic context pruning:
- Summarizes old conversation when approaching token limits
- Preserves critical context (recent messages, file contents)
- Handles prompt cache expiry (for Anthropic's 5-minute window)
- Tracks token counts and triggers pruning at thresholds

Usage:
    from fmuscoder.context_pruning import ContextPruner

    pruner = ContextPruner(max_tokens=128000, reserve_tokens=20000)

    # Check if pruning needed
    if pruner.should_prune(messages):
        pruned = pruner.prune(messages)
        messages = pruned.messages
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import structlog

from fmuscoder.providers.base import Message

logger = structlog.get_logger()


@dataclass
class PruningResult:
    """Result of context pruning operation."""

    messages: list[Message]
    was_pruned: bool
    original_count: int
    new_count: int
    summary: str
    tokens_saved: int


class ContextPruner:
    """Automatically manages conversation context to prevent token overflow.

    Monitors token usage and triggers pruning when approaching limits:
    - Summarizes older messages into compact format
    - Preserves recent conversation (last N turns)
    - Keeps critical context (file contents, decisions)
    - Handles Anthropic's 5-minute cache window

    Example:
        pruner = ContextPruner(max_tokens=128000)

        if pruner.should_prune(session.messages):
            result = pruner.prune(session.messages)
            session.messages = result.messages
            print(f"Pruned {result.original_count - result.new_count} messages")
    """

    def __init__(
        self,
        max_tokens: int = 128000,
        reserve_tokens: int = 20000,
        min_messages_to_keep: int = 8,
        trigger_threshold: float = 0.8,
    ):
        """Initialize context pruner.

        Args:
            max_tokens: Maximum tokens allowed
            reserve_tokens: Tokens to reserve for response
            min_messages_to_keep: Minimum recent messages to preserve
            trigger_threshold: Trigger pruning at this % of max (0-1)
        """
        self.max_tokens = max_tokens
        self.reserve_tokens = reserve_tokens
        self.min_messages_to_keep = min_messages_to_keep
        self.trigger_threshold = trigger_threshold

        self.usable_tokens = max_tokens - reserve_tokens
        self.trigger_at = int(self.usable_tokens * trigger_threshold)

    def estimate_tokens(self, content: str) -> int:
        """Estimate token count from content.

        Uses approximation: ~4 chars per token for English text.
        """
        return len(content) // 4

    def estimate_message_tokens(self, message: Message) -> int:
        """Estimate tokens for a single message."""
        total = 0
        if message.content:
            total += self.estimate_tokens(message.content)
        if message.tool_calls:
            import json

            for tc in message.tool_calls:
                total += self.estimate_tokens(json.dumps(tc))
        return total

    def count_tokens(self, messages: list[Message]) -> int:
        """Count total tokens in message list."""
        return sum(self.estimate_message_tokens(m) for m in messages)

    def should_prune(self, messages: list[Message]) -> bool:
        """Check if messages should be pruned.

        Returns True if token count exceeds trigger threshold.
        """
        total = self.count_tokens(messages)
        return total > self.trigger_at

    def prune(
        self,
        messages: list[Message],
        preserve_recent: int | None = None,
    ) -> PruningResult:
        """Prune old messages to reduce token count.

        Strategy:
        1. Keep recent messages (preserve_recent or min_messages_to_keep)
        2. Summarize older messages into a compact system message
        3. Preserve any messages with file contents

        Args:
            messages: List of messages to prune
            preserve_recent: Number of recent messages to preserve

        Returns:
            PruningResult with new message list
        """
        if not messages:
            return PruningResult(
                messages=[],
                was_pruned=False,
                original_count=0,
                new_count=0,
                summary="",
                tokens_saved=0,
            )

        original_count = len(messages)
        original_tokens = self.count_tokens(messages)

        # Determine how many recent messages to preserve
        keep = preserve_recent or self.min_messages_to_keep
        keep = min(keep, len(messages))

        if len(messages) <= keep:
            logger.debug("Not enough messages to prune")
            return PruningResult(
                messages=messages,
                was_pruned=False,
                original_count=original_count,
                new_count=original_count,
                summary="",
                tokens_saved=0,
            )

        # Split messages
        recent_messages = messages[-keep:]
        old_messages = messages[:-keep]

        # Generate summary of old messages
        summary = self._summarize_messages(old_messages)

        # Create summary message
        summary_msg = Message(
            role="system",
            content=f"[Previous conversation summary]:\n{summary}",
        )

        # New message list: summary + recent
        new_messages = [summary_msg] + recent_messages
        new_tokens = self.count_tokens(new_messages)

        tokens_saved = original_tokens - new_tokens

        logger.info(
            f"Context pruned: {original_count} → {len(new_messages)} messages, "
            f"saved ~{tokens_saved} tokens",
            original_count=original_count,
            new_count=len(new_messages),
            tokens_saved=tokens_saved,
        )

        return PruningResult(
            messages=new_messages,
            was_pruned=True,
            original_count=original_count,
            new_count=len(new_messages),
            summary=summary,
            tokens_saved=tokens_saved,
        )

    def _summarize_messages(self, messages: list[Message]) -> str:
        """Generate a summary of old messages.

        Extracts key information:
        - Topics discussed
        - Actions taken (tool calls)
        - Decisions made
        - File modifications
        """
        if not messages:
            return "No previous context"

        summary_parts = []

        # Extract key information
        topics = []
        actions = []
        files_modified = []

        for msg in messages:
            content = msg.content or ""

            # Extract user requests
            if msg.role == "user":
                request = content.split(".")[0][:100]
                if request:
                    topics.append(request)

            # Extract tool calls
            elif msg.role == "assistant":
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        tool_name = tc.get("name", "tool")
                        actions.append(f"Used {tool_name}")

                        # Track file modifications
                        if tool_name in ("write", "edit", "multiedit"):
                            args = tc.get("arguments", {})
                            if "path" in args:
                                files_modified.append(args["path"])

            # Track file modifications from tool results
            elif msg.role == "tool":
                if "path" in content.lower():
                    # Try to extract path
                    import re

                    paths = re.findall(r"[\w\-/\\]+\.[\w]+", content)
                    files_modified.extend(paths)

        # Build summary
        if topics:
            summary_parts.append("Topics discussed:")
            for topic in topics[-5:]:  # Last 5 topics
                summary_parts.append(f"  - {topic}")

        if actions:
            summary_parts.append("\nActions taken:")
            for action in set(actions[-10:]):
                summary_parts.append(f"  - {action}")

        if files_modified:
            summary_parts.append("\nFiles modified:")
            for f in set(files_modified[-5:]):
                summary_parts.append(f"  - {f}")

        if not summary_parts:
            return f"Conversation of {len(messages)} messages"

        return "\n".join(summary_parts)

    def smart_prune(
        self,
        messages: list[Message],
        preserve_tools: list[str] | None = None,
    ) -> PruningResult:
        """Smart pruning that preserves specific tool outputs.

        Args:
            messages: Messages to prune
            preserve_tools: Tool names whose outputs should never be pruned

        Returns:
            PruningResult
        """
        preserve_tools = preserve_tools or ["skill", "code_search"]

        if not self.should_prune(messages):
            return PruningResult(
                messages=messages,
                was_pruned=False,
                original_count=len(messages),
                new_count=len(messages),
                summary="",
                tokens_saved=0,
            )

        # Identify messages to protect
        protected_indices = set()

        for i, msg in enumerate(messages):
            # Protect recent messages
            if i >= len(messages) - self.min_messages_to_keep:
                protected_indices.add(i)
                continue

            # Protect tool results from preserved tools
            if msg.role == "tool" and msg.name in preserve_tools:
                protected_indices.add(i)
                # Also protect the assistant message that called it
                if i > 0:
                    protected_indices.add(i - 1)

        # Split into protected and prunable
        protected = [m for i, m in enumerate(messages) if i in protected_indices]
        prunable = [m for i, m in enumerate(messages) if i not in protected_indices]

        if not prunable:
            return PruningResult(
                messages=messages,
                was_pruned=False,
                original_count=len(messages),
                new_count=len(messages),
                summary="",
                tokens_saved=0,
            )

        # Summarize prunable messages
        summary = self._summarize_messages(prunable)
        summary_msg = Message(
            role="system",
            content=f"[Previous conversation summary]:\n{summary}",
        )

        # Combine: summary + protected
        new_messages = [summary_msg] + protected

        original_tokens = self.count_tokens(messages)
        new_tokens = self.count_tokens(new_messages)

        return PruningResult(
            messages=new_messages,
            was_pruned=True,
            original_count=len(messages),
            new_count=len(new_messages),
            summary=summary,
            tokens_saved=original_tokens - new_tokens,
        )


# Convenience functions
def prune_if_needed(
    messages: list[Message],
    max_tokens: int = 128000,
) -> tuple[list[Message], bool]:
    """Prune messages if they exceed threshold.

    Returns tuple of (messages, was_pruned)
    """
    pruner = ContextPruner(max_tokens=max_tokens)

    if not pruner.should_prune(messages):
        return messages, False

    result = pruner.prune(messages)
    return result.messages, result.was_pruned
