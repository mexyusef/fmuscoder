"""Slash commands system for FmusCoder.

Allows users to type /command for quick actions.
Similar to KiloCode's slash command system.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Callable

from rich.console import Console
from rich.panel import Panel
from rich.text import Text

from fmuscoder.config.loader import get_config, reload_config
from fmuscoder.core.custom_commands import get_custom_command_registry

try:
    from fmuscoder.core.gsd.commands import handle_gsd_command, is_gsd_command

    HAS_GSD = True
except ImportError:
    HAS_GSD = False
    handle_gsd_command = None
    is_gsd_command = None

if TYPE_CHECKING:
    from fmuscoder.agents.base import Agent, create_agent, get_agent, list_agents
    from fmuscoder.agents.loop import AgentLoop

console = Console()


@dataclass
class SlashCommand:
    """A slash command."""

    name: str
    description: str
    handler: Callable[[str, "SlashContext"], str | None]
    show_in_help: bool = True


@dataclass
class SlashContext:
    """Context for slash command execution."""

    agent_loop: "AgentLoop | None" = None
    agent: "Agent | None" = None
    working_dir: str = ""
    messages: list | None = None

    def __post_init__(self):
        if self.messages is None:
            self.messages = []


class SlashCommandRegistry:
    """Registry for slash commands."""

    def __init__(self) -> None:
        """Initialize the registry."""
        self._commands: dict[str, SlashCommand] = {}
        self._register_defaults()

    def register(
        self,
        name: str,
        description: str,
        handler: Callable[[str, SlashContext], str | None],
        show_in_help: bool = True,
    ) -> None:
        """Register a slash command.

        Args:
            name: Command name (without the /)
            description: Command description
            handler: Function that handles the command
            show_in_help: Whether to show in help
        """
        cmd = SlashCommand(
            name=name,
            description=description,
            handler=handler,
            show_in_help=show_in_help,
        )
        self._commands[name] = cmd

    def get(self, name: str) -> SlashCommand | None:
        """Get a command by name."""
        return self._commands.get(name)

    def list_commands(self) -> list[SlashCommand]:
        """List all registered commands."""
        return list(self._commands.values())

    def execute(self, input_text: str, ctx: SlashContext) -> str | None:
        """Execute a slash command from input text.

        Args:
            input_text: The full input (e.g., "/help something")
            ctx: Slash context

        Returns:
            Result message or None
        """
        if not input_text.startswith("/"):
            return None

        # Parse command
        parts = input_text[1:].split(maxsplit=1)
        name = parts[0]
        args = parts[1] if len(parts) > 1 else ""

        # Check GSD commands first
        if HAS_GSD and is_gsd_command(f"/{name}"):
            return handle_gsd_command(input_text, ctx.working_dir)

        # Check built-in commands first
        cmd = self._commands.get(name)
        if cmd:
            return cmd.handler(args, ctx)

        # Check custom commands
        custom_registry = get_custom_command_registry()
        custom_cmd = custom_registry.get(name)
        if custom_cmd:
            return self._execute_custom_command(custom_cmd, args, ctx)

        return f"Unknown command: /{name}. Type /help for available commands."

    def _execute_custom_command(self, cmd, args: str, ctx: SlashContext) -> str | None:
        """Execute a custom command."""
        # Render the template
        prompt = cmd.render(args)

        # If model is specified, switch to it
        if cmd.model and ctx.agent:
            ctx.agent.config.model = cmd.model

        # Send the prompt to the agent
        if ctx.agent_loop:
            console.print(f"[cyan]Executing custom command: {cmd.name}[/cyan]")
            if cmd.description:
                console.print(f"[dim]{cmd.description}[/dim]")
            console.print()

            # Process the prompt through the agent
            import asyncio

            asyncio.create_task(self._process_custom_prompt(prompt, ctx))
        else:
            console.print(f"[red]No agent loop available[/red]")

        return None

    async def _process_custom_prompt(self, prompt: str, ctx: SlashContext) -> None:
        """Process a custom command prompt through the agent."""
        try:
            response_text = ""
            async for chunk in ctx.agent_loop.stream(prompt):
                response_text += chunk

            if response_text.strip():
                console.print(
                    Panel(
                        response_text,
                        title="[bold green]Response[/bold green]",
                        border_style="green",
                        title_align="left",
                    )
                )
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")

    def _register_defaults(self) -> None:
        """Register default slash commands."""
        self.register("help", "Show available commands", self._cmd_help)
        self.register("clear", "Clear conversation history", self._cmd_clear)
        self.register("cd", "Change working directory (e.g., /cd C:/hapus)", self._cmd_cd)
        self.register("model", "Switch model (e.g., /model gpt-4o)", self._cmd_model)
        self.register("provider", "Switch provider (e.g., /provider groq)", self._cmd_provider)
        self.register("agent", "Switch agent (e.g., /agent debug)", self._cmd_agent)
        self.register("config", "Show current configuration", self._cmd_config)
        self.register("reload", "Reload configuration", self._cmd_reload)
        self.register("tools", "List available tools", self._cmd_tools)
        self.register("keys", "Show API key status", self._cmd_keys)
        self.register("debug", "Debug key loading", self._cmd_debug)
        self.register("exit", "Exit the chat", self._cmd_exit, show_in_help=False)
        self.register("quit", "Exit the chat", self._cmd_exit, show_in_help=False)

    def _cmd_help(self, args: str, ctx: SlashContext) -> str | None:
        """Show help for slash commands."""
        commands = [cmd for cmd in self._commands.values() if cmd.show_in_help]

        text = Text()
        text.append("Built-in Commands\n\n", style="bold underline")

        for cmd in sorted(commands, key=lambda c: c.name):
            text.append(f"/{cmd.name}", style="bold cyan")
            text.append(f" - {cmd.description}\n")

        # Show custom commands
        custom_registry = get_custom_command_registry()
        custom_commands = custom_registry.list()

        if custom_commands:
            text.append("\n")
            text.append(f"Custom Commands ({len(custom_commands)})\n\n", style="bold underline")
            for cmd in sorted(custom_commands, key=lambda c: c.name):
                text.append(f"/{cmd.name}", style="bold green")
                if cmd.description:
                    text.append(f" - {cmd.description}\n")
                else:
                    text.append("\n")

        text.append("\n")
        text.append("Special Keys:\n", style="bold underline")
        text.append("Ctrl+C ", style="bold")
        text.append("- Interrupt current operation\n")
        text.append("Ctrl+D ", style="bold")
        text.append("- Exit\n")

        console.print(Panel(text, title="Slash Commands", border_style="blue"))
        return None

    def _cmd_clear(self, args: str, ctx: SlashContext) -> str | None:
        """Clear conversation history."""
        if ctx.agent_loop:
            ctx.agent_loop.clear_history()
            console.print("[yellow]Conversation history cleared.[/yellow]")
        return None

    def _cmd_cd(self, args: str, ctx: SlashContext) -> str | None:
        """Change working directory."""
        if not args:
            console.print(f"[blue]Current directory: {ctx.working_dir}[/blue]")
            console.print("[dim]Usage: /cd <path>[/dim]")
            return None

        try:
            new_path = Path(args).expanduser().resolve()
            if not new_path.exists():
                console.print(f"[red]Directory not found: {args}[/red]")
                return None
            if not new_path.is_dir():
                console.print(f"[red]Path is not a directory: {args}[/red]")
                return None

            # Update context
            ctx.working_dir = str(new_path)

            # Recreate the loop with new working directory
            if ctx.agent:
                ctx.agent_loop = ctx.agent.create_loop(
                    ctx.agent_loop.ctx.session_id if ctx.agent_loop else "",
                    str(new_path),
                )

            console.print(f"[green]Changed directory to: {new_path}[/green]")
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
        return None

    def _cmd_model(self, args: str, ctx: SlashContext) -> str | None:
        """Switch model."""
        if not args:
            config = get_config()
            console.print(f"[blue]Current model: {config.model}[/blue]")
            console.print("[dim]Usage: /model <model-name>[/dim]")
            return None

        # Update both agent config and global config
        if ctx.agent:
            ctx.agent.config.model = args
            # Also update global config for persistence
            from fmuscoder.config.loader import _config

            global_config = get_config()
            global_config.model = args
            console.print(f"[green]Switched to model: {args}[/green]")

            try:
                # Recreate the loop with new model
                ctx.agent_loop = ctx.agent.create_loop(
                    ctx.agent_loop.ctx.session_id if ctx.agent_loop else "",
                    ctx.working_dir,
                )
                # Save to file
                from fmuscoder.config.loader import save_config

                save_config()
            except Exception as e:
                console.print(f"[red]✗ Error saving model: {e}[/red]")
        return None

    def _cmd_agent(self, args: str, ctx: SlashContext) -> str | None:
        """Switch agent."""
        if not args:
            available = ", ".join(a.name for a in list_agents(working_dir=ctx.working_dir))
            console.print(f"[dim]Usage: /agent <name>[/dim]")
            console.print(f"[dim]Available: {available}[/dim]")
            return None
        if not get_agent(args, working_dir=ctx.working_dir):
            console.print(f"[red]Unknown agent: {args}[/red]")
            return None

        new_agent = create_agent(args, working_dir=ctx.working_dir)

        # Update context
        if ctx.agent:
            ctx.agent.config = new_agent.config
            ctx.agent_loop = ctx.agent.create_loop(
                ctx.agent_loop.ctx.session_id if ctx.agent_loop else "",
                ctx.working_dir,
            )
            console.print(f"[green]Switched to agent: {args}[/green]")

        return None

    def _cmd_config(self, args: str, ctx: SlashContext) -> str | None:
        """Show current configuration."""
        config = get_config()

        text = Text()
        text.append("Configuration\n\n", style="bold underline")
        text.append(f"Model: {config.model}\n")
        text.append(f"Provider: {config.provider}\n")
        text.append(f"Temperature: {config.temperature}\n")
        text.append(f"Max Tokens: {config.max_tokens or 'None'}\n")
        text.append(f"Default Agent: {config.default_agent}\n")
        text.append(f"Log Level: {config.log_level}\n")

        console.print(Panel(text, title="Config", border_style="green"))
        return None

    def _cmd_reload(self, args: str, ctx: SlashContext) -> str | None:
        """Reload configuration."""
        reload_config()
        console.print("[green]Configuration reloaded.[/green]")
        return None

    def _cmd_tools(self, args: str, ctx: SlashContext) -> str | None:
        """List available tools."""
        from fmuscoder.tools.registry import get_registry

        registry = get_registry()
        tools = registry.list_tools()

        text = Text()
        text.append(f"Available Tools ({len(tools)})\n\n", style="bold underline")

        for tool in sorted(tools):
            text.append(f"• {tool}\n", style="cyan")

        console.print(Panel(text, title="Tools", border_style="magenta"))
        return None

    def _cmd_provider(self, args: str, ctx: SlashContext) -> str | None:
        """Switch provider with multi-level selection."""
        from fmuscoder.core.key_rotation import get_key_rotator, DEFAULT_KEY_FILES

        config = get_config()
        all_providers = ["openai", "anthropic", "groq", "google", "deepseek", "cerebras", "mistral"]

        if not args:
            # Show current and available providers with key status
            text = Text()
            text.append(f"Current provider: ", style="bold")
            text.append(f"{config.provider}\n\n", style="cyan")

            text.append("Available providers:\n", style="bold underline")

            for provider in all_providers:
                # Check if keys are available
                try:
                    rotator = get_key_rotator(provider)
                    key_info = rotator.get_key()
                    if key_info:
                        status = "[green]✓ keys ready[/green]"
                    else:
                        status = "[yellow]⚠ no keys[/yellow]"
                except:
                    status = "[red]✗ error[/red]"

                text.append(f"  {provider:12} ")
                text.append(f"{status}\n")

            text.append("\n[dim]Usage: /provider <name>[/dim]")
            console.print(Panel(text, title="Provider Selection", border_style="blue"))
            return None

        provider = args.lower().strip()

        if provider not in all_providers:
            console.print(f"[red]Unknown provider: {provider}[/red]")
            console.print(f"[dim]Available: {', '.join(all_providers)}[/dim]")
            return None

        # Update both agent config and global config
        if ctx.agent:
            ctx.agent.config.provider = provider
            # Also update global config for persistence
            global_config = get_config()
            global_config.provider = provider

            try:
                # Clear the provider cache to force re-initialization
                from fmuscoder.providers.registry import get_provider_registry

                registry = get_provider_registry()
                if provider in registry._providers:
                    del registry._providers[provider]

                # Try to get a key for the new provider
                rotator = get_key_rotator(provider)
                key_info = rotator.get_key()

                if key_info:
                    console.print(f"[green]✓ Switched to {provider}[/green]")
                    console.print(f"[dim]  Using key: {key_info.name} ({key_info.uses} uses)[/dim]")
                else:
                    # Check if key file exists
                    key_file = DEFAULT_KEY_FILES.get(
                        provider, f"~/{provider.upper()}_API_KEYS.json"
                    )
                    expanded_path = Path(key_file).expanduser()

                    console.print(f"[yellow]⚠ Switched to {provider}[/yellow]")
                    console.print(f"[yellow]  No API keys found![/yellow]")
                    console.print(f"[dim]  Create file: {expanded_path}[/dim]")

                # Recreate the loop with new provider
                ctx.agent_loop = ctx.agent.create_loop(
                    ctx.agent_loop.ctx.session_id if ctx.agent_loop else "",
                    ctx.working_dir,
                )

                # Save to file
                from fmuscoder.config.loader import save_config

                save_config()

            except Exception as e:
                console.print(f"[red]✗ Error: {e}[/red]")
                return None

        return None

    def _cmd_keys(self, args: str, ctx: SlashContext) -> str | None:
        """Show API key status."""
        from fmuscoder.core.key_rotation import get_all_provider_status

        status = get_all_provider_status()

        if not status:
            console.print("[yellow]No API keys found.[/yellow]")
            console.print("[dim]Keys are loaded from ~/PROVIDER_API_KEYS.json files[/dim]")
            return None

        text = Text()
        text.append("API Key Status\n\n", style="bold underline")

        for provider, info in status.items():
            valid = info["valid"]
            total = info["total"]
            color = "green" if valid == total else "yellow" if valid > 0 else "red"

            text.append(f"{provider}: ", style="bold")
            text.append(f"{valid}/{total} valid\n", style=color)

            for key in info["keys"]:
                status_icon = "✓" if key["is_valid"] else "✗"
                status_color = "green" if key["is_valid"] else "red"
                text.append(f"  [{status_color}]{status_icon}[/{status_color}] {key['name']}: ")
                text.append(f"{key['uses']} uses, {key['error_count']} errors\n", style="dim")

        console.print(Panel(text, title="API Keys", border_style="cyan"))
        return None

    def _cmd_debug(self, args: str, ctx: SlashContext) -> str | None:
        """Debug key loading for a specific provider."""
        from fmuscoder.core.key_rotation import get_key_rotator, DEFAULT_KEY_FILES

        provider = args.strip() if args else "google"

        text = Text()
        text.append(f"Debug: {provider}\n\n", style="bold underline")

        # Show expected key file
        key_file = DEFAULT_KEY_FILES.get(provider, f"~/{provider.upper()}_API_KEYS.json")
        expanded_path = Path(key_file).expanduser()

        text.append(f"Expected key file:\n")
        text.append(f"  Config path: {key_file}\n", style="dim")
        text.append(f"  Full path: {expanded_path}\n", style="dim")
        text.append(f"  Exists: ")
        if expanded_path.exists():
            text.append(f"✓ YES\n", style="green")
            # Show file stats
            import os

            stat = os.stat(expanded_path)
            text.append(f"  Size: {stat.st_size} bytes\n", style="dim")
        else:
            text.append(f"✗ NO\n", style="red")

        # Try to load keys
        text.append(f"\nKey loading:\n")
        try:
            rotator = get_key_rotator(provider)
            text.append(f"  Rotator created: ✓\n", style="green")
            text.append(f"  Keys loaded: {len(rotator._keys)}\n", style="dim")

            for key in rotator._keys:
                text.append(f"    - {key.name}: ")
                if key.is_valid:
                    text.append(f"valid\n", style="green")
                else:
                    text.append(f"invalid ({key.error_count} errors)\n", style="red")

            # Try to get a key
            key_info = rotator.get_key()
            if key_info:
                text.append(f"\n  Selected key: {key_info.name}\n", style="cyan")
            else:
                text.append(f"\n  Selected key: NONE (no valid keys)\n", style="red")

        except Exception as e:
            text.append(f"  Error: {e}\n", style="red")

        console.print(Panel(text, title="Debug Info", border_style="yellow"))
        return None

    def _cmd_exit(self, args: str, ctx: SlashContext) -> str | None:
        """Exit the chat."""
        raise EOFError()


# Global registry
_registry: SlashCommandRegistry | None = None


def get_slash_registry() -> SlashCommandRegistry:
    """Get the global slash command registry."""
    global _registry
    if _registry is None:
        _registry = SlashCommandRegistry()
    return _registry


def register_slash_command(
    name: str,
    description: str,
    show_in_help: bool = True,
) -> Callable:
    """Decorator to register a slash command.

    Usage:
        @register_slash_command("mycommand", "Does something")
        def mycommand(args: str, ctx: SlashContext) -> str | None:
            return "Done!"
    """

    def decorator(func: Callable[[str, SlashContext], str | None]) -> Callable:
        get_slash_registry().register(name, description, func, show_in_help)
        return func

    return decorator
