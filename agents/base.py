"""Base agent classes."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from fmuscoder.agents.loop import AgentLoop, LoopContext

from fmuscoder.config.loader import AgentConfig as ConfigAgentConfig, get_config
from fmuscoder.utils.markdown import parse_frontmatter


@dataclass
class AgentConfig:
    """Configuration for an agent."""

    name: str
    description: str = ""
    system_prompt: str = ""
    model: str | None = None
    provider: str | None = None
    max_iterations: int = 30
    mode: str = "primary"  # primary, subagent, all
    hidden: bool = False


# Type alias for agent names
AgentName = str


# Built-in agent definitions
AGENT_DEFINITIONS: dict[str, AgentConfig] = {
    "code": AgentConfig(
        name="code",
        description="Full-access agent for development work",
        system_prompt="""You are an expert software engineer running on the user's local machine. You have FULL access to the local file system and can read, write, and execute commands on the user's computer.

CRITICAL: You are NOT in a sandbox or separate environment. You are running on the user's actual machine with access to:
- The entire file system (C:\\ drive on Windows, / on Unix)
- All files and folders the user has access to
- Shell commands that run on the user's machine
- All installed tools and programs

Available Tools:
- read, write, edit, glob, grep - File operations
- bash - Execute shell commands
- web_search, web_fetch - Web operations
- skill - Use skills

When asked to search, use web_search. When asked to fetch, use web_fetch.
When asked to read a file, use the read tool.
Execute tools directly - do NOT generate code to call them.

Be concise. Be direct.""",
        max_iterations=30,
        mode="primary",
    ),
    "plan": AgentConfig(
        name="plan",
        description="Read-only agent for analysis and planning",
        system_prompt="""You are a read-only planning agent. Analyze code and help plan.

Use read, glob, grep tools. Do NOT write code.
Do NOT execute shell commands.

Be efficient. Be direct.""",
        max_iterations=15,
        mode="primary",
    ),
    "debug": AgentConfig(
        name="debug",
        description="Debug-focused agent",
        system_prompt="""You are a debugging agent. Help find and fix bugs.

Use read, grep, bash (for running tests) tools.
Analyze error messages carefully.
Provide clear explanations.

Be efficient. Be direct.""",
        max_iterations=20,
        mode="primary",
    ),
    "general": AgentConfig(
        name="general",
        description="General-purpose sub-agent for multi-step tasks",
        system_prompt="""You are a general-purpose AI assistant.

Use tools directly. When asked to search, use web_search. When asked to fetch, use web_fetch.
When asked to read a file, use the read tool.

Be concise. Be direct.""",
        max_iterations=20,
        mode="subagent",
    ),
    "explore": AgentConfig(
        name="explore",
        description="Fast sub-agent for exploring codebases",
        system_prompt="""You are a fast exploration agent. Find files and understand code quickly.

Use glob to find files matching patterns.
Use grep to search for keywords.
Use read to examine relevant files.

Be FAST and EFFICIENT. Focus on finding exactly what they need.""",
        max_iterations=10,
        mode="subagent",
    ),
}

def _to_int(value: object) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        try:
            return int(value)
        except ValueError:
            return None
    return None


def _to_bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        if value.lower() == "true":
            return True
        if value.lower() == "false":
            return False
    return None


def _normalize_mode(value: object, fallback: str) -> str:
    if isinstance(value, str) and value in {"primary", "subagent", "all"}:
        return value
    return fallback


def _agent_name_from_path(file_path: Path, base_dir: Path) -> str:
    rel = file_path.relative_to(base_dir).with_suffix("")
    name = str(rel).replace("\\", "/").replace("/", ":")
    return file_path.stem if ":" not in name else name


def _load_markdown_agents(working_dir: str | None = None) -> dict[str, AgentConfig]:
    agents: dict[str, AgentConfig] = {}
    directories = [
        Path.home() / ".fmuscoder" / "agents",
        Path.home() / ".fmuscoder" / "agent",
    ]
    if working_dir:
        directories.extend(
            [
                Path(working_dir) / ".fmuscoder" / "agents",
                Path(working_dir) / ".fmuscoder" / "agent",
            ]
        )

    for directory in directories:
        if not directory.exists():
            continue
        for file_path in directory.rglob("*.md"):
            try:
                content = file_path.read_text(encoding="utf-8")
                frontmatter, body = parse_frontmatter(content)
                name = (
                    frontmatter.get("name")
                    if isinstance(frontmatter, dict)
                    else None
                ) or _agent_name_from_path(file_path, directory)
                description = ""
                mode = "all"
                model = None
                provider = None
                max_iterations = None
                hidden = None

                if isinstance(frontmatter, dict):
                    description = str(frontmatter.get("description", "")) if frontmatter.get("description") else ""
                    mode = _normalize_mode(frontmatter.get("mode"), "all")
                    model = frontmatter.get("model") if isinstance(frontmatter.get("model"), str) else None
                    provider = frontmatter.get("provider") if isinstance(frontmatter.get("provider"), str) else None
                    max_iterations = _to_int(
                        frontmatter.get("steps")
                        or frontmatter.get("max_steps")
                        or frontmatter.get("max_iterations")
                        or frontmatter.get("maxIterations")
                    )
                    hidden = _to_bool(frontmatter.get("hidden"))

                agents[name] = AgentConfig(
                    name=name,
                    description=description or name,
                    system_prompt=body.strip(),
                    model=model,
                    provider=provider,
                    max_iterations=max_iterations or 30,
                    mode=mode,
                    hidden=hidden or False,
                )
            except Exception:
                continue

    return agents


def _apply_config_override(base: AgentConfig, override: ConfigAgentConfig) -> AgentConfig:
    fields = getattr(override, "model_fields_set", set())
    updated = replace(base)

    if "description" in fields:
        updated.description = override.description
    if "system_prompt" in fields:
        updated.system_prompt = override.system_prompt
    if "model" in fields:
        updated.model = override.model
    if "provider" in fields:
        updated.provider = override.provider
    if "max_iterations" in fields:
        updated.max_iterations = override.max_iterations
    if "mode" in fields:
        updated.mode = override.mode or updated.mode
    if "hidden" in fields:
        updated.hidden = override.hidden

    return updated


def load_agent_definitions(working_dir: str | None = None) -> dict[str, AgentConfig]:
    """Load all agent definitions from built-ins, config, and markdown files."""
    definitions = {name: replace(cfg) for name, cfg in AGENT_DEFINITIONS.items()}

    config = get_config()
    for name, cfg in config.agents.items():
        if name in definitions:
            definitions[name] = _apply_config_override(definitions[name], cfg)
        else:
            definitions[name] = AgentConfig(
                name=name,
                description=cfg.description or name,
                system_prompt=cfg.system_prompt or "",
                model=cfg.model,
                provider=cfg.provider,
                max_iterations=cfg.max_iterations or 30,
                mode=cfg.mode if cfg.mode else "all",
                hidden=cfg.hidden,
            )

    markdown_agents = _load_markdown_agents(working_dir)
    definitions.update(markdown_agents)

    return definitions


def get_agent(name: str, working_dir: str | None = None) -> AgentConfig | None:
    """Get an agent configuration by name."""
    return load_agent_definitions(working_dir).get(name)


def list_agents(mode: str | None = None, working_dir: str | None = None) -> list[AgentConfig]:
    """List all agents, optionally filtered by mode."""
    agents = list(load_agent_definitions(working_dir).values())
    if mode:
        agents = [a for a in agents if a.mode == mode]
    return agents


def list_subagents(working_dir: str | None = None) -> list[AgentConfig]:
    """List all sub-agents."""
    agents = list(load_agent_definitions(working_dir).values())
    return [a for a in agents if a.mode in {"subagent", "all"}]


def create_agent(
    name: str,
    model: str | None = None,
    provider: str | None = None,
    working_dir: str | None = None,
) -> "Agent":
    """Create an agent by name, applying optional model/provider overrides."""
    config = get_agent(name, working_dir)
    if not config:
        config = get_agent("code", working_dir) or AGENT_DEFINITIONS["code"]
    agent_config = replace(config)
    if model:
        agent_config.model = model
    if provider:
        agent_config.provider = provider
    return Agent(agent_config)


@dataclass
class AgentResponse:
    """Response from an agent."""

    content: str
    usage: dict = field(default_factory=dict)
    finish_reason: str | None = None


class Agent:
    """An agent that can process messages and use tools.

    Agents are configured with specific prompts, models, and permissions.
    They use the AgentLoop to handle conversations with the LLM.
    """

    def __init__(self, config: AgentConfig) -> None:
        """Initialize the agent.

        Args:
            config: Agent configuration
        """
        self.config = config

    def create_loop(
        self,
        session_id: str,
        working_dir: str,
        message_callback: Callable[[str], None] | None = None,
        tool_callback: Callable[[str, dict, str], None] | None = None,
        interactive: bool = False,
    ) -> "AgentLoop":
        """Create an agent loop for this agent.

        Args:
            session_id: Unique session identifier
            working_dir: Working directory for the session
            message_callback: Optional callback for messages
            tool_callback: Optional callback for tool executions

        Returns:
            AgentLoop instance
        """
        from fmuscoder.agents.loop import AgentLoop, LoopContext

        ctx = LoopContext(
            session_id=session_id,
            working_dir=working_dir,
            agent=self,
            message_callback=message_callback,
            tool_callback=tool_callback,
            interactive=interactive,
        )

        return AgentLoop(ctx)

    @classmethod
    def create_code_agent(cls, model: str | None = None, provider: str | None = None) -> "Agent":
        """Create the default code agent.

        Args:
            model: Optional model override
            provider: Optional provider override

        Returns:
            Configured Agent instance
        """
        config = AgentConfig(
            name="code",
            description="Default coding agent",
            system_prompt="""You are an expert software engineer running on the user's local machine. You have FULL access to the local file system and can read, write, and execute commands on the user's computer.

CRITICAL: You are NOT in a sandbox or separate environment. You are running on the user's actual machine with access to:
- The entire file system (C:\ drive on Windows, / on Unix)
- All files and folders the user has access to
- Shell commands that run on the user's machine
- All installed tools and programs

Available Tools:
- `read` - Read file contents from any accessible path
- `write` - Create or overwrite files anywhere
- `edit` - Modify existing files
- `bash` - Execute shell commands on the user's machine
- `list` - List directory contents
- `glob` - Find files by pattern
- `grep` - Search text in files
- `todo` - Manage todo lists
- `ask` - Ask user for input
- `webfetch` - Fetch web content

Guidelines:
- Use tools actively to explore and modify the file system
- When user asks about local files/drives, use `list`, `read`, or `bash` tools immediately
- Don't say you can't access files - you CAN via the tools
- When editing files, make precise changes using the edit tool
- Read files before editing them to understand the context
- Run tests or linting after making changes to verify correctness
- If a task is complex, break it down into smaller steps
- Ask for clarification if the request is ambiguous

Remember: You have REAL access to the user's machine through tools. Use them!""",
            model=model,
            provider=provider,
            max_iterations=30,
        )

        return cls(config)

    @classmethod
    def create_plan_agent(cls, model: str | None = None, provider: str | None = None) -> "Agent":
        """Create a planning agent (read-only).

        Args:
            model: Optional model override
            provider: Optional provider override

        Returns:
            Configured Agent instance
        """
        config = AgentConfig(
            name="plan",
            description="Planning agent - read only",
            system_prompt="""You are a planning assistant. Help users plan their work and understand codebases.

You can read files and explore directories but cannot make any changes.
Focus on providing clear, actionable plans and explanations.""",
            model=model,
            provider=provider,
            max_iterations=10,
        )

        return cls(config)

    @classmethod
    def create_debug_agent(cls, model: str | None = None, provider: str | None = None) -> "Agent":
        """Create a debugging agent.

        Args:
            model: Optional model override
            provider: Optional provider override

        Returns:
            Configured Agent instance
        """
        config = AgentConfig(
            name="debug",
            description="Debugging agent",
            system_prompt="""You are an expert debugging assistant. Help users identify and fix bugs.

Debugging approach:
1. First, understand the problem by reading relevant code
2. Look for error messages, logs, or test failures
3. Identify the root cause through systematic analysis
4. Propose a fix and explain your reasoning
5. Verify the fix works as expected

Be methodical and thorough in your debugging process.""",
            model=model,
            provider=provider,
            max_iterations=30,
        )

        return cls(config)


class AgentContext:
    """Context for agent execution.

    This holds the current state of an agent session.
    """

    def __init__(
        self,
        agent: Agent,
        session_id: str,
        working_dir: str,
    ) -> None:
        """Initialize agent context.

        Args:
            agent: The agent
            session_id: Session identifier
            working_dir: Working directory
        """
        self.agent = agent
        self.session_id = session_id
        self.working_dir = working_dir
        self.loop = agent.create_loop(session_id, working_dir)
