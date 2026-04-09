"""Hyperbolic provider implementation - OpenAI compatible."""

from fmuscoder.providers.openai import OpenAIProvider


class HyperbolicProvider(OpenAIProvider):
    """Hyperbolic API provider (OpenAI compatible)."""

    DEFAULT_MODEL = "meta-llama/Meta-Llama-3.1-70B-Instruct"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(
            api_key=api_key,
            base_url=base_url or "https://api.hyperbolic.xyz/v1",
        )
