"""Plugin system for FmusCoder.

Plugins can register custom tools, modify agent behavior, add MCP servers,
define skills and agents, and hook into various lifecycle events.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import structlog

logger = structlog.get_logger()


@dataclass
class PluginInfo:
    """Information about a loaded plugin."""

    name: str
    version: str | None = None
    description: str | None = None
    author: str | None = None
    tools: list[str] = field(default_factory=list)
    skills: list[dict] = field(default_factory=list)
    agents: list[dict] = field(default_factory=list)
    mcp_servers: dict[str, dict] = field(default_factory=dict)


@dataclass
class ToolDefinition:
    """Tool definition from a plugin."""

    name: str
    description: str
    parameters: dict[str, Any]


@dataclass
class SkillDefinition:
    """Skill definition from a plugin."""

    name: str
    description: str
    instructions: str
    parameters: dict[str, Any] | None = None


@dataclass
class AgentDefinition:
    """Agent definition from a plugin."""

    name: str
    description: str
    instructions: str
    model: str | None = None
    tools: list[str] | None = None


@dataclass
class MCPServerConfig:
    """MCP server configuration from a plugin."""

    command: str | None = None
    args: list[str] | None = None
    env: dict[str, str] | None = None
    cwd: str | None = None
    url: str | None = None
    server_type: str | None = None  # 'stdio', 'sse', 'http'
    timeout: int | None = None
    trust: bool = False


class Plugin:
    """Base class for FmusCoder plugins."""

    name: str = "base_plugin"
    version: str = "1.0.0"
    description: str = ""

    tools: dict[str, Callable] = {}
    skills: list[SkillDefinition] = []
    agents: list[AgentDefinition] = []
    mcp_servers: dict[str, MCPServerConfig] = {}

    hooks: PluginHooks | None = None

    def on_load(self, context: PluginContext) -> None:
        """Called when plugin is loaded."""
        pass

    def on_unload(self) -> None:
        """Called when plugin is unloaded."""
        pass


@dataclass
class PluginContext:
    """Context passed to plugins."""

    directory: str
    worktree: str
    session_id: str | None = None
    message_id: str | None = None
    agent: str | None = None

    def ask(self, permission: str, patterns: list[str], always: list[str]) -> bool:
        """Ask for permission (placeholder - implement in agent)."""
        raise NotImplementedError


class PluginHooks:
    """Hooks that plugins can implement to modify agent behavior."""

    def event(self, event: dict) -> None:
        """Called when an event occurs."""
        pass

    def config(self, config: dict) -> None:
        """Called with config when loaded."""
        pass

    def chat_message(
        self,
        session_id: str,
        message: dict,
        parts: list[dict],
    ) -> None:
        """Called when a chat message is received."""
        pass

    def chat_params(
        self,
        session_id: str,
        agent: str,
        message: dict,
    ) -> dict:
        """Modify chat parameters. Return modified params."""
        return {
            "temperature": 0.7,
            "top_p": 1.0,
            "top_k": 40,
            "options": {},
        }

    def permission_ask(self, permission: str, patterns: list[str]) -> str:
        """Handle permission ask. Return 'ask', 'deny', or 'allow'."""
        return "ask"

    def command_execute_before(
        self,
        command: str,
        session_id: str,
        arguments: str,
    ) -> list[dict]:
        """Called before command execution. Return parts to add."""
        return []

    def tool_execute_before(
        self,
        tool: str,
        session_id: str,
        call_id: str,
        args: dict,
    ) -> dict:
        """Called before tool execution. Return modified args."""
        return args

    def tool_execute_after(
        self,
        tool: str,
        session_id: str,
        call_id: str,
        args: dict,
        result: dict,
    ) -> dict:
        """Called after tool execution. Return modified result."""
        return result

    def shell_env(self, cwd: str, session_id: str | None = None) -> dict[str, str]:
        """Modify shell environment. Return env vars."""
        return {}

    def tool_definition(self, tool_id: str) -> tuple[str, dict]:
        """Modify tool definition. Return (description, parameters)."""
        return ("", {})


class PluginManager:
    """Manages plugins for FmusCoder."""

    def __init__(self) -> None:
        self._plugins: dict[str, Plugin] = {}
        self._plugin_dirs: list[Path] = []
        self._hooks: list[PluginHooks] = []
        self._tools: dict[str, ToolDefinition] = {}

    def add_plugin_dir(self, path: str | Path) -> None:
        """Add a directory to search for plugins."""
        p = Path(path)
        if p.exists() and p.is_dir():
            self._plugin_dirs.append(p)

    def load_plugin(self, name: str) -> Plugin | None:
        """Load a plugin by name."""
        if name in self._plugins:
            return self._plugins[name]

        for plugin_dir in self._plugin_dirs:
            plugin_path = plugin_dir / name
            if plugin_path.exists():
                try:
                    plugin = self._load_plugin_from_path(plugin_path, name)
                    if plugin:
                        self._plugins[name] = plugin
                        context = PluginContext(
                            directory=str(Path.cwd()),
                            worktree=str(Path.cwd()),
                        )
                        plugin.on_load(context)
                        self._register_plugin_hooks(plugin)
                        logger.info(f"Loaded plugin: {name}")
                        return plugin
                except Exception as e:
                    logger.error(f"Failed to load plugin {name}: {e}")

        return None

    def _load_plugin_from_path(self, path: Path, name: str) -> Plugin | None:
        """Load plugin from a directory or file."""
        init_file = path / "__init__.py"
        if init_file.exists():
            spec = importlib.util.spec_from_file_location(name, init_file)
            if spec and spec.loader:
                module = importlib.util.module_from_spec(spec)
                sys.modules[name] = module
                spec.loader.exec_module(module)

                for attr_name in dir(module):
                    attr = getattr(module, attr_name)
                    if isinstance(attr, type) and issubclass(attr, Plugin) and attr is not Plugin:
                        return attr()

        package_json = path / "package.json"
        if package_json.exists():
            try:
                with open(package_json) as f:
                    pkg = json.load(f)
                    main_file = pkg.get("main", "index.py")
                    return self._load_plugin_from_path(path / main_file, name)
            except Exception as e:
                logger.warning(f"Failed to load package.json for {name}: {e}")

        return None

    def _register_plugin_hooks(self, plugin: Plugin) -> None:
        """Register hooks from a plugin."""
        if plugin.hooks:
            self._hooks.append(plugin.hooks)

    def trigger_hook(self, hook_name: str, *args, **kwargs) -> Any:
        """Trigger a hook on all loaded plugins."""
        results = []
        for hook in self._hooks:
            if hasattr(hook, hook_name):
                fn = getattr(hook, hook_name)
                if callable(fn):
                    result = fn(*args, **kwargs)
                    results.append(result)
        return results

    def get_tools(self) -> dict[str, ToolDefinition]:
        """Get all tools from plugins."""
        return self._tools

    def get_all_mcp_servers(self) -> dict[str, MCPServerConfig]:
        """Get all MCP server configurations from plugins."""
        servers = {}
        for plugin in self._plugins.values():
            for name, config in plugin.mcp_servers.items():
                servers[f"{plugin.name}:{name}"] = config
        return servers

    def get_all_skills(self) -> list[SkillDefinition]:
        """Get all skills from plugins."""
        skills = []
        for plugin in self._plugins.values():
            skills.extend(plugin.skills)
        return skills

    def get_all_agents(self) -> list[AgentDefinition]:
        """Get all agents from plugins."""
        agents = []
        for plugin in self._plugins.values():
            agents.extend(plugin.agents)
        return agents

    def unload_plugin(self, name: str) -> bool:
        """Unload a plugin."""
        if name in self._plugins:
            plugin = self._plugins[name]
            plugin.on_unload()
            del self._plugins[name]
            self._hooks = [h for h in self._hooks if h is not plugin.hooks]
            logger.info(f"Unloaded plugin: {name}")
            return True
        return False

    def get_plugin(self, name: str) -> Plugin | None:
        """Get a loaded plugin by name."""
        return self._plugins.get(name)

    def list_plugins(self) -> list[str]:
        """List all loaded plugin names."""
        return list(self._plugins.keys())

    def discover_plugins(self) -> list[PluginInfo]:
        """Discover and load all plugins from plugin directories."""
        discovered: list[PluginInfo] = []

        for plugin_dir in self._plugin_dirs:
            if not plugin_dir.exists():
                continue

            for entry in plugin_dir.iterdir():
                if (
                    entry.is_dir()
                    and (entry / "__init__.py").exists()
                    or (entry / "package.json").exists()
                ):
                    plugin = self.load_plugin(entry.name)
                    if plugin:
                        discovered.append(
                            PluginInfo(
                                name=plugin.name,
                                version=plugin.version,
                                description=plugin.description,
                                tools=list(plugin.tools.keys()) if plugin.tools else [],
                            )
                        )

        return discovered


_plugin_manager: PluginManager | None = None


def get_plugin_manager() -> PluginManager:
    """Get the global plugin manager."""
    global _plugin_manager
    if _plugin_manager is None:
        _plugin_manager = PluginManager()
    return _plugin_manager


def load_plugin(name: str) -> Plugin | None:
    """Load a plugin."""
    return get_plugin_manager().load_plugin(name)


def unload_plugin(name: str) -> bool:
    """Unload a plugin."""
    return get_plugin_manager().unload_plugin(name)


def list_plugins() -> list[str]:
    """List loaded plugins."""
    return get_plugin_manager().list_plugins()


def trigger_hook(hook_name: str, *args, **kwargs) -> Any:
    """Trigger a hook on all loaded plugins."""
    return get_plugin_manager().trigger_hook(hook_name, *args, **kwargs)


def get_plugin_tools() -> dict[str, ToolDefinition]:
    """Get all tools from plugins."""
    return get_plugin_manager().get_tools()


def get_all_mcp_servers() -> dict[str, MCPServerConfig]:
    """Get all MCP server configurations from plugins."""
    return get_plugin_manager().get_all_mcp_servers()


def get_all_skills() -> list[SkillDefinition]:
    """Get all skills from plugins."""
    return get_plugin_manager().get_all_skills()


def get_all_agents() -> list[AgentDefinition]:
    """Get all agents from plugins."""
    return get_plugin_manager().get_all_agents()
