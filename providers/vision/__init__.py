"""Vision/image analysis providers."""

from __future__ import annotations

import abc
from typing import Any


class VisionProvider(abc.ABC):
    """Base class for vision/image analysis providers."""

    @abc.abstractmethod
    async def analyze_images(self, images: list[str], prompt: str, **kwargs: Any) -> str:
        """Analyze images and return description.

        Args:
            images: List of image URLs or file paths
            prompt: Question about the images
            **kwargs: Additional provider-specific parameters

        Returns:
            Analysis result
        """
        raise NotImplementedError
