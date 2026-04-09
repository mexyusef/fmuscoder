"""HuggingFace provider implementation - OpenAI compatible."""

from fmuscoder.providers.openai import OpenAIProvider


class HuggingFaceProvider(OpenAIProvider):
    """HuggingFace Inference API provider (OpenAI compatible)."""

    DEFAULT_MODEL = "meta-llama/Llama-3.3-70B-Instruct"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(
            api_key=api_key,
            base_url=base_url
            or "https://api-inference.huggingface.co/models/meta-llama/Llama-3.3-70B-Instruct/v1",
        )
