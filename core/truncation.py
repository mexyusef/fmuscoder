"""Output truncation utilities for limiting tool output size."""

import tempfile
from pathlib import Path

import structlog

logger = structlog.get_logger()

# Default maximum output size (50KB)
DEFAULT_MAX_OUTPUT_SIZE = 50_000

# Size at which to warn about large outputs (30KB)
WARNING_THRESHOLD = 30_000


class OutputTruncation:
    """Utility class for truncating large tool outputs.

    This class provides methods to:
    1. Check if output needs truncation
    2. Truncate output and save full content to file
    3. Format truncated output with metadata

    Usage:
        truncated = OutputTruncation.truncate(
            content=large_output,
            tool_id="bash",
            max_size=50_000
        )
        # truncated.content - truncated string for LLM
        # truncated.was_truncated - bool
        # truncated.output_path - path to full output file (if truncated)
    """

    def __init__(self, max_size: int = DEFAULT_MAX_OUTPUT_SIZE):
        self.max_size = max_size
        self.temp_dir = Path(tempfile.gettempdir()) / "fmuscoder_outputs"
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def should_truncate(self, content: str) -> bool:
        """Check if content exceeds the maximum size."""
        return len(content) > self.max_size

    def truncate(
        self,
        content: str,
        tool_id: str,
        session_id: str | None = None,
        max_size: int | None = None,
    ) -> dict:
        """Truncate output if it exceeds max_size.

        Args:
            content: The original tool output
            tool_id: The tool that produced the output
            session_id: Optional session ID for organizing temp files
            max_size: Override the default max size

        Returns:
            Dictionary with:
            - content: The (possibly truncated) content
            - was_truncated: Whether truncation occurred
            - output_path: Path to full output file (if truncated)
            - original_size: Original content size
            - truncated_size: Size after truncation
        """
        max_size = max_size or self.max_size
        original_size = len(content)

        # Check if truncation is needed
        if original_size <= max_size:
            return {
                "content": content,
                "was_truncated": False,
                "output_path": None,
                "original_size": original_size,
                "truncated_size": original_size,
            }

        # Generate output file path
        timestamp = structlog.contextvars.get_contextvars().get("timestamp", "")
        if not timestamp:
            from datetime import datetime

            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

        session_part = f"_{session_id}" if session_id else ""
        output_filename = f"{tool_id}{session_part}_{timestamp}.txt"
        output_path = self.temp_dir / output_filename

        # Save full content to file
        output_path.write_text(content, encoding="utf-8")

        # Create truncated content
        truncated_content = content[:max_size]
        truncation_notice = (
            f"\n\n[Output truncated - {original_size:,} chars total]\n"
            f"[Showing first {max_size:,} chars]\n"
            f"[Full output saved to: {output_path}]\n"
        )
        truncated_content = truncated_content + truncation_notice

        logger.info(
            "Output truncated",
            tool_id=tool_id,
            original_size=original_size,
            truncated_size=len(truncated_content),
            output_path=str(output_path),
        )

        return {
            "content": truncated_content,
            "was_truncated": True,
            "output_path": str(output_path),
            "original_size": original_size,
            "truncated_size": len(truncated_content),
        }

    def get_full_output(self, output_path: str) -> str | None:
        """Retrieve the full output from a saved file.

        Args:
            output_path: Path to the saved output file

        Returns:
            Full output content or None if file doesn't exist
        """
        path = Path(output_path)
        if path.exists():
            return path.read_text(encoding="utf-8")
        return None


# Global instance for convenience
def truncate_output(
    content: str,
    tool_id: str,
    session_id: str | None = None,
    max_size: int | None = None,
) -> dict:
    """Truncate output if it exceeds max_size.

    Convenience function using the global OutputTruncation instance.

    Args:
        content: The original tool output
        tool_id: The tool that produced the output
        session_id: Optional session ID
        max_size: Override default max size

    Returns:
        Dictionary with truncated content and metadata
    """
    truncator = OutputTruncation()
    return truncator.truncate(content, tool_id, session_id, max_size)
