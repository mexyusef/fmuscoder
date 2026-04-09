"""Text-to-speech providers."""

from __future__ import annotations

import abc
from typing import Any


class TTSProvider(abc.ABC):
    """Base class for text-to-speech providers."""

    @abc.abstractmethod
    async def speak(self, text: str, **kwargs: Any) -> bytes:
        """Convert text to speech.

        Args:
            text: Text to convert to speech
            **kwargs: Additional provider-specific parameters

        Returns:
            Audio bytes
        """
        raise NotImplementedError
