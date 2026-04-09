"""Git snapshot system - automatic file tracking for safety.

This module implements automatic git-based file tracking similar to OpenCode:
- Creates a hidden git repo in .snapshots/
- Tracks all file changes automatically
- Allows reverting to any point in time
- Provides diff between snapshots

Usage:
    from fmuscoder.snapshot import SnapshotManager

    snapshot = SnapshotManager()

    # Create initial snapshot
    snapshot.init()

    # Take a snapshot after changes
    hash = snapshot.create("After refactoring auth")

    # Get diff between snapshots
    diff = snapshot.diff(hash1, hash2)

    # Restore to a snapshot
    snapshot.restore(hash)
"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any

import structlog

logger = structlog.get_logger()


class SnapshotError(Exception):
    """Error during snapshot operation."""

    pass


class SnapshotManager:
    """Manages git-based snapshots for file tracking.

    This creates a hidden git repository in .snapshots/ that tracks
    all changes to the workspace, providing a safety net and
    allowing users to revert to previous states.

    Attributes:
        workspace_dir: The workspace directory being tracked
        snapshot_dir: The hidden git repository directory (.snapshots/)
        git_dir: Path to the git directory
    """

    def __init__(self, workspace_dir: str | Path | None = None):
        """Initialize the snapshot manager.

        Args:
            workspace_dir: The workspace directory to track (default: cwd)
        """
        self.workspace_dir = Path(workspace_dir or os.getcwd()).resolve()
        self.snapshot_dir = self.workspace_dir / ".snapshots"
        self.git_dir = self.snapshot_dir / ".git"

    def init(self) -> bool:
        """Initialize the snapshot repository.

        Creates a hidden git repository in .snapshots/ directory.

        Returns:
            True if initialized (or already exists), False on error
        """
        try:
            if self.git_dir.exists():
                logger.debug("Snapshot repository already initialized")
                return True

            # Create snapshot directory
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)

            # Initialize git repo
            result = subprocess.run(
                ["git", "init", "--bare"],
                cwd=self.snapshot_dir,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                logger.error(f"Failed to init snapshot repo: {result.stderr}")
                return False

            # Configure git
            subprocess.run(
                ["git", "config", "user.email", "snapshot@system.local"],
                cwd=self.snapshot_dir,
                capture_output=True,
            )
            subprocess.run(
                ["git", "config", "user.name", "Snapshot System"],
                cwd=self.snapshot_dir,
                capture_output=True,
            )

            logger.info(f"Initialized snapshot repository at {self.snapshot_dir}")
            return True

        except Exception as e:
            logger.error(f"Error initializing snapshot: {e}")
            return False

    def create(self, message: str | None = None) -> str | None:
        """Create a new snapshot.

        Args:
            message: Optional commit message describing the snapshot

        Returns:
            The snapshot hash (commit hash) or None on error
        """
        try:
            if not self.git_dir.exists():
                if not self.init():
                    return None

            # Generate commit message
            if not message:
                message = f"Snapshot at {datetime.now().isoformat()}"

            # Add all files from workspace
            # We use git worktree or add files directly
            env = os.environ.copy()
            env["GIT_DIR"] = str(self.git_dir)
            env["GIT_WORK_TREE"] = str(self.workspace_dir)

            # Add all files
            result = subprocess.run(
                ["git", "add", "-A"],
                cwd=self.workspace_dir,
                env=env,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0 and "nothing added" not in result.stderr.lower():
                logger.warning(f"Git add warning: {result.stderr}")

            # Commit
            result = subprocess.run(
                ["git", "commit", "-m", message, "--allow-empty"],
                cwd=self.workspace_dir,
                env=env,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                # Check if nothing to commit
                if "nothing to commit" in result.stdout.lower():
                    # Get current HEAD
                    result = subprocess.run(
                        ["git", "rev-parse", "HEAD"],
                        cwd=self.workspace_dir,
                        env=env,
                        capture_output=True,
                        text=True,
                    )
                    if result.returncode == 0:
                        return result.stdout.strip()
                logger.error(f"Failed to create snapshot: {result.stderr}")
                return None

            # Get the commit hash
            result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=self.workspace_dir,
                env=env,
                capture_output=True,
                text=True,
            )

            if result.returncode == 0:
                commit_hash = result.stdout.strip()
                logger.debug(f"Created snapshot {commit_hash[:8]}: {message}")
                return commit_hash

            return None

        except Exception as e:
            logger.error(f"Error creating snapshot: {e}")
            return None

    def list(self, max_count: int = 20) -> list[dict[str, Any]]:
        """List recent snapshots.

        Args:
            max_count: Maximum number of snapshots to return

        Returns:
            List of snapshot info dicts with hash, message, date
        """
        try:
            if not self.git_dir.exists():
                return []

            env = os.environ.copy()
            env["GIT_DIR"] = str(self.git_dir)
            env["GIT_WORK_TREE"] = str(self.workspace_dir)

            result = subprocess.run(
                ["git", "log", f"-{max_count}", "--pretty=format:%H|%s|%ci"],
                cwd=self.workspace_dir,
                env=env,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                return []

            snapshots = []
            for line in result.stdout.strip().split("\n"):
                if "|" in line:
                    parts = line.split("|", 2)
                    if len(parts) >= 3:
                        snapshots.append(
                            {
                                "hash": parts[0],
                                "short_hash": parts[0][:8],
                                "message": parts[1],
                                "date": parts[2],
                            }
                        )

            return snapshots

        except Exception as e:
            logger.error(f"Error listing snapshots: {e}")
            return []

    def diff(self, from_hash: str, to_hash: str | None = None) -> str:
        """Get diff between two snapshots.

        Args:
            from_hash: The earlier snapshot hash
            to_hash: The later snapshot hash (default: current state)

        Returns:
            Unified diff as string
        """
        try:
            if not self.git_dir.exists():
                return "No snapshots available"

            env = os.environ.copy()
            env["GIT_DIR"] = str(self.git_dir)
            env["GIT_WORK_TREE"] = str(self.workspace_dir)

            cmd = ["git", "diff", from_hash]
            if to_hash:
                cmd.append(to_hash)

            result = subprocess.run(
                cmd,
                cwd=self.workspace_dir,
                env=env,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                return f"Error getting diff: {result.stderr}"

            return result.stdout or "No changes"

        except Exception as e:
            logger.error(f"Error getting diff: {e}")
            return f"Error: {e}"

    def restore(self, hash: str) -> bool:
        """Restore workspace to a snapshot.

        WARNING: This will discard any uncommitted changes!

        Args:
            hash: The snapshot hash to restore to

        Returns:
            True if successful, False otherwise
        """
        try:
            if not self.git_dir.exists():
                logger.error("Snapshot repository not initialized")
                return False

            env = os.environ.copy()
            env["GIT_DIR"] = str(self.git_dir)
            env["GIT_WORK_TREE"] = str(self.workspace_dir)

            # First, stash any current changes
            subprocess.run(
                ["git", "stash", "push", "-m", "Auto-stash before restore"],
                cwd=self.workspace_dir,
                env=env,
                capture_output=True,
            )

            # Restore to snapshot
            result = subprocess.run(
                ["git", "checkout", hash, "."],
                cwd=self.workspace_dir,
                env=env,
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                logger.error(f"Failed to restore: {result.stderr}")
                return False

            logger.info(f"Restored to snapshot {hash[:8]}")
            return True

        except Exception as e:
            logger.error(f"Error restoring snapshot: {e}")
            return False

    def cleanup(self, max_age_days: int = 7) -> int:
        """Clean up old snapshots to save space.

        Uses git gc to compress the repository.

        Args:
            max_age_days: Not currently used (git handles this)

        Returns:
            0 (for compatibility)
        """
        try:
            if not self.git_dir.exists():
                return 0

            env = os.environ.copy()
            env["GIT_DIR"] = str(self.git_dir)

            # Run git gc
            subprocess.run(
                ["git", "gc", "--aggressive", "--prune=now"],
                cwd=self.snapshot_dir,
                env=env,
                capture_output=True,
            )

            logger.debug("Snapshot repository cleaned up")
            return 0

        except Exception as e:
            logger.error(f"Error cleaning up snapshots: {e}")
            return 0


# Global instance
_snapshot_manager: SnapshotManager | None = None


def get_snapshot_manager(workspace_dir: str | Path | None = None) -> SnapshotManager:
    """Get the global snapshot manager instance."""
    global _snapshot_manager
    if _snapshot_manager is None:
        _snapshot_manager = SnapshotManager(workspace_dir)
    return _snapshot_manager
