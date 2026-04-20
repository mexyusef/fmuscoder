"""CLI entry point for FmusCoder."""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from pathlib import Path

import structlog
import typer
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.text import Text

from fmuscoder.agents.base import Agent, create_agent, get_agent
from fmuscoder.config.loader import create_default_config, get_config, reload_config
from fmuscoder.tools.registry import get_registry

# Configure logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.stdlib.PositionalArgumentsFormatter(),
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer()
        if os.environ.get("FMSCODER_JSON_LOGS")
        else structlog.dev.ConsoleRenderer(),
    ],
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    wrapper_class=structlog.stdlib.BoundLogger,
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger()
console = Console()
app = typer.Typer(
    name="fmus",
    help="FmusCoder - A modular Python agentic coder",
    rich_markup_mode="rich",
)


def _init_tools() -> None:
    """Initialize and register all tools."""
    registry = get_registry()

    # Import and register built-in tools
    from fmuscoder.tools.builtin.read import ReadTool
    from fmuscoder.tools.builtin.write import WriteTool
    from fmuscoder.tools.builtin.edit import EditTool
    from fmuscoder.tools.builtin.multiedit import MultiEditTool
    from fmuscoder.tools.builtin.bash import BashTool
    from fmuscoder.tools.builtin.list import ListTool
    from fmuscoder.tools.builtin.glob import GlobTool
    from fmuscoder.tools.builtin.grep import GrepTool
    from fmuscoder.tools.builtin.todo import TodoReadTool, TodoWriteTool
    from fmuscoder.tools.builtin.ask import AskTool
    from fmuscoder.tools.builtin.question import QuestionTool
    from fmuscoder.tools.builtin.webfetch import WebFetchTool
    from fmuscoder.tools.builtin.websearch import WebSearchTool, WebSearchExtractTool

    registry.register(ReadTool())
    registry.register(WriteTool())
    registry.register(EditTool())
    registry.register(MultiEditTool())
    registry.register(BashTool())
    registry.register(ListTool())
    registry.register(GlobTool())
    registry.register(GrepTool())
    registry.register(TodoReadTool())
    registry.register(TodoWriteTool())
    registry.register(AskTool())
    registry.register(QuestionTool())
    registry.register(WebFetchTool())
    registry.register(WebSearchTool())
    registry.register(WebSearchExtractTool())

    # Skill tools
    from fmuscoder.tools.builtin.skill import SkillTool, SkillShowTool

    registry.register(SkillTool())
    registry.register(SkillShowTool())

    # Patch tools
    from fmuscoder.tools.builtin.patch import ApplyPatchTool, DiffTool

    registry.register(ApplyPatchTool())
    registry.register(DiffTool())

    # Worktree tools
    from fmuscoder.tools.builtin.worktree import (
        WorktreeTool,
        WorktreeCreateTool,
        WorktreeRemoveTool,
    )

    registry.register(WorktreeTool())
    registry.register(WorktreeCreateTool())
    registry.register(WorktreeRemoveTool())

    # Batch tool
    from fmuscoder.tools.builtin.batch import BatchTool

    registry.register(BatchTool())

    # Code search tool
    from fmuscoder.tools.builtin.code_search import ExaSearchTool

    registry.register(ExaSearchTool())

    # Tree-sitter tools
    from fmuscoder.tools.builtin.treesitter import (
        IndexCodebaseTool,
        SearchSymbolsTool,
        FindDefinitionTool,
        CodeMetricsTool,
        FileStructureTool,
        ShowAstTool,
        ShowDependenciesTool,
    )

    registry.register(IndexCodebaseTool())
    registry.register(SearchSymbolsTool())
    registry.register(FindDefinitionTool())
    registry.register(CodeMetricsTool())
    registry.register(FileStructureTool())
    registry.register(ShowAstTool())
    registry.register(ShowDependenciesTool())

    # Subagent task tool
    from fmuscoder.tools.builtin.task import TaskTool

    registry.register(TaskTool())

    # Utility tools
    from fmuscoder.tools.builtin.invalid import InvalidTool
    from fmuscoder.tools.builtin.lsp import LSPTool
    from fmuscoder.tools.builtin.plan import PlanExitTool

    registry.register(InvalidTool())
    registry.register(LSPTool())
    registry.register(PlanExitTool())

    logger.debug(f"Registered {len(registry.list_tools())} tools")


@app.command()
def init(
    path: Path = typer.Option(
        None,
        "--path",
        "-p",
        help="Path to create config file",
    ),
) -> None:
    """Initialize FmusCoder configuration."""
    if path is None:
        path = Path.home() / ".config" / "fmuscoder" / "config.toml"
        if os.name == "nt":
            path = Path.home() / "AppData" / "Roaming" / "fmuscoder" / "config.toml"

    if path.exists():
        overwrite = typer.confirm(f"Config already exists at {path}. Overwrite?")
        if not overwrite:
            console.print("[yellow]Cancelled.[/yellow]")
            raise typer.Exit(0)

    create_default_config(path)
    console.print(f"[green]Created config at {path}[/green]")


@app.command()
def chat(
    message: str = typer.Argument(
        None,
        help="Initial message to send",
    ),
    agent: str = typer.Option(
        "code",
        "--agent",
        "-a",
        help="Agent to use (code, plan, debug)",
    ),
    model: str = typer.Option(
        None,
        "--model",
        "-m",
        help="Model to use",
    ),
    provider: str = typer.Option(
        None,
        "--provider",
        "-p",
        help="Provider to use (openai, anthropic, groq)",
    ),
    working_dir: Path = typer.Option(
        Path.cwd(),
        "--dir",
        "-d",
        help="Working directory",
    ),
) -> None:
    """Start an interactive chat session."""
    asyncio.run(_async_chat(message, agent, model, provider, working_dir))


async def _async_chat(
    initial_message: str | None,
    agent_name: str,
    model: str | None,
    provider: str | None,
    working_dir: Path,
) -> None:
    """Async chat implementation using the new interactive system."""
    # Initialize tools
    _init_tools()

    # Load config
    config = get_config()

    # Override with CLI options
    if model:
        config.model = model
    if provider:
        config.provider = provider

    # Create agent
    if not get_agent(agent_name, str(working_dir)):
        console.print(f"[red]Unknown agent: {agent_name}[/red]")
        raise typer.Exit(1)

    agent = create_agent(
        agent_name,
        model=config.model,
        provider=config.provider,
        working_dir=str(working_dir),
    )

    # Create session
    session_id = str(uuid.uuid4())[:8]

    # Use the new interactive chat
    from fmuscoder.core.interactive import InteractiveChat

    chat_ui = InteractiveChat(
        agent=agent,
        session_id=session_id,
        working_dir=str(working_dir.resolve()),
    )

    # Handle initial message if provided
    if initial_message:
        await chat_ui._process_message(initial_message)

    # Run the interactive loop
    await chat_ui.run()


@app.command()
def run(
    prompt: str = typer.Argument(
        ...,
        help="The prompt to run",
    ),
    agent: str = typer.Option(
        "code",
        "--agent",
        "-a",
        help="Agent to use",
    ),
    model: str = typer.Option(
        None,
        "--model",
        "-m",
        help="Model to use",
    ),
    provider: str = typer.Option(
        None,
        "--provider",
        "-p",
        help="Provider to use",
    ),
    working_dir: Path = typer.Option(
        Path.cwd(),
        "--dir",
        "-d",
        help="Working directory",
    ),
) -> None:
    """Run a single prompt and exit."""
    asyncio.run(_async_run(prompt, agent, model, provider, working_dir))


async def _async_run(
    prompt: str,
    agent_name: str,
    model: str | None,
    provider: str | None,
    working_dir: Path,
) -> None:
    """Async run implementation."""
    _init_tools()

    config = get_config()
    if model:
        config.model = model
    if provider:
        config.provider = provider

    if not get_agent(agent_name, str(working_dir)):
        console.print(f"[red]Unknown agent: {agent_name}[/red]")
        raise typer.Exit(1)

    agent = create_agent(
        agent_name,
        model=config.model,
        provider=config.provider,
        working_dir=str(working_dir),
    )

    session_id = str(uuid.uuid4())[:8]
    agent_ctx = Agent(agent.config)
    loop = agent_ctx.create_loop(
        session_id=session_id,
        working_dir=str(working_dir.resolve()),
    )

    # Print user message
    console.print(
        Panel(
            prompt,
            title="[bold blue]You[/bold blue]",
            border_style="blue",
        )
    )
    console.print()

    # Stream response
    console.print("[bold green]Thinking...[/bold green]")
    async for chunk in loop.stream(prompt):
        console.out(chunk, end="")

    console.print()  # New line


@app.command()
def config_show() -> None:
    """Show current configuration."""
    config = get_config()

    console.print(
        Panel.fit(
            f"[bold]Configuration[/bold]\n\n"
            f"Default Agent: [cyan]{config.default_agent}[/cyan]\n"
            f"Model: [cyan]{config.model}[/cyan]\n"
            f"Provider: [cyan]{config.provider}[/cyan]\n"
            f"Temperature: [cyan]{config.temperature}[/cyan]\n"
            f"Max Tokens: [cyan]{config.max_tokens or 'None'}[/cyan]\n"
            f"Log Level: [cyan]{config.log_level}[/cyan]\n"
            f"Session Dir: [cyan]{config.session_dir}[/cyan]",
            title="FmusCoder Config",
        )
    )


@app.command()
def tools_list() -> None:
    """List all available tools."""
    _init_tools()
    registry = get_registry()

    tool_list = registry.list_tools()

    console.print(
        Panel.fit(
            "\n".join(f"[green]•[/green] {tool}" for tool in sorted(tool_list)),
            title=f"Available Tools ({len(tool_list)})",
        )
    )


@app.command()
def skills_list() -> None:
    """List all available skills."""
    from fmuscoder.skills import list_skills, load_skills

    load_skills()
    skills = list_skills()

    if not skills:
        console.print("[yellow]No skills found.[/yellow]")
        console.print("[dim]Skills are loaded from:[/dim]")
        console.print("[dim]  - ~/.fmuscoder/skills/[/dim]")
        console.print("[dim]  - .fmuscoder/skills/ (project)[/dim]")
        console.print("[dim]  - .claude/skills/ (compatibility)[/dim]")
        console.print("[dim]  - .agents/skills/ (compatibility)[/dim]")
        return

    console.print(Panel.fit("[bold]Available Skills[/bold]\n"))
    for skill in skills:
        console.print(f"  [bold cyan]{skill.name}[/bold cyan]")
        if skill.description:
            console.print(f"    {skill.description}")
        console.print(f"    [dim]Location: {skill.location}[/dim]\n")


@app.command()
def skills_show(
    name: str = typer.Argument(..., help="Skill name to show"),
    content: bool = typer.Option(False, "-c", "--content", help="Show full skill content"),
) -> None:
    """Show details of a specific skill."""
    from fmuscoder.skills import get_skill, load_skills

    load_skills()
    skill = get_skill(name)

    if not skill:
        console.print(f"[red]Skill '{name}' not found.[/red]")
        available = [s.name for s in list_skills()]
        if available:
            console.print(f"[dim]Available: {', '.join(available)}[/dim]")
        raise typer.Exit(1)

    console.print(
        Panel.fit(f"[bold]{skill.name}[/bold]\n{skill.description}", title="Skill Details")
    )
    console.print(f"\n[dim]Location: {skill.location}[/dim]\n")

    if content:
        console.print("[bold]Content:[/bold]\n")
        console.print(skill.content)
    else:
        preview = skill.content[:500]
        console.print("[bold]Preview:[/bold]\n")
        console.print(preview)
        if len(skill.content) > 500:
            console.print("\n[dim]... (use --content to show full content)[/dim]")


@app.command()
def keys() -> None:
    """Show API key status (from key rotation system)."""
    from fmuscoder.core.key_rotation import get_all_provider_status

    status = get_all_provider_status()

    if not status:
        console.print("[yellow]No API keys found.[/yellow]")
        console.print("[dim]Keys are loaded from ~/PROVIDER_API_KEYS.json files[/dim]")
        return

    for provider, info in status.items():
        valid = info["valid"]
        total = info["total"]
        color = "green" if valid == total else "yellow" if valid > 0 else "red"

        console.print(f"\n[bold]{provider}[/bold]: [{color}]{valid}/{total}[/{color}] valid keys")

        for key in info["keys"]:
            status_icon = "✓" if key["is_valid"] else "✗"
            status_color = "green" if key["is_valid"] else "red"
            console.print(
                f"  [{status_color}]{status_icon}[/{status_color}] {key['name']}: {key['uses']} uses, {key['error_count']} errors"
            )


@app.command("reload-keys")
def reload_keys() -> None:
    """Reload API keys from files."""
    from fmuscoder.core.key_rotation import get_key_rotator, DEFAULT_KEY_FILES

    for provider in DEFAULT_KEY_FILES.keys():
        try:
            rotator = get_key_rotator(provider)
            rotator.reload()
        except Exception:
            pass

    console.print("[green]✓ Keys reloaded[/green]")


@app.command("key-add")
def key_add(
    provider: str = typer.Argument(..., help="Provider name"),
    key: str = typer.Argument(..., help="API key"),
    name: str | None = typer.Option(None, "-n", "--name", help="Key name for identification"),
) -> None:
    """Add an API key for a provider."""
    from fmuscoder.core.key_rotation import get_key_rotator, ApiKeyInfo

    try:
        rotator = get_key_rotator(provider)
        rotator._keys.append(
            ApiKeyInfo(
                name=name or f"key-{len(rotator._keys) + 1}",
                key=key,
                provider=provider,
            )
        )
        rotator._save_keys()
        console.print(f"[green]✓ Added API key for {provider}[/green]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@app.command("key-remove")
def key_remove(
    provider: str = typer.Argument(..., help="Provider name"),
    name: str = typer.Argument(..., help="Key name to remove"),
) -> None:
    """Remove an API key for a provider."""
    from fmuscoder.core.key_rotation import get_key_rotator

    try:
        rotator = get_key_rotator(provider)
        rotator._keys = [k for k in rotator._keys if k.name != name]
        rotator._save_keys()
        console.print(f"[green]✓ Removed key '{name}' for {provider}[/green]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@app.command("key-import")
def key_import(file: str = typer.Argument(..., help="JSON file to import")) -> None:
    """Import keys from a JSON file."""
    import json
    from pathlib import Path
    from fmuscoder.core.key_rotation import get_key_rotator, ApiKeyInfo

    try:
        with open(file) as f:
            keys_data = json.load(f)

        if not isinstance(keys_data, list):
            console.print("[red]Error: Expected JSON array of keys[/red]")
            return

        imported = 0
        for key_data in keys_data:
            if "key" not in key_data:
                continue

            provider = key_data.get("provider", "groq")
            try:
                rotator = get_key_rotator(provider)
                rotator._keys.append(ApiKeyInfo.from_dict(key_data))
                imported += 1
            except Exception:
                pass

        console.print(f"[green]✓ Imported {imported} keys[/green]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@app.command()
def session() -> None:
    """List all sessions."""
    from fmuscoder.session.store import get_session_store

    store = get_session_store()
    sessions = store.list_sessions()

    if not sessions:
        console.print("[yellow]No sessions found.[/yellow]")
        return

    console.print(Panel.fit("[bold]Sessions[/bold]\n"))
    for s in sessions:
        console.print(f"  [bold]{s['session_id']}[/bold]")
        console.print(f"    Messages: {s.get('message_count', 0)}")
        console.print(f"    Saved: {s.get('saved_at', 'unknown')}\n")


@app.command()
def model(model: str | None = typer.Argument(None, help="Model name")) -> None:
    """Show or set the default model."""
    config = get_config()

    if model:
        config.model = model
        from fmuscoder.config.loader import save_config

        save_config(config)
        console.print(f"[green]✓ Default model set to: {model}[/green]")
    else:
        console.print(f"Current default: {config.model} ({config.provider})")


@app.command()
def provider(provider: str | None = typer.Argument(None, help="Provider name")) -> None:
    """Show or set the default provider."""
    config = get_config()

    if provider:
        config.provider = provider
        from fmuscoder.config.loader import save_config

        save_config(config)
        console.print(f"[green]✓ Default provider set to: {provider}[/green]")
    else:
        console.print(f"Current default: {config.provider}")


@app.command()
def transcribe(
    audio: str = typer.Argument(..., help="Audio file to transcribe"),
    model: str = typer.Option("whisper-large-v3-turbo", "-m", "--model", help="STT model"),
    provider: str = typer.Option("groq", "-p", "--provider", help="Provider (groq)"),
) -> None:
    """Transcribe audio to text."""
    asyncio.run(_async_transcribe(audio, model, provider))


async def _async_transcribe(audio: str, model: str, provider: str) -> None:
    """Async transcribe implementation."""
    from fmuscoder.core.key_rotation import get_key

    api_key = get_key(provider)
    if not api_key:
        console.print(f"[red]No API key found for {provider}[/red]")
        raise typer.Exit(1)

    try:
        from fmuscoder.providers.stt.groq import GroqSTTProvider

        stt = GroqSTTProvider(api_key=api_key)
        console.print(f"[cyan]Transcribing: {audio}[/cyan]")
        result = await stt.transcribe(audio, model=model)
        console.print(f"\n[green]📝 Transcription:[/green]\n{result}")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@app.command()
def speak(
    text: str = typer.Argument(..., help="Text to convert to speech"),
    output: str | None = typer.Option(None, "-o", "--output", help="Output audio file"),
    voice: str = typer.Option(
        "alloy", "-v", "--voice", help="Voice (alloy, echo, fable, onyx, nova, shimmer)"
    ),
    provider: str = typer.Option("openai", "-p", "--provider", help="Provider (openai)"),
) -> None:
    """Convert text to speech."""
    asyncio.run(_async_speak(text, output, voice, provider))


@app.command()
def vision(
    prompt: str = typer.Argument(..., help="Prompt for image analysis"),
    images: list[str] = typer.Argument(..., help="Image files to analyze"),
    model: str | None = typer.Option(None, "-m", "--model", help="Vision model"),
    provider: str = typer.Option("openai", "-p", "--provider", help="Provider (openai, google)"),
) -> None:
    """Analyze images with vision model."""
    if not images:
        console.print("[red]Error: Provide at least one image[/red]")
        raise typer.Exit(1)
    asyncio.run(_async_vision(prompt, images, model, provider))


async def _async_vision(prompt: str, images: list[str], model: str | None, provider: str) -> None:
    """Async vision implementation."""
    from fmuscoder.core.key_rotation import get_key

    api_key = get_key(provider)
    if not api_key:
        console.print(f"[red]No API key found for {provider}[/red]")
        raise typer.Exit(1)

    try:
        from fmuscoder.providers.vision.openai import OpenAIVisionProvider

        vision = OpenAIVisionProvider(api_key=api_key)
        console.print(f"[cyan]Analyzing {len(images)} image(s)...[/cyan]")
        result = await vision.analyze_images(images, prompt, model=model)
        console.print(f"\n[green]📝 Analysis:[/green]\n{result}")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@app.command()
def image(
    prompt: str = typer.Argument(..., help="Prompt for image generation"),
    size: str = typer.Option("1024x1024", "-s", "--size", help="Image size"),
    provider: str = typer.Option("openai", "-p", "--provider", help="Provider (openai)"),
    output: str | None = typer.Option(None, "-o", "--output", help="Output file"),
) -> None:
    """Generate images."""
    asyncio.run(_async_image(prompt, size, provider, output))


async def _async_image(prompt: str, size: str, provider: str, output: str | None) -> None:
    """Async image generation implementation."""
    from fmuscoder.core.key_rotation import get_key

    api_key = get_key(provider)
    if not api_key:
        console.print(f"[red]No API key found for {provider}[/red]")
        raise typer.Exit(1)

    try:
        from fmuscoder.providers.image_gen.openai import OpenAIImageGenProvider

        img_gen = OpenAIImageGenProvider(api_key=api_key)
        console.print(f"[cyan]Generating image...[/cyan]")
        result = await img_gen.generate_image(prompt, size=size)

        if result.url:
            console.print(f"\n[green]🖼️ Generated Image:[/green]\n{result.url}")
        if result.revised_prompt:
            console.print(f"[dim]\nPrompt used: {result.revised_prompt}[/dim]")

        if output and result.url:
            import httpx

            response = await httpx.AsyncClient().get(result.url)
            with open(output, "wb") as f:
                f.write(response.content)
            console.print(f"[green]✓ Saved to: {output}[/green]")
    except Exception as e:
        console.print(f"[red]Error: {e}[/red]")


@app.command()
def gateway(
    host: str = typer.Option("0.0.0.0", "--host", help="Host to bind to"),
    port: int = typer.Option(18790, "-p", "--port", help="Port to bind to"),
) -> None:
    """Start the web gateway server."""
    try:
        from fmuscoder.gateway.web import run_gateway

        console.print(f"[cyan]Starting gateway on {host}:{port}...[/cyan]")
        run_gateway(host=host, port=port)
    except ImportError as e:
        console.print(f"[red]Error: FastAPI or uvicorn not installed.[/red]")
        console.print("[dim]Install with: pip install fmuscoder[gateway][/dim]")


def main() -> None:
    """Main entry point."""
    known_commands = {
        "init",
        "chat",
        "run",
        "config-show",
        "tools-list",
        "skills-list",
        "skills-show",
        "keys",
        "reload-keys",
        "key-add",
        "key-remove",
        "key-import",
        "session",
        "model",
        "provider",
        "transcribe",
        "speak",
        "vision",
        "image",
        "gateway",
    }

    if len(sys.argv) > 1:
        first = sys.argv[1]
        if not first.startswith("-") and first not in known_commands:
            prompt = " ".join(sys.argv[1:])
            _asyncio_run = asyncio.run
            _asyncio_run(_async_run(prompt, "code", None, None, Path.cwd()))
            return

    app()


if __name__ == "__main__":
    main()
