"""Session persistence for FmusCoder.

Saves and loads conversation history.
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import structlog

from fmuscoder.config.loader import get_config
from fmuscoder.providers.base import Message

logger = structlog.get_logger()


class SessionStore:
    """Store for saving and loading sessions."""

    def __init__(self, session_dir: Path | None = None) -> None:
        """Initialize the session store.

        Args:
            session_dir: Directory to store sessions
        """
        if session_dir is None:
            config = get_config()
            session_dir = config.session_dir

        self.session_dir = Path(session_dir).expanduser()
        self.session_dir.mkdir(parents=True, exist_ok=True)

    def save_session(
        self,
        session_id: str,
        messages: list[Message],
        metadata: dict[str, Any] | None = None,
    ) -> Path:
        """Save a session to disk.

        Args:
            session_id: Session identifier
            messages: List of messages
            metadata: Optional metadata

        Returns:
            Path to saved session file
        """
        filepath = self.session_dir / f"{session_id}.json"

        data = {
            "session_id": session_id,
            "saved_at": datetime.now().isoformat(),
            "messages": [
                {
                    "role": msg.role,
                    "content": msg.content,
                    "tool_calls": msg.tool_calls,
                    "tool_call_id": msg.tool_call_id,
                    "name": msg.name,
                }
                for msg in messages
            ],
            "metadata": metadata or {},
        }

        with open(filepath, "w") as f:
            json.dump(data, f, indent=2)

        logger.debug(f"Saved session {session_id} to {filepath}")
        return filepath

    def load_session(self, session_id: str) -> dict[str, Any] | None:
        """Load a session from disk.

        Args:
            session_id: Session identifier

        Returns:
            Session data or None if not found
        """
        filepath = self.session_dir / f"{session_id}.json"

        if not filepath.exists():
            return None

        try:
            with open(filepath) as f:
                data = json.load(f)

            logger.debug(f"Loaded session {session_id} from {filepath}")
            return data

        except Exception as e:
            logger.error(f"Failed to load session {session_id}: {e}")
            return None

    def load_messages(self, session_id: str) -> list[Message] | None:
        """Load messages from a session.

        Args:
            session_id: Session identifier

        Returns:
            List of messages or None if not found
        """
        data = self.load_session(session_id)

        if data is None:
            return None

        return [
            Message(
                role=msg["role"],
                content=msg.get("content"),
                tool_calls=msg.get("tool_calls"),
                tool_call_id=msg.get("tool_call_id"),
                name=msg.get("name"),
            )
            for msg in data.get("messages", [])
        ]

    def list_sessions(self) -> list[dict[str, Any]]:
        """List all saved sessions.

        Returns:
            List of session metadata
        """
        sessions = []

        for filepath in self.session_dir.glob("*.json"):
            try:
                with open(filepath) as f:
                    data = json.load(f)

                sessions.append(
                    {
                        "session_id": data.get("session_id"),
                        "saved_at": data.get("saved_at"),
                        "message_count": len(data.get("messages", [])),
                        "filepath": str(filepath),
                    }
                )
            except Exception as e:
                logger.warning(f"Failed to read session file {filepath}: {e}")

        # Sort by saved_at descending
        sessions.sort(key=lambda s: s.get("saved_at", ""), reverse=True)

        return sessions

    def delete_session(self, session_id: str) -> bool:
        """Delete a session.

        Args:
            session_id: Session identifier

        Returns:
            True if deleted, False if not found
        """
        filepath = self.session_dir / f"{session_id}.json"

        if filepath.exists():
            filepath.unlink()
            logger.debug(f"Deleted session {session_id}")
            return True

        return False

    def clear_old_sessions(self, max_age_days: int = 30) -> int:
        """Delete sessions older than max_age_days.

        Args:
            max_age_days: Maximum age in days

        Returns:
            Number of sessions deleted
        """
        import time

        cutoff = time.time() - (max_age_days * 24 * 60 * 60)
        deleted = 0

        for filepath in self.session_dir.glob("*.json"):
            if filepath.stat().st_mtime < cutoff:
                filepath.unlink()
                deleted += 1
                logger.debug(f"Deleted old session: {filepath.name}")

        if deleted > 0:
            logger.info(f"Deleted {deleted} old sessions")

        return deleted

    def fork_session(
        self,
        session_id: str,
        message_index: int,
        name: str | None = None,
    ) -> dict[str, Any] | None:
        """Fork a session from a specific message index.

        Creates a new session with messages up to the fork point.
        This is useful for trying different approaches from a specific
        point in the conversation.

        Args:
            session_id: Source session ID to fork from
            message_index: Index of last message to include (0-based)
            name: Optional name for the forked session

        Returns:
            Forked session data or None if source not found

        Example:
            # Fork after 5th message
            forked = store.fork_session("abc123", 4, "Try different approach")
        """
        source = self.load_session(session_id)
        if not source:
            return None

        messages = source.get("messages", [])

        # Validate message index
        if message_index < 0 or message_index >= len(messages):
            logger.warning(
                f"Invalid message index {message_index} for session {session_id} "
                f"(has {len(messages)} messages)"
            )
            return None

        # Generate new session ID
        import uuid
        from datetime import datetime

        new_session_id = str(uuid.uuid4())
        now = datetime.now().isoformat()

        # Create forked session
        forked = {
            "session_id": new_session_id,
            "created_at": now,
            "saved_at": now,
            "name": name or f"{source.get('name', 'Session')} (fork)",
            "messages": messages[: message_index + 1],
            "metadata": {
                **source.get("metadata", {}),
                "forked_from": session_id,
                "forked_at_message": message_index,
                "forked_at": now,
            },
        }

        # Save forked session
        filepath = self.session_dir / f"{new_session_id}.json"
        import json

        with open(filepath, "w") as f:
            json.dump(forked, f, indent=2)

        logger.info(
            f"Forked session {session_id} at message {message_index} " f"-> {new_session_id}"
        )

        return forked


# Global store
_store: SessionStore | None = None


def get_session_store() -> SessionStore:
    """Get the global session store."""
    global _store
    if _store is None:
        _store = SessionStore()
    return _store
