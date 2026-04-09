"""OpenRouter provider implementation - OpenAI compatible."""

from fmuscoder.providers.openai import OpenAIProvider


class OpenRouterProvider(OpenAIProvider):
    """OpenRouter API provider (OpenAI compatible)."""

    DEFAULT_MODEL = "openai/gpt-4o-mini"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(
            api_key=api_key,
            base_url=base_url or "https://openrouter.ai/v1",
        )
