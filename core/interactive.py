"""Improved interactive chat UI with slash commands and tab completion.

Based on Aider's approach - simple prompt with slash commands.
Supports image attachments for vision models (Ctrl+M to paste, Ctrl+N to remove).
"""

from __future__ import annotations

from prompt_toolkit.completion import Completer, Completion, PathCompleter
from prompt_toolkit.key_binding import KeyBindings
from prompt_toolkit.styles import Style
from prompt_toolkit.history import FileHistory
from prompt_toolkit import PromptSession
from rich.console import Console
from rich.panel import Panel
from rich.text import Text
from rich.markdown import Markdown
import platform
import shutil
import subprocess

from fmuscoder.agents.base import Agent, list_subagents
from fmuscoder.agents.loop import AgentLoop
from fmuscoder.core.slash import SlashContext, get_slash_registry
from fmuscoder.core.images import (
    ImageManager,
    ImageAttachment,
    read_image_from_clipboard,
    supports_vision,
)
from fmuscoder.core.history import load_history, save_history
from fmuscoder.core.tui_config import load_tui_config

import structlog

logger = structlog.get_logger()
console = Console()


def _build_style(tui_config: dict) -> Style:
    theme = tui_config.get("theme", {})
    return Style.from_dict(
        {
            "prompt": theme.get("prompt", "ansicyan bold"),
            "rprompt": theme.get("rprompt", "ansigray"),
        }
    )


def _copy_to_clipboard(text: str) -> bool:
    if not text:
        return False
    system = platform.system().lower()
    try:
        if system == "windows":
            subprocess.run(
                ["powershell.exe", "-NoProfile", "-Command", "$input | Set-Clipboard"],
                input=text,
                text=True,
                check=True,
            )
            return True
        if system == "darwin":
            subprocess.run(["pbcopy"], input=text, text=True, check=True)
            return True
        if shutil.which("wl-copy"):
            subprocess.run(["wl-copy"], input=text, text=True, check=True)
            return True
        if shutil.which("xclip"):
            subprocess.run(
                ["xclip", "-selection", "clipboard"], input=text, text=True, check=True
            )
            return True
        if shutil.which("xsel"):
            subprocess.run(
                ["xsel", "--clipboard", "--input"], input=text, text=True, check=True
            )
            return True
    except Exception:
        return False
    return False


class SlashCompleter(Completer):
    """Completer for slash commands."""

    def __init__(self) -> None:
        """Initialize with slash commands."""
        self.registry = get_slash_registry()
        # Pre-load custom commands
        from fmuscoder.core.custom_commands import get_custom_command_registry

        self.custom_registry = get_custom_command_registry()
        self.custom_registry.load(force=True)

    def get_completions(self, document, complete_event):
        """Get completions for slash commands."""
        text = document.text

        # Only complete if starting with /
        if not text.startswith("/"):
            return

        # Get command name (after /)
        cmd_name = text[1:].split()[0] if len(text) > 1 else ""

        # Get built-in commands
        for cmd in self.registry.list_commands():
            if cmd.show_in_help:
                # Match against command name
                if cmd.name.startswith(cmd_name):
                    yield Completion(
                        cmd.name,
                        start_position=-len(cmd_name),
                        display=f"/{cmd.name}",
                        display_meta=cmd.description,
                    )

        # Get custom commands (already loaded in __init__)
        for cmd in self.custom_registry.list():
            if cmd.name.startswith(cmd_name):
                yield Completion(
                    cmd.name,
                    start_position=-len(cmd_name),
                    display=f"/{cmd.name}",
                    display_meta=cmd.description or "Custom command",
                )


class UnifiedCompleter(Completer):
    """Completer for slash commands, agents, and file paths."""

    def __init__(self, working_dir: str) -> None:
        self.slash = SlashCompleter()
        self.working_dir = working_dir
        self.path = PathCompleter(get_paths=lambda: [working_dir], expanduser=True)

    def get_completions(self, document, complete_event):
        text = document.text_before_cursor

        if text.startswith("/"):
            yield from self.slash.get_completions(document, complete_event)
            return

        word = document.get_word_before_cursor()
        if word.startswith("@"):
            prefix = word[1:]
            for agent in list_subagents(working_dir=self.working_dir):
                if agent.name.startswith(prefix):
                    yield Completion(
                        "@" + agent.name,
                        start_position=-len(word),
                        display="@" + agent.name,
                        display_meta=agent.description,
                    )
            return

        looks_like_path = any(
            word.startswith(prefix) for prefix in ("./", "../", "~", "/")
        ) or "/" in word or "\\" in word
        if looks_like_path:
            yield from self.path.get_completions(document, complete_event)


class InteractiveChat:
    """Interactive chat with slash commands.

    Similar to Aider - uses prompt_toolkit with slash commands.
    No command palette (that's the TUI approach), just commands.

    Supports image attachments for vision models:
    - F5: Paste image from clipboard
    - F6: Remove last image
    """

    def __init__(
        self,
        agent: Agent,
        session_id: str,
        working_dir: str,
    ) -> None:
        """Initialize interactive chat.

        Args:
            agent: The agent to chat with
            session_id: Session identifier
            working_dir: Working directory
        """
        self.agent = agent
        self.session_id = session_id
        self.working_dir = working_dir
        self.loop: AgentLoop | None = None
        self.slash_ctx: SlashContext | None = None
        self.running = True
        self.tui_config = load_tui_config()
        self.last_response = ""

        # Image attachment manager
        self.image_manager = ImageManager()

        # Create agent loop
        self._create_loop()

        # Setup key bindings
        self.kb = KeyBindings()
        self._setup_keybindings()

        # Create history file for this directory
        from pathlib import Path

        history_dir = Path.home() / ".fmuscoder" / "history"
        history_dir.mkdir(parents=True, exist_ok=True)

        # Safe filename from working directory
        safe_name = "".join(c if c.isalnum() else "_" for c in self.working_dir)[-50:]
        history_file = history_dir / f"{safe_name}.txt"

        # Create prompt session with completer and history
        self.session = PromptSession(
            key_bindings=self.kb,
            style=_build_style(self.tui_config),
            multiline=False,
            wrap_lines=True,
            completer=UnifiedCompleter(self.working_dir),
            complete_while_typing=True,
            history=FileHistory(str(history_file)),
        )

    def _create_loop(self) -> None:
        """Create the agent loop."""
        self.loop = self.agent.create_loop(
            session_id=self.session_id,
            working_dir=self.working_dir,
            interactive=True,
        )

        # Create slash context
        self.slash_ctx = SlashContext(
            agent_loop=self.loop,
            agent=self.agent,
            working_dir=self.working_dir,
        )

    def _setup_keybindings(self) -> None:
        """Setup keyboard shortcuts."""
        keybinds = self.tui_config.get("keybinds", {})
        cancel_key = keybinds.get("cancel", "c-c")
        exit_key = keybinds.get("exit", "c-d")
        clear_key = keybinds.get("clear", "c-l")
        paste_key = keybinds.get("paste_image", "f5")
        remove_key = keybinds.get("remove_image", "f6")
        copy_key = keybinds.get("copy_response", "f7")

        # Ctrl+C to cancel
        @self.kb.add(cancel_key)
        def _(event):
            """Cancel current operation."""
            event.app.exit(result="__CANCEL__")

        # Ctrl+D to exit
        @self.kb.add(exit_key)
        def _(event):
            """Exit."""
            event.app.exit(result="__EXIT__")

        # Ctrl+L to clear screen
        @self.kb.add(clear_key)
        def _(event):
            """Clear screen."""
            console.clear()
            self._print_header()

        # F5 to paste image from clipboard
        @self.kb.add(paste_key)
        def _(event):
            """Paste image from clipboard."""
            self._paste_image()

        # F6 to remove last image
        @self.kb.add(remove_key)
        def _(event):
            """Remove last image."""
            self._remove_last_image()

        # F7 to copy last response
        @self.kb.add(copy_key)
        def _(event):
            """Copy last response to clipboard."""
            self._copy_last_response()

    def _copy_last_response(self) -> None:
        """Copy the last assistant response to clipboard."""
        if not self.last_response.strip():
            console.print("[yellow]No response to copy.[/yellow]")
            return
        if _copy_to_clipboard(self.last_response):
            console.print("[green]✓ Copied last response to clipboard[/green]")
        else:
            console.print("[red]Clipboard copy failed.[/red]")

    def _paste_image(self) -> None:
        """Paste an image from clipboard."""
        from fmuscoder.config.loader import get_config

        config = get_config()

        # Check if current model supports vision
        if not supports_vision(config.model):
            console.print(
                f"[yellow]⚠ Model '{config.model}' does not support images. "
                f"Switch to a vision model like gemini-2.5-flash or gpt-4o.[/yellow]"
            )
            return

        # Read image from clipboard
        image = read_image_from_clipboard()

        if image is None:
            console.print(
                "[yellow]No image found in clipboard. "
                "Copy an image first (not a file path).[/yellow]"
            )
            return

        # Add to image manager
        if self.image_manager.add(image):
            console.print(
                f"[green]📷 Image attached! ({self.image_manager.count()} image(s) ready)[/green]"
            )
            self._update_prompt_indicator()
        else:
            console.print(
                f"[red]Failed to attach image. "
                f"Max {self.image_manager.max_images} images, "
                f"max size {self.image_manager.max_size_mb}MB.[/red]"
            )

    def _remove_last_image(self) -> None:
        """Remove the last attached image."""
        removed = self.image_manager.remove_last()

        if removed:
            console.print(
                f"[green]📷 Removed image. ({self.image_manager.count()} image(s) remaining)[/green]"
            )
            self._update_prompt_indicator()
        else:
            console.print("[yellow]No images to remove.[/yellow]")

    def _update_prompt_indicator(self) -> None:
        """Update the prompt with image indicator."""
        indicator = self.image_manager.get_indicator()
        if indicator:
            console.print(
                f"[dim]Images attached: {self.image_manager.get_detailed_indicator()}[/dim]"
            )

    def _get_rprompt(self) -> str:
        """Get right prompt with image indicator."""
        parts = ["Tab: Complete", "/help: Commands"]

        if self.image_manager.count() > 0:
            parts.insert(0, self.image_manager.get_indicator())

        return " • ".join(parts)

    def _get_bottom_toolbar(self) -> str:
        """Get bottom toolbar text."""
        return self._get_rprompt()

    def _print_header(self) -> None:
        """Print the chat header."""
        from fmuscoder.config.loader import get_config

        config = get_config()

        # Check if model supports vision
        vision_support = supports_vision(config.model)
        vision_indicator = " 👁️" if vision_support else ""

        header_text = Text()
        header_text.append("FmusCoder ", style="bold blue")
        header_text.append(f"Session: {self.session_id}  ", style="dim")
        header_text.append(f"Agent: ", style="dim")
        header_text.append(f"{self.agent.config.name}  ", style="green")
        header_text.append(f"Provider: ", style="dim")
        header_text.append(f"{config.provider}  ", style="magenta")
        header_text.append(f"Model: ", style="dim")
        header_text.append(f"{config.model}{vision_indicator}", style="cyan")

        console.print(Panel(header_text, border_style="blue"))
        console.print()

        # Show help text with vision-specific hints
        help_parts = ["Type /help for commands", "Tab to complete", "Ctrl+D to exit", "F7 copy response"]
        if vision_support:
            help_parts.append("F5 paste image")
            help_parts.append("F6 remove image")
        console.print(f"[dim]{' • '.join(help_parts)}[/dim]")
        console.print()

    def _get_prompt(self) -> list:
        """Get the prompt text."""
        return [
            ("class:prompt", "You "),
            ("class:prompt", "❯ "),
        ]

    async def run(self) -> None:
        """Run the interactive chat."""
        self._print_header()

        while self.running:
            try:
                # Get user input
                user_input = await self.session.prompt_async(
                    self._get_prompt(),
                    bottom_toolbar=self._get_bottom_toolbar,
                )

                # Handle special results
                if user_input == "__CANCEL__":
                    console.print("[yellow]Cancelled.[/yellow]")
                    continue

                if user_input == "__EXIT__":
                    break

                # Skip empty input only if no images attached
                if not user_input.strip() and self.image_manager.is_empty():
                    continue

                # Handle slash commands
                if user_input.startswith("/"):
                    result = get_slash_registry().execute(user_input, self.slash_ctx)
                    if result:
                        console.print(f"[yellow]{result}[/yellow]")
                    # Check if the loop was updated by the command (e.g., /provider, /model)
                    if self.slash_ctx and self.slash_ctx.agent_loop is not self.loop:
                        self.loop = self.slash_ctx.agent_loop
                    continue

                # Process normal message
                await self._process_message(user_input)

            except KeyboardInterrupt:
                console.print(
                    "\n[yellow]Interrupted. Type 'exit' or press Ctrl+D to quit.[/yellow]"
                )
            except EOFError:
                break
            except Exception as e:
                logger.error(f"Error in chat: {e}", exc_info=True)
                console.print(f"[red]Error: {e}[/red]")

        console.print("\n[green]Goodbye![/green]")

    async def _process_message(self, message: str) -> None:
        """Process a user message."""
        from fmuscoder.config.loader import get_config

        config = get_config()

        # Check if we have images
        has_images = not self.image_manager.is_empty()

        # Build message content
        # Allow empty message if images are attached
        if has_images:
            if supports_vision(config.model):
                # Build multimodal content
                content = []
                if message.strip():
                    content.append({"type": "text", "text": message})
                image_content = self.image_manager.to_message_content(config.provider)
                content.extend(image_content)

                # Show image indicator in user panel
                image_indicator = self.image_manager.get_detailed_indicator()
                if message.strip():
                    panel_content = f"{message}\n\n[dim]{image_indicator}[/dim]"
                else:
                    panel_content = f"[dim]{image_indicator}[/dim]"
            else:
                # Model doesn't support images - warn and clear
                console.print(
                    f"[yellow]⚠ Model '{config.model}' doesn't support images. "
                    f"Images will not be sent. Use /model to switch to a vision model.[/yellow]"
                )
                panel_content = message
                content = message
                self.image_manager.clear()
        else:
            # No images - just text
            content = message
            panel_content = message

        # If there's no content at all, skip
        if not content:
            return

        # Print user message
        console.print()
        console.print(
            Panel(
                panel_content,
                title="[bold blue]You[/bold blue]",
                border_style="blue",
                title_align="left",
            )
        )

        # Get assistant response
        console.print()
        console.print("[bold green]Thinking...[/bold green]")
        response_text = ""
        try:
            async for chunk in self.loop.stream(content):
                response_text += chunk
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            return

        # Clear images after sending
        self.image_manager.clear()

        # Print response
        if response_text.strip():
            self.last_response = response_text
            # Render markdown
            md = Markdown(response_text)
            console.print(md)
        else:
            console.print("[yellow]No response received.[/yellow]")

        console.print()
