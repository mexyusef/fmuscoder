"""Custom commands system for FmusCoder.

Commands are markdown files stored in:
- ~/.fmuscoder/commands/ (global)
- ./.fmuscoder/commands/ (project-local)

Format:
```markdown
---
description: Command description
argument-hint: [optional-args]
allowed-tools: Read, Write, Bash
model: gemini-2.5-flash
---

# Command Template

Your prompt here with $ARGUMENTS placeholder.
Can also use $1, $2, etc for positional args.
```
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import structlog

logger = structlog.get_logger()


@dataclass
class CustomCommand:
    """A custom command loaded from a markdown file."""
    name: str
    template: str
    description: str = ""
    argument_hint: str = ""
    allowed_tools: list[str] = field(default_factory=list)
    model: Optional[str] = None
    source: str = ""  # File path where command was loaded from
    
    def render(self, arguments: str = "") -> str:
        """Render the command template with arguments."""
        result = self.template
        
        # Replace $ARGUMENTS with the provided arguments
        result = result.replace("$ARGUMENTS", arguments)
        
        # Replace positional arguments $1, $2, etc.
        if arguments:
            parts = arguments.split()
            for i, part in enumerate(parts, 1):
                result = result.replace(f"${i}", part)
        
        return result
    
    def get_hints(self) -> list[str]:
        """Get argument hints for this command."""
        hints = []
        
        # Find numbered arguments
        numbered = re.findall(r'\$(\d+)', self.template)
        if numbered:
            for n in sorted(set(numbered), key=int):
                hints.append(f"${n}")
        
        # Check for $ARGUMENTS
        if "$ARGUMENTS" in self.template:
            hints.append("$ARGUMENTS")
        
        return hints


class CustomCommandRegistry:
    """Registry for custom commands."""
    
    def __init__(self):
        self._commands: dict[str, CustomCommand] = {}
        self._loaded = False
    
    def _get_command_dirs(self) -> list[Path]:
        """Get directories to search for commands."""
        dirs = []
        
        # Global commands directory - always check this one
        global_dirs = [
            Path.home() / ".fmuscoder" / "commands",
            Path.home() / ".fmuscoder" / "command",
        ]
        dirs.extend(global_dirs)  # Add even if doesn't exist, will be skipped later
        
        # Project-local commands directory
        local_dirs = [
            Path.cwd() / ".fmuscoder" / "commands",
            Path.cwd() / ".fmuscoder" / "command",
        ]
        for local_dir in local_dirs:
            if local_dir not in dirs:
                dirs.append(local_dir)
        
        return dirs
    
    def _parse_frontmatter(self, content: str) -> tuple[dict, str]:
        """Parse YAML frontmatter from markdown content."""
        frontmatter = {}
        
        # Check for frontmatter
        if not content.startswith("---"):
            return frontmatter, content
        
        # Find the closing ---
        parts = content.split("---", 2)
        if len(parts) < 3:
            return frontmatter, content
        
        fm_text = parts[1].strip()
        body = parts[2].strip()
        
        # Parse simple YAML key-value pairs
        for line in fm_text.split("\n"):
            if ":" in line:
                key, value = line.split(":", 1)
                key = key.strip()
                value = value.strip()
                
                # Remove quotes if present
                if value.startswith('"') and value.endswith('"'):
                    value = value[1:-1]
                elif value.startswith("'") and value.endswith("'"):
                    value = value[1:-1]
                
                frontmatter[key] = value
        
        return frontmatter, body
    
    def _load_command(self, filepath: Path, base_dir: Path) -> Optional[CustomCommand]:
        """Load a command from a markdown file."""
        try:
            content = filepath.read_text(encoding="utf-8")
            frontmatter, template = self._parse_frontmatter(content)
            
            # Get command name from relative path
            rel_path = filepath.relative_to(base_dir)
            name = str(rel_path.with_suffix("")).replace("\\", "/").replace("/", ":")
            
            # If it's a simple filename (no nested dirs), just use the filename
            if ":" not in name or name.count(":") == 0:
                name = filepath.stem
            
            # Parse allowed tools
            allowed_tools = []
            if "allowed-tools" in frontmatter:
                tools_str = frontmatter["allowed-tools"]
                allowed_tools = [t.strip() for t in tools_str.split(",")]
            
            return CustomCommand(
                name=name,
                template=template,
                description=frontmatter.get("description", ""),
                argument_hint=frontmatter.get("argument-hint", ""),
                allowed_tools=allowed_tools,
                model=frontmatter.get("model"),
                source=str(filepath),
            )
        except Exception as e:
            logger.error(f"Failed to load command from {filepath}: {e}")
            return None
    
    def load(self, force: bool = False) -> None:
        """Load all custom commands."""
        if self._loaded and not force:
            return
        
        self._commands.clear()
        
        for cmd_dir in self._get_command_dirs():
            # Skip if directory doesn't exist
            if not cmd_dir.exists():
                continue
            # Recursively find all .md files
            for filepath in cmd_dir.rglob("*.md"):
                command = self._load_command(filepath, cmd_dir)
                if command:
                    self._commands[command.name] = command
                    logger.debug(f"Loaded command: {command.name}")
        
        self._loaded = True
        logger.info(f"Loaded {len(self._commands)} custom commands")
    
    def get(self, name: str) -> Optional[CustomCommand]:
        """Get a command by name."""
        if not self._loaded:
            self.load()
        return self._commands.get(name)
    
    def list(self) -> list[CustomCommand]:
        """List all available commands."""
        if not self._loaded:
            self.load()
        return list(self._commands.values())
    
    def has(self, name: str) -> bool:
        """Check if a command exists."""
        if not self._loaded:
            self.load()
        return name in self._commands


# Global registry instance
_registry: Optional[CustomCommandRegistry] = None


def get_custom_command_registry() -> CustomCommandRegistry:
    """Get the global custom command registry."""
    global _registry
    if _registry is None:
        _registry = CustomCommandRegistry()
    return _registry
