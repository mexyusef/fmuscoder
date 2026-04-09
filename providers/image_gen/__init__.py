"""Image generation providers."""

from __future__ import annotations

import abc
from dataclasses import dataclass
from typing import Any


@dataclass
class ImageResult:
    """Result of image generation."""

    url: str | None = None
    revised_prompt: str | None = None
    b64_json: str | None = None


class ImageGenProvider(abc.ABC):
    """Base class for image generation providers."""

    @abc.abstractmethod
    async def generate_image(self, prompt: str, **kwargs: Any) -> ImageResult:
        """Generate an image from a text prompt.

        Args:
            prompt: Text description of the image
            **kwargs: Additional provider-specific parameters

        Returns:
            ImageResult with URL or base64 image
        """
        raise NotImplementedError
