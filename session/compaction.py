"""Session compaction - automatically summarize old messages to prevent context overflow.

This module implements automatic session compaction similar to OpenCode:
- Monitors token usage during conversation
- Triggers compaction at 80% of context limit
- Summarizes older messages into a summary message
- Removes detailed tool outputs from old messages
- Preserves recent conversation intact
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog

from fmuscoder.providers.base import Message
from fmuscoder.providers.registry import get_provider

logger = structlog.get_logger()

# Buffer to leave room for response (20k tokens)
COMPACTION_BUFFER = 20_000

# Minimum tokens to trigger compaction
MIN_COMPACTION_THRESHOLD = 100_000

# Tokens to prune at minimum
PRUNE_MINIMUM = 20_000

# Tokens to protect (don't prune these)
PRUNE_PROTECT = 40_000


@dataclass
class CompactionResult:
    """Result of a compaction operation."""

    was_compacted: bool
    original_tokens: int
    new_tokens: int
    summary: str | None = None
    messages_removed: int = 0


class SessionCompactor:
    """Compacts sessions by summarizing old messages.

    Usage:
        compactor = SessionCompactor()
        result = compactor.compact_if_needed(
            messages=session_messages,
            model="gpt-4o",
            provider="openai"
        )

        if result.was_compacted:
            print(f"Compacted {result.messages_removed} messages")
            print(f"Saved {result.original_tokens - result.new_tokens} tokens")
    """

    def __init__(self, buffer_tokens: int = COMPACTION_BUFFER):
        self.buffer_tokens = buffer_tokens

    def estimate_tokens(self, content: str) -> int:
        """Estimate token count from content.

        Uses a simple approximation: ~4 chars per token.
        """
        return len(content) // 4

    def estimate_message_tokens(self, message: Message) -> int:
        """Estimate tokens for a single message."""
        total = 0
        if message.content:
            total += self.estimate_tokens(message.content)
        if message.tool_calls:
            for tc in message.tool_calls:
                total += self.estimate_tokens(json.dumps(tc))
        return total

    def get_context_limit(self, model: str, provider: str) -> int:
        """Get the context limit for a model."""
        # Common model context limits
        limits = {
            "gpt-4o": 128_000,
            "gpt-4o-mini": 128_000,
            "claude-3-5-sonnet": 200_000,
            "claude-3-opus": 200_000,
            "gemini-2.5-flash": 1_000_000,
            "gemini-2.0-flash": 1_000_000,
            "gemini-1.5-pro": 1_000_000,
            "deepseek-chat": 128_000,
            "llama-3.1-70b": 128_000,
        }

        # Try to get from provider
        try:
            prov = get_provider(provider)
            if prov and hasattr(prov, "get_context_limit"):
                return prov.get_context_limit(model)
        except Exception:
            pass

        return limits.get(model, 128_000)  # Default to 128k

    def should_compact(
        self,
        messages: list[Message],
        model: str,
        provider: str,
    ) -> tuple[bool, int, int]:
        """Check if compaction is needed.

        Returns:
            Tuple of (should_compact, current_tokens, max_tokens)
        """
        total_tokens = sum(self.estimate_message_tokens(m) for m in messages)
        max_tokens = self.get_context_limit(model, provider)
        usable_tokens = max_tokens - self.buffer_tokens

        return total_tokens > usable_tokens, total_tokens, usable_tokens

    def compact_if_needed(
        self,
        messages: list[Message],
        model: str,
        provider: str,
    ) -> CompactionResult:
        """Compact messages if they exceed the context limit.

        This method:
        1. Checks if compaction is needed
        2. If so, summarizes old messages
        3. Replaces old messages with summary
        4. Preserves recent conversation

        Args:
            messages: List of conversation messages
            model: Model name
            provider: Provider name

        Returns:
            CompactionResult with details
        """
        should_compact, current_tokens, max_tokens = self.should_compact(messages, model, provider)

        if not should_compact:
            return CompactionResult(
                was_compacted=False,
                original_tokens=current_tokens,
                new_tokens=current_tokens,
            )

        logger.info(
            "Session compaction triggered",
            current_tokens=current_tokens,
            max_tokens=max_tokens,
            message_count=len(messages),
        )

        # Find the cutoff point for compaction
        # We want to keep recent messages (at least 4 turns)
        min_messages_to_keep = 8  # 4 turns (user + assistant pairs)

        if len(messages) <= min_messages_to_keep:
            logger.warning(
                "Not enough messages to compact safely",
                message_count=len(messages),
            )
            return CompactionResult(
                was_compacted=False,
                original_tokens=current_tokens,
                new_tokens=current_tokens,
            )

        # Calculate token budget for messages to keep
        recent_messages = messages[-min_messages_to_keep:]
        recent_tokens = sum(self.estimate_message_tokens(m) for m in recent_messages)

        # Find how many old messages we can summarize
        old_messages = messages[:-min_messages_to_keep]

        if len(old_messages) < 2:
            logger.warning(
                "Not enough old messages to summarize",
                old_count=len(old_messages),
            )
            return CompactionResult(
                was_compacted=False,
                original_tokens=current_tokens,
                new_tokens=current_tokens,
            )

        # Generate summary of old messages
        summary = self._generate_summary(old_messages)

        # Create summary message
        summary_message = Message(
            role="system",
            content=f"[Previous conversation summary]:\n{summary}",
        )

        # Replace old messages with summary
        new_messages = [summary_message] + recent_messages

        new_tokens = sum(self.estimate_message_tokens(m) for m in new_messages)

        logger.info(
            "Session compacted",
            old_messages=len(old_messages),
            new_messages=len(new_messages),
            tokens_saved=current_tokens - new_tokens,
        )

        # Update the messages list in place
        messages.clear()
        messages.extend(new_messages)

        return CompactionResult(
            was_compacted=True,
            original_tokens=current_tokens,
            new_tokens=new_tokens,
            summary=summary,
            messages_removed=len(old_messages),
        )

    def _generate_summary(self, messages: list[Message]) -> str:
        """Generate a summary of old messages.

        For now, this creates a simple text summary.
        In the future, this could use an LLM to generate a better summary.
        """
        summary_parts = []

        # Extract key information
        topics = []
        actions = []
        decisions = []

        for msg in messages:
            content = msg.content or ""

            # Look for key phrases
            if msg.role == "user":
                # Extract user requests (first sentence or first 100 chars)
                request = content.split(".")[0][:100]
                if request:
                    topics.append(request)

            elif msg.role == "assistant":
                # Look for tool calls (actions taken)
                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        actions.append(f"Used {tc.get('name', 'tool')}")

                # Look for decisions or conclusions
                if "decided" in content.lower() or "conclusion" in content.lower():
                    decisions.append(content[:200])

        # Build summary
        if topics:
            summary_parts.append("Topics discussed:")
            for topic in topics[-5:]:  # Last 5 topics
                summary_parts.append(f"  - {topic}")

        if actions:
            summary_parts.append("\nActions taken:")
            for action in set(actions[-10:]):  # Unique recent actions
                summary_parts.append(f"  - {action}")

        if decisions:
            summary_parts.append("\nKey decisions:")
            for decision in decisions[-3:]:
                summary_parts.append(f"  - {decision}")

        if not summary_parts:
            return f"Conversation of {len(messages)} messages"

        return "\n".join(summary_parts)

    def prune_tool_outputs(
        self,
        messages: list[Message],
        max_tool_output_size: int = 5_000,
    ) -> int:
        """Prune large tool outputs from messages.

        This reduces token count by truncating tool outputs that are
        larger than the specified size.

        Args:
            messages: List of messages
            max_tool_output_size: Maximum size for tool outputs

        Returns:
            Number of tool outputs pruned
        """
        pruned = 0

        for msg in messages:
            if msg.role == "tool" and msg.content:
                if len(msg.content) > max_tool_output_size:
                    original_size = len(msg.content)
                    msg.content = (
                        msg.content[:max_tool_output_size] + f"\n\n"
                        f"[Output truncated from {original_size} chars]"
                    )
                    pruned += 1

        return pruned


# Global instance
def compact_session(
    messages: list[Message],
    model: str,
    provider: str,
) -> CompactionResult:
    """Compact a session if needed.

    Convenience function using the global SessionCompactor.
    """
    compactor = SessionCompactor()
    return compactor.compact_if_needed(messages, model, provider)
