"""API Key management with rotation and tracking.

Inspired by OmniCoder's multi-key rotation system.
Supports loading multiple API keys from JSON files with LRU rotation.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog

from fmuscoder.config.loader import get_config

logger = structlog.get_logger()

# Default key file mappings (provider -> filename pattern)
DEFAULT_KEY_FILES: dict[str, str] = {
    "google": "~/GOOGLE_GEMINI_API_KEYS.json",
    "groq": "~/GROQ_API_KEYS.json",
    "openai": "~/OPENAI_API_KEYS.json",
    "anthropic": "~/ANTHROPIC_API_KEYS.json",
    "deepseek": "~/DEEPSEEK_API_KEYS.json",
    "cerebras": "~/CEREBRAS_API_KEYS.json",
    "cohere": "~/COHERE_API_KEYS.json",
    "mistral": "~/MISTRAL_API_KEYS.json",
    "minimax": "~/MINIMAX_API_KEYS.json",
    "openrouter": "~/OPENROUTER_API_KEYS.json",
    "huggingface": "~/HUGGINGFACE_API_KEYS.json",
    "hyperbolic": "~/HYPERBOLIC_API_KEYS.json",
    "fireworks": "~/FIREWORKS_API_KEYS.json",
    "sambanova": "~/SAMBANOVA_API_KEYS.json",
    "together": "~/TOGETHER_API_KEYS.json",
    "xai": "~/XAI_API_KEYS.json",
    "glhf": "~/GLHF_API_KEYS.json",
    "a4f": "~/A4F_API_KEYS.json",
    "novita": "~/NOVITA_API_KEYS.json",
    "nebius": "~/NEBIUSAI_API_KEYS.json",
    "klusterai": "~/KLUSTERAI_API_KEYS.json",
    # Search providers
    "tavily": "~/TAVILY_API_KEYS.json",
    "brave": "~/BRAVE_API_KEYS.json",
    "serper": "~/SERPER_API_KEYS.json",
}

MAX_ERRORS = 3  # Mark key invalid after this many errors


@dataclass
class ApiKeyInfo:
    """Information about an API key."""

    name: str
    key: str
    provider: str = ""
    last_used: int = 0
    error_count: int = 0
    is_valid: bool = True
    uses: int = 0
    total_requests: int = 0
    success_count: int = 0
    last_validated: int = 0
    login: str = ""
    signup: str = ""
    meta: dict = field(default_factory=dict)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ApiKeyInfo":
        """Create from dictionary."""
        return cls(
            name=data.get("name", "unnamed"),
            key=data.get("key", ""),
            provider=data.get("provider", ""),
            last_used=data.get("last_used", 0),
            error_count=data.get("error_count", 0),
            is_valid=data.get("is_valid", True),
            uses=data.get("uses", 0),
            total_requests=data.get("total_requests", 0),
            success_count=data.get("success_count", 0),
            last_validated=data.get("last_validated", 0),
            login=data.get("login", ""),
            signup=data.get("signup", ""),
            meta=data.get("meta", {}),
        )

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary."""
        return {
            "name": self.name,
            "key": self.key,
            "provider": self.provider,
            "last_used": self.last_used,
            "error_count": self.error_count,
            "is_valid": self.is_valid,
            "uses": self.uses,
            "total_requests": self.total_requests,
            "success_count": self.success_count,
            "last_validated": self.last_validated,
            "login": self.login,
            "signup": self.signup,
            "meta": self.meta,
        }


class KeyRotator:
    """Manages API key rotation for a provider.

    Uses LRU (Least Recently Used) rotation to distribute load
    and track key health.
    """

    def __init__(self, provider: str) -> None:
        """Initialize key rotator for a provider.

        Args:
            provider: Provider name (e.g., "groq", "openai")
        """
        self.provider = provider
        self._keys: list[ApiKeyInfo] = []
        self._load_keys()

    def _load_keys(self) -> None:
        """Load keys from the key file."""
        config = get_config()

        # Check if auto_api_keys is enabled
        auto_keys = getattr(config, "auto_api_keys", True)
        if not auto_keys:
            # Try to load from config.providers
            provider_config = config.providers.get(self.provider, {})
            if hasattr(provider_config, "api_key") and provider_config.api_key:
                self._keys.append(
                    ApiKeyInfo(
                        name="default",
                        key=provider_config.api_key,
                        provider=self.provider,
                    )
                )
            return

        # Get key file path - check config first, then fall back to defaults
        key_file_path = None

        # Check if user has custom key file mapping in config
        if hasattr(config, "api_key_files") and config.api_key_files:
            key_file_path = config.api_key_files.get(self.provider)

        # Fall back to default key file mapping
        if not key_file_path:
            key_file_path = DEFAULT_KEY_FILES.get(self.provider)

        if not key_file_path:
            logger.debug(f"No key file mapping for provider: {self.provider}")
            return

        logger.debug(f"Looking for key file: {key_file_path} for provider: {self.provider}")

        # Expand path
        key_file = Path(key_file_path).expanduser()

        if not key_file.exists():
            logger.debug(f"Key file not found: {key_file}")
            return

        try:
            with open(key_file) as f:
                data = json.load(f)

            if isinstance(data, list):
                loaded = 0
                for item in data:
                    key_info = ApiKeyInfo.from_dict(item)
                    key_info.provider = self.provider
                    self._keys.append(key_info)
                    loaded += 1

                logger.info(f"Loaded {loaded} keys for {self.provider} from {key_file}")
            else:
                logger.warning(f"Key file {key_file} is not a list")

        except json.JSONDecodeError as e:
            logger.error(f"Invalid JSON in key file {key_file}: {e}")
        except Exception as e:
            logger.error(f"Failed to load keys for {self.provider}: {e}")

    def get_key(self) -> ApiKeyInfo | None:
        """Get the best available API key using LRU rotation.

        Returns:
            ApiKeyInfo or None if no valid keys
        """
        # Filter valid keys
        valid_keys = [k for k in self._keys if k.is_valid and k.error_count < MAX_ERRORS]

        if not valid_keys:
            logger.warning(f"No valid keys for {self.provider}")
            return None

        # Sort by last_used (oldest first = LRU)
        valid_keys.sort(key=lambda k: k.last_used)

        # Return the least recently used key
        return valid_keys[0]

    def mark_used(self, key_info: ApiKeyInfo) -> None:
        """Mark a key as used.

        Args:
            key_info: The key that was used
        """
        import time

        key_info.last_used = int(time.time())
        key_info.uses += 1
        key_info.total_requests += 1
        self._save_keys()

    def mark_error(self, key_info: ApiKeyInfo, error_msg: str = "") -> None:
        """Mark a key as having an error.

        Args:
            key_info: The key that had an error
            error_msg: Optional error message
        """
        key_info.error_count += 1
        key_info.total_requests += 1

        if key_info.error_count >= MAX_ERRORS:
            key_info.is_valid = False
            logger.warning(f"Key {key_info.name} marked invalid after {MAX_ERRORS} errors")

        self._save_keys()

    def mark_success(self, key_info: ApiKeyInfo) -> None:
        """Mark a key as successful.

        Args:
            key_info: The key that succeeded
        """
        import time

        key_info.success_count += 1
        key_info.total_requests += 1
        key_info.last_validated = int(time.time())
        self._save_keys()

    def _save_keys(self) -> None:
        """Save keys back to the file."""
        config = get_config()
        key_files = getattr(config, "api_key_files", DEFAULT_KEY_FILES)
        key_file_path = key_files.get(self.provider)

        if not key_file_path:
            key_file_path = DEFAULT_KEY_FILES.get(self.provider)

        if not key_file_path:
            return

        key_file = Path(key_file_path).expanduser()

        try:
            with open(key_file, "w") as f:
                json.dump([k.to_dict() for k in self._keys], f, indent=2)
        except Exception as e:
            logger.error(f"Failed to save keys for {self.provider}: {e}")

    def get_all_key_status(self) -> dict[str, Any]:
        """Get status of all keys for this provider.

        Returns:
            Dict with total, valid, invalid counts
        """
        total = len(self._keys)
        valid = sum(1 for k in self._keys if k.is_valid)
        invalid = total - valid

        return {
            "total": total,
            "valid": valid,
            "invalid": invalid,
            "keys": [
                {
                    "name": k.name,
                    "is_valid": k.is_valid,
                    "error_count": k.error_count,
                    "uses": k.uses,
                }
                for k in self._keys
            ],
        }

    def reload(self) -> None:
        """Reload keys from file (e.g., after adding new keys)."""
        self._keys = []
        self._load_keys()


# Global rotator cache
_rotators: dict[str, KeyRotator] = {}


def get_key_rotator(provider: str) -> KeyRotator:
    """Get the key rotator for a provider (singleton per provider).

    Args:
        provider: Provider name

    Returns:
        KeyRotator instance
    """
    if provider not in _rotators:
        _rotators[provider] = KeyRotator(provider)
    return _rotators[provider]


def get_key(provider: str) -> str | None:
    """Convenience function to get an API key for a provider.

    Args:
        provider: Provider name

    Returns:
        API key string or None
    """
    rotator = get_key_rotator(provider)
    key_info = rotator.get_key()
    if key_info:
        rotator.mark_used(key_info)
        return key_info.key
    return None


def get_key_candidates(provider: str) -> list[ApiKeyInfo]:
    """Get valid key candidates in LRU order for a provider."""
    rotator = get_key_rotator(provider)
    valid_keys = [k for k in rotator._keys if k.is_valid and k.error_count < MAX_ERRORS]
    valid_keys.sort(key=lambda k: k.last_used)
    return valid_keys


def mark_key_used(provider: str, key_name: str) -> None:
    """Mark a specific key as used."""
    rotator = get_key_rotator(provider)
    for key_info in rotator._keys:
        if key_info.name == key_name:
            rotator.mark_used(key_info)
            return


def mark_key_error(provider: str, error_msg: str = "") -> None:
    """Mark the most recently used key as having an error.

    Args:
        provider: Provider name
        error_msg: Optional error message
    """
    rotator = get_key_rotator(provider)
    # Find the key with highest last_used (most recent)
    if rotator._keys:
        most_recent = max(rotator._keys, key=lambda k: k.last_used)
        rotator.mark_error(most_recent, error_msg)


def mark_key_error_for(provider: str, key_name: str, error_msg: str = "") -> None:
    """Mark a specific key as having an error."""
    rotator = get_key_rotator(provider)
    for key_info in rotator._keys:
        if key_info.name == key_name:
            rotator.mark_error(key_info, error_msg)
            return


def get_all_provider_status() -> dict[str, dict]:
    """Get status of all providers.

    Returns:
        Dict mapping provider names to status dicts
    """
    result = {}
    for provider in DEFAULT_KEY_FILES.keys():
        rotator = get_key_rotator(provider)
        status = rotator.get_all_key_status()
        if status["total"] > 0:
            result[provider] = status
    return result
