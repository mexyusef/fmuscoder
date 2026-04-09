"""OpenAI Image generation provider."""

from typing import Any

import structlog

from fmuscoder.providers.image_gen import ImageGenProvider, ImageResult

logger = structlog.get_logger()


class OpenAIImageGenProvider(ImageGenProvider):
    """OpenAI DALL-E image generation provider."""

    DEFAULT_MODEL = "dall-e-3"
    SIZES = ["1024x1024", "1024x1792", "1792x1024"]
    DEFAULT_SIZE = "1024x1024"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key
        self._client = None

    def _get_client(self) -> Any:
        if self._client is None:
            try:
                from openai import AsyncOpenAI
            except ImportError:
                raise ImportError(
                    "OpenAI package not installed. Install with: pip install fmuscoder[openai]"
                )
            self._client = AsyncOpenAI(api_key=self.api_key)
        return self._client

    async def generate_image(
        self,
        prompt: str,
        model: str = "dall-e-3",
        size: str = "1024x1024",
        quality: str = "standard",
        **kwargs: Any,
    ) -> ImageResult:
        """Generate image using OpenAI DALL-E."""
        client = self._get_client()

        response = await client.images.generate(
            model=model,
            prompt=prompt,
            size=size,
            quality=quality,
            n=1,
        )

        data = response.data[0]
        return ImageResult(
            url=data.url,
            revised_prompt=data.revised_prompt,
        )
