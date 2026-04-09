"""Speech-to-text providers."""

from __future__ import annotations

import abc
from typing import Any


class STTProvider(abc.ABC):
    """Base class for speech-to-text providers."""

    @abc.abstractmethod
    async def transcribe(self, audio_path: str, **kwargs: Any) -> str:
        """Transcribe audio file to text.

        Args:
            audio_path: Path to audio file or URL
            **kwargs: Additional provider-specific parameters

        Returns:
            Transcribed text
        """
        raise NotImplementedError
