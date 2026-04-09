"""SambaNova provider implementation - OpenAI compatible."""

from fmuscoder.providers.openai import OpenAIProvider


class SambaNovaProvider(OpenAIProvider):
    """SambaNova API provider (OpenAI compatible)."""

    DEFAULT_MODEL = "Meta-Llama-3.1-70B-Instruct"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(
            api_key=api_key,
            base_url=base_url or "https://api.sambanova.ai/v1",
        )
