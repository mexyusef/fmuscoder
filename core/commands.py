"""Command palette system for FmusCoder.

Provides a Ctrl+P style command palette for quick access to actions.
"""

from __future__ import annotations

import functools
from dataclasses import dataclass
from typing import Callable

from prompt_toolkit import HTML
from prompt_toolkit.completion import Completer, Completion
from prompt_toolkit.shortcuts import radiolist_dialog


@dataclass
class Command:
    """A command in the palette."""

    id: str
    title: str
    description: str
    shortcut: str | None = None
    category: str = "General"
    action: Callable[[], None] | None = None
    condition: Callable[[], bool] | None = None


class CommandPalette:
    """Command palette for quick actions.

    Similar to VS Code/KiloCode's Ctrl+P command palette.
    """

    def __init__(self) -> None:
        """Initialize the command palette."""
        self._commands: dict[str, Command] = {}
        self._categories: set[str] = set()

    def register(
        self,
        id: str,
        title: str,
        description: str = "",
        shortcut: str | None = None,
        category: str = "General",
        condition: Callable[[], bool] | None = None,
    ) -> Callable:
        """Register a command.

        Can be used as a decorator:
            @palette.register("save", "Save File", shortcut="Ctrl+S")
            def save():
                ...

        Args:
            id: Unique command identifier
            title: Display title
            description: Display description
            shortcut: Keyboard shortcut
            category: Command category
            condition: Function that returns True if command should be shown

        Returns:
            Decorator function
        """

        def decorator(func: Callable) -> Callable:
            cmd = Command(
                id=id,
                title=title,
                description=description,
                shortcut=shortcut,
                category=category,
                action=func,
                condition=condition,
            )
            self._commands[id] = cmd
            self._categories.add(category)
            return func

        return decorator

    def add_command(self, command: Command) -> None:
        """Add a command directly."""
        self._commands[command.id] = command
        self._categories.add(command.category)

    def get_command(self, id: str) -> Command | None:
        """Get a command by ID."""
        return self._commands.get(id)

    def get_visible_commands(self) -> list[Command]:
        """Get all commands that should be visible."""
        return [cmd for cmd in self._commands.values() if cmd.condition is None or cmd.condition()]

    def get_commands_by_category(self, category: str) -> list[Command]:
        """Get commands in a category."""
        return [
            cmd
            for cmd in self._commands.values()
            if cmd.category == category and (cmd.condition is None or cmd.condition())
        ]

    def execute(self, id: str) -> bool:
        """Execute a command by ID.

        Args:
            id: Command ID

        Returns:
            True if command was executed, False if not found
        """
        cmd = self._commands.get(id)
        if cmd and cmd.action:
            cmd.action()
            return True
        return False

    def show_dialog(self, title: str = "Command Palette") -> str | None:
        """Show the command palette dialog.

        Returns:
            Selected command ID or None if cancelled
        """
        import asyncio

        try:
            loop = asyncio.get_running_loop()
            # We're in an async context, this won't work with .run()
            # Return None and let the caller use show_dialog_async
            return None
        except RuntimeError:
            # No loop running, we can use .run()
            pass

        commands = self.get_visible_commands()

        if not commands:
            return None

        # Sort by category then title
        commands.sort(key=lambda c: (c.category, c.title))

        # Create choices
        choices = []
        current_category = None

        for cmd in commands:
            # Add category header
            if cmd.category != current_category:
                current_category = cmd.category

            display = f"{cmd.title}"
            if cmd.shortcut:
                display += f" ({cmd.shortcut})"
            if cmd.description:
                display += f" - {cmd.description}"

            choices.append((cmd.id, display))

        # Show dialog
        result = radiolist_dialog(
            title=title,
            text="Select a command:",
            values=choices,
        ).run()

        if result:
            self.execute(result)

        return result

    async def show_dialog_async(self, title: str = "Command Palette") -> str | None:
        """Show the command palette dialog (async version).

        Use this when already inside an async context.

        Returns:
            Selected command ID or None if cancelled
        """
        commands = self.get_visible_commands()

        if not commands:
            return None

        # Sort by category then title
        commands.sort(key=lambda c: (c.category, c.title))

        # Create choices
        choices = []
        current_category = None

        for cmd in commands:
            # Add category header
            if cmd.category != current_category:
                current_category = cmd.category

            display = f"{cmd.title}"
            if cmd.shortcut:
                display += f" ({cmd.shortcut})"
            if cmd.description:
                display += f" - {cmd.description}"

            choices.append((cmd.id, display))

        # Show dialog using run_async
        result = await radiolist_dialog(
            title=title,
            text="Select a command:",
            values=choices,
        ).run_async()

        if result:
            self.execute(result)

        return result


class CommandCompleter(Completer):
    """Completer for command palette."""

    def __init__(self, palette: CommandPalette) -> None:
        """Initialize with a command palette."""
        self.palette = palette

    def get_completions(self, document, complete_event):
        """Get completions for the current input."""
        text = document.text.lower()

        for cmd in self.palette.get_visible_commands():
            # Match against title, description, or ID
            match_text = f"{cmd.title} {cmd.description} {cmd.id}".lower()

            if text in match_text:
                display = cmd.title
                if cmd.shortcut:
                    display += f" [{cmd.shortcut}]"

                yield Completion(
                    cmd.id,
                    start_position=-len(document.text),
                    display=display,
                    display_meta=cmd.description or cmd.category,
                )


# Global palette instance
_palette: CommandPalette | None = None


def get_palette() -> CommandPalette:
    """Get the global command palette."""
    global _palette
    if _palette is None:
        _palette = CommandPalette()
    return _palette


def register_command(
    id: str,
    title: str,
    description: str = "",
    shortcut: str | None = None,
    category: str = "General",
    condition: Callable[[], bool] | None = None,
) -> Callable:
    """Register a command in the global palette.

    Usage:
        @register_command("save", "Save File", shortcut="Ctrl+S")
        def save():
            print("Saving...")
    """
    return get_palette().register(id, title, description, shortcut, category, condition)
