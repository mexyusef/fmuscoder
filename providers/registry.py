"""Provider registry for managing LLM providers."""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from fmuscoder.config.loader import get_config

if TYPE_CHECKING:
    from fmuscoder.providers.base import BaseProvider

logger = structlog.get_logger()


class ProviderRegistry:
    """Registry for managing LLM providers.

    This is a singleton that handles provider registration and selection.
    """

    _instance: ProviderRegistry | None = None

    def __new__(cls) -> ProviderRegistry:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._providers: dict[str, BaseProvider] = {}
        return cls._instance

    def register(self, name: str, provider: BaseProvider) -> None:
        """Register a provider.

        Args:
            name: Provider name
            provider: Provider instance
        """
        self._providers[name] = provider
        logger.debug(f"Registered provider: {name}")

    def get(
        self,
        name: str | None = None,
        refresh: bool = False,
        api_key: str | None = None,
        key_name: str | None = None,
    ) -> BaseProvider:
        """Get a provider by name.

        Args:
            name: Provider name, or None to use default from config

        Returns:
            Provider instance

        Raises:
            ValueError: If provider is not found
        """
        if name is None:
            config = get_config()
            name = config.provider

        # Lazy initialization of built-in providers
        if refresh or name not in self._providers:
            self._init_provider(name, api_key=api_key, key_name=key_name)

        provider = self._providers.get(name)
        if provider is None:
            raise ValueError(f"Provider '{name}' not found")

        return provider

    def _init_provider(
        self,
        name: str,
        api_key: str | None = None,
        key_name: str | None = None,
    ) -> None:
        """Initialize a built-in provider with API key rotation."""
        config = get_config()
        provider_config = config.providers.get(name, {})

        # Try to get API key from rotation system first
        from fmuscoder.core.key_rotation import get_key

        selected_api_key = api_key or get_key(name)

        # Fallback to config if rotation system has no keys
        if not selected_api_key and hasattr(provider_config, "api_key"):
            selected_api_key = provider_config.api_key

        base_url = provider_config.base_url if hasattr(provider_config, "base_url") else None

        provider_map = {
            "openai": ("fmuscoder.providers.openai", "OpenAIProvider"),
            "anthropic": ("fmuscoder.providers.anthropic", "AnthropicProvider"),
            "groq": ("fmuscoder.providers.groq", "GroqProvider"),
            "google": ("fmuscoder.providers.google", "GoogleProvider"),
            "deepseek": ("fmuscoder.providers.openai", "OpenAIProvider"),  # OpenAI compatible
            "cerebras": ("fmuscoder.providers.openai", "OpenAIProvider"),  # OpenAI compatible
            "mistral": ("fmuscoder.providers.openai", "OpenAIProvider"),  # OpenAI compatible
            # New providers from OmniCoder parity
            "ollama": ("fmuscoder.providers.ollama", "OllamaProvider"),
            "openrouter": ("fmuscoder.providers.openrouter", "OpenRouterProvider"),
            "sambanova": ("fmuscoder.providers.sambanova", "SambaNovaProvider"),
            "hyperbolic": ("fmuscoder.providers.hyperbolic", "HyperbolicProvider"),
            "huggingface": ("fmuscoder.providers.huggingface", "HuggingFaceProvider"),
            "cohere": ("fmuscoder.providers.cohere", "CohereProvider"),
            "minimax": ("fmuscoder.providers.minimax", "MiniMaxProvider"),
        }

        if name in provider_map:
            module_path, class_name = provider_map[name]
            try:
                module = __import__(module_path, fromlist=[class_name])
                provider_class = getattr(module, class_name)

                # Set base_url for compatible providers
                if name == "deepseek":
                    base_url = base_url or "https://api.deepseek.com/v1"
                elif name == "cerebras":
                    base_url = base_url or "https://api.cerebras.ai/v1"
                elif name == "mistral":
                    base_url = base_url or "https://api.mistral.ai/v1"

                provider = provider_class(api_key=selected_api_key, base_url=base_url)
                setattr(provider, "_fmus_key_name", key_name)
                self.register(name, provider)
            except ImportError as e:
                logger.error(f"Failed to import provider {name}: {e}")
                raise ValueError(f"Provider '{name}' not available. Install required dependencies.")
        else:
            logger.warning(f"Unknown provider: {name}")
            raise ValueError(
                f"Provider '{name}' not found. Available: {', '.join(provider_map.keys())}"
            )

    def list_providers(self) -> list[str]:
        """List all registered provider names."""
        return list(self._providers.keys())


def get_provider_registry() -> ProviderRegistry:
    """Get the global provider registry."""
    return ProviderRegistry()


def get_provider(
    name: str | None = None,
    refresh: bool = False,
    api_key: str | None = None,
    key_name: str | None = None,
) -> "BaseProvider":
    """Get a provider by name (convenience function)."""
    return get_provider_registry().get(
        name,
        refresh=refresh,
        api_key=api_key,
        key_name=key_name,
    )
