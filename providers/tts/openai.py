"""OpenAI TTS provider."""

from typing import Any

import structlog

from fmuscoder.providers.tts import TTSProvider

logger = structlog.get_logger()


class OpenAITTSProvider(TTSProvider):
    """OpenAI TTS provider."""

    VOICES = ["alloy", "echo", "fable", "onyx", "nova", "shimmer"]
    DEFAULT_VOICE = "alloy"
    DEFAULT_MODEL = "tts-1"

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

    async def speak(
        self, text: str, voice: str = "alloy", model: str = "tts-1", **kwargs: Any
    ) -> bytes:
        """Convert text to speech using OpenAI TTS."""
        client = self._get_client()

        response = await client.audio.speech.create(
            model=model,
            voice=voice,
            input=text,
        )

        return response.content
