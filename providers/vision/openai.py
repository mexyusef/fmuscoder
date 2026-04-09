"""OpenAI Vision provider."""

import base64
from pathlib import Path
from typing import Any

import structlog

from fmuscoder.providers.vision import VisionProvider

logger = structlog.get_logger()


class OpenAIVisionProvider(VisionProvider):
    """OpenAI Vision provider."""

    DEFAULT_MODEL = "gpt-4o"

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

    def _load_image(self, image_path: str) -> dict:
        """Load image as base64 or URL."""
        if image_path.startswith(("http://", "https://")):
            return {"type": "image_url", "image_url": {"url": image_path}}

        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"Image not found: {image_path}")

        with open(path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("utf-8")

        return {
            "type": "image_url",
            "image_url": {"url": f"data:image/{path.suffix[1:]};base64,{b64}"},
        }

    async def analyze_images(
        self, images: list[str], prompt: str, model: str | None = None, **kwargs: Any
    ) -> str:
        """Analyze images using OpenAI Vision."""
        client = self._get_client()
        model = model or self.DEFAULT_MODEL

        content = [{"type": "text", "text": prompt}]

        for img in images:
            content.append(self._load_image(img))

        response = await client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": content}],
            max_tokens=4096,
        )

        return response.choices[0].message.content or ""
