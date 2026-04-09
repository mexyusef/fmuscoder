"""Configuration management for FmusCoder.

Simple 3-level hierarchy:
1. Global config: ~/.config/fmuscoder/config.toml
2. Project config: ./.fmuscoder/config.toml
3. Environment variables: FMSCODER_* (highest priority)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import structlog
import tomli
from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

try:
    import tomllib
except ImportError:
    import tomli as tomllib


logger = structlog.get_logger()


@dataclass
class ConfigSource:
    """A configuration source with priority."""

    name: str
    priority: int
    path: str | None = None


class PermissionRule(BaseModel):
    """Permission rule for a tool or pattern."""

    tool: str = "*"
    pattern: str = "*"
    action: Literal["allow", "ask", "deny"] = "ask"


class ProviderConfig(BaseModel):
    """Configuration for an LLM provider."""

    api_key: str | None = None
    base_url: str | None = None
    default_model: str | None = None
    timeout: int = 60


class AgentConfig(BaseModel):
    """Configuration for an agent."""

    name: str
    description: str = ""
    system_prompt: str = ""
    model: str | None = None
    provider: str | None = None
    max_iterations: int = 30
    mode: str = "all"
    hidden: bool = False
    permissions: list[PermissionRule] = Field(default_factory=list)


class ToolConfig(BaseModel):
    """Configuration for tool behavior."""

    timeout: int = 60
    max_output_size: int = 100_000
    allowed_commands: list[str] = Field(default_factory=list)
    blocked_commands: list[str] = Field(
        default_factory=lambda: ["rm -rf /", "rm -rf /*", "> /dev/sda"]
    )
    # Allow access to directories outside working_dir
    extra_allowed_dirs: list[str] = Field(default_factory=list)


class Config(BaseModel):
    """FmusCoder configuration."""

    # Core settings
    default_agent: str = "code"
    log_level: str = "INFO"

    # Model settings (defaults to Google Gemini - no OpenAI)
    model: str = "gemini-2.5-flash"
    provider: str = "google"
    temperature: float = 0.7
    max_tokens: int | None = None

    # Providers
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)

    # Agents
    agents: dict[str, AgentConfig] = Field(default_factory=dict)

    # Tools
    tools: ToolConfig = Field(default_factory=ToolConfig)

    # Session settings
    session_dir: Path = Field(default_factory=lambda: Path.home() / ".fmuscoder" / "sessions")

    # UI settings
    interactive: bool = True
    show_token_usage: bool = True

    # API Key settings (OmniCoder-style)
    auto_api_keys: bool = True
    # api_key_files defaults to empty - will use DEFAULT_KEY_FILES from key_rotation module

    @field_validator("temperature")
    @classmethod
    def validate_temperature(cls, v: float) -> float:
        if not 0 <= v <= 2:
            raise ValueError("Temperature must be between 0 and 2")
        return v


class Settings(BaseSettings):
    """Environment-based settings (highest priority)."""

    model_config = SettingsConfigDict(
        env_prefix="FMSCODER_",
        env_nested_delimiter="__",
        extra="ignore",
    )

    api_key: str | None = None
    model: str | None = None
    provider: str | None = None
    log_level: str | None = None
    base_url: str | None = None


def get_global_config_path() -> Path:
    """Get the path to the global config file."""
    # Use ~/.fmuscoder/config.toml for simplicity
    config_dir = Path.home() / ".fmuscoder"
    return config_dir / "config.toml"


def get_project_config_path(workspace: str | None = None) -> Path | None:
    """Get the path to the project config file if it exists."""
    cwd = Path(workspace) if workspace else Path.cwd()
    config_file = cwd / ".fmuscoder" / "config.toml"
    if config_file.exists():
        return config_file
    return None


def load_toml_config(path: Path) -> dict[str, Any]:
    """Load a TOML config file."""
    try:
        with open(path, "rb") as f:
            return tomllib.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.warning(f"Failed to load config from {path}: {e}")
        return {}


def merge_configs(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Deep merge two config dicts."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = merge_configs(result[key], value)
        else:
            result[key] = value
    return result


def load_config(workspace: str | None = None) -> Config:
    """Load configuration from all sources.

    Priority (highest to lowest):
    1. Environment variables (FMSCODER_*)
    2. Managed/remote config (FMSCODER_MANAGED_CONFIG_URL)
    3. Project config (.fmuscoder/config.toml)
    4. Global config (~/.config/fmuscoder/config.toml)
    5. Defaults
    """
    # Track config sources
    global _config_sources
    _config_sources = []

    # Start with defaults
    config_data: dict[str, Any] = {}
    _config_sources.append(ConfigSource(name="defaults", priority=0))

    # Load global config
    global_path = get_global_config_path()
    if global_path.exists():
        logger.debug(f"Loading global config from {global_path}")
        global_config = load_toml_config(global_path)
        config_data = merge_configs(config_data, global_config)
        _config_sources.append(ConfigSource(name="global", priority=1, path=str(global_path)))

    # Load project config (overrides global)
    project_path = get_project_config_path(workspace)
    if project_path:
        logger.debug(f"Loading project config from {project_path}")
        project_config = load_toml_config(project_path)
        config_data = merge_configs(config_data, project_config)
        _config_sources.append(ConfigSource(name="project", priority=2, path=str(project_path)))

    # Also check for .fmuscoderrc.toml in project root
    if workspace:
        rc_path = Path(workspace) / ".fmuscoderrc.toml"
        if rc_path.exists():
            logger.debug(f"Loading project RC config from {rc_path}")
            rc_config = load_toml_config(rc_path)
            config_data = merge_configs(config_data, rc_config)
            _config_sources.append(ConfigSource(name="project-rc", priority=2, path=str(rc_path)))

    # Load managed/remote config
    managed_url = os.environ.get("FMSCODER_MANAGED_CONFIG_URL")
    if managed_url:
        try:
            import httpx

            logger.debug(f"Loading managed config from {managed_url}")
            response = httpx.get(managed_url, timeout=10)
            if response.status_code == 200:
                managed_config = response.json()
                config_data = merge_configs(config_data, managed_config)
                _config_sources.append(ConfigSource(name="managed", priority=3, path=managed_url))
        except Exception as e:
            logger.warning(f"Failed to load managed config: {e}")

    # Load remote config from .well-known/opencode (OpenCode parity)
    remote_base = os.environ.get("FMSCODER_REMOTE_CONFIG_URL")
    if remote_base:
        try:
            import httpx

            url = remote_base.rstrip("/") + "/.well-known/opencode"
            logger.debug(f"Loading remote well-known config from {url}")
            response = httpx.get(url, timeout=10)
            if response.status_code == 200:
                payload = response.json()
                remote_config = payload.get("config", payload) if isinstance(payload, dict) else payload
                config_data = merge_configs(config_data, remote_config)
                _config_sources.append(ConfigSource(name="remote-well-known", priority=3, path=url))
        except Exception as e:
            logger.warning(f"Failed to load remote well-known config: {e}")

    # Create config from merged data
    config = Config.model_validate(config_data)

    # Apply environment overrides (highest priority)
    env_settings = Settings()
    if env_settings.api_key:
        # Set API key for default provider
        if config.provider not in config.providers:
            config.providers[config.provider] = ProviderConfig()
        config.providers[config.provider].api_key = env_settings.api_key
    if env_settings.base_url:
        if config.provider not in config.providers:
            config.providers[config.provider] = ProviderConfig()
        config.providers[config.provider].base_url = env_settings.base_url
    if env_settings.model:
        config.model = env_settings.model
    if env_settings.provider:
        config.provider = env_settings.provider
    if env_settings.log_level:
        config.log_level = env_settings.log_level

    return config


def create_default_config(path: Path | None = None) -> None:
    """Create a default configuration file."""
    if path is None:
        path = get_global_config_path()

    path.parent.mkdir(parents=True, exist_ok=True)

    default_config = '''# FmusCoder Configuration
# Place this file at ~/.config/fmuscoder/config.toml (global)
# or ./.fmuscoder/config.toml (project-specific)

# Default settings
default_agent = "code"
log_level = "INFO"

# Model configuration (defaults to Google Gemini)
model = "gemini-2.5-flash"
provider = "google"
temperature = 0.7
# max_tokens = 4096

# API Key Management (OmniCoder-style)
# Set to true to auto-load API keys from ~/PROVIDER_API_KEYS.json files
auto_api_keys = true

# Optional: Override default key file locations
# [api_key_files]
# google = "~/GOOGLE_GEMINI_API_KEYS.json"
# groq = "~/GROQ_API_KEYS.json"
# openai = "~/OPENAI_API_KEYS.json"
# anthropic = "~/ANTHROPIC_API_KEYS.json"

# Provider settings (used as fallback if auto_api_keys is false or no key files found)
[providers.google]
api_key = ""  # Loaded from ~/GOOGLE_GEMINI_API_KEYS.json by default
default_model = "gemini-2.5-flash"

[providers.groq]
api_key = ""  # Loaded from ~/GROQ_API_KEYS.json by default
default_model = "llama-3.3-70b-versatile"

[providers.anthropic]
api_key = ""
default_model = "claude-sonnet-4-20250514"

# OpenAI is optional - uncomment if needed
# [providers.openai]
# api_key = ""
# default_model = "gpt-4o-mini"

[providers.google]
api_key = ""
default_model = "gemini-2.5-flash"

[providers.deepseek]
api_key = ""
base_url = "https://api.deepseek.com/v1"
default_model = "deepseek-chat"

# Agent definitions
[agents.code]
name = "code"
description = "Default coding agent"
system_prompt = """You are an expert software engineer. Help the user write, edit, and understand code.
Always think step by step and explain your reasoning.
Use the available tools to read files, make edits, and run commands."""
max_iterations = 30

[[agents.code.permissions]]
tool = "*"
action = "allow"

[agents.plan]
name = "plan"
description = "Planning mode - no file edits"
system_prompt = "You are a planning assistant. Help users plan their work without making any changes."
max_iterations = 10

[[agents.plan.permissions]]
tool = "read"
action = "allow"

[[agents.plan.permissions]]
tool = "bash"
action = "allow"

[[agents.plan.permissions]]
tool = "write"
action = "deny"

[[agents.plan.permissions]]
tool = "edit"
action = "deny"

# Tool settings
[tools]
timeout = 60
max_output_size = 100000
# allowed_commands = ["git", "npm", "pip"]
# blocked_commands = ["rm -rf /"]

# Allow access to additional directories outside working_dir
# extra_allowed_dirs = ["C:/hapus", "D:/projects", "~/Documents"]

# Session settings
session_dir = "~/.fmuscoder/sessions"

# UI settings
interactive = true
show_token_usage = true
'''

    with open(path, "w") as f:
        f.write(default_config)

    logger.info(f"Created default config at {path}")


# Global config instance
_config: Config | None = None


def get_config() -> Config:
    """Get the global configuration instance."""
    global _config
    if _config is None:
        _config = load_config()
    return _config


def reload_config() -> Config:
    """Reload configuration from disk."""
    global _config
    _config = load_config()
    return _config


def save_config(config: Config | None = None, path: Path | None = None) -> None:
    """Save configuration to file.

    Args:
        config: Config to save (defaults to current global config)
        path: Path to save to (defaults to global config path)
    """
    if config is None:
        config = get_config()

    if path is None:
        path = get_global_config_path()

    # Ensure directory exists
    path.parent.mkdir(parents=True, exist_ok=True)

    # Build TOML content manually (no tomli_w dependency)
    lines = [
        "# FmusCoder Configuration",
        "",
        "# Core settings",
        f'default_agent = "{config.default_agent}"',
        f'log_level = "{config.log_level}"',
        "",
        "# Model settings",
        f'model = "{config.model}"',
        f'provider = "{config.provider}"',
        f"temperature = {config.temperature}",
    ]

    if config.max_tokens:
        lines.append(f"max_tokens = {config.max_tokens}")
    else:
        lines.append("# max_tokens = 4096")

    lines.extend(
        [
            "",
            "# API Key Management",
            f"auto_api_keys = {str(config.auto_api_keys).lower()}",
            "",
            "# Tool settings",
            "[tools]",
            f"timeout = {config.tools.timeout}",
            f"max_output_size = {config.tools.max_output_size}",
        ]
    )

    # Write file
    with open(path, "w") as f:
        f.write("\n".join(lines))

    logger.debug(f"Saved config to {path}")


# Global config sources tracker
_config_sources: list[ConfigSource] = []


def get_config_sources() -> list[ConfigSource]:
    """Get the list of config sources that were loaded."""
    return list(_config_sources)
