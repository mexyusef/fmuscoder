"""Groq STT provider - uses Whisper model via Groq API."""

from typing import Any

import httpx
import structlog

from fmuscoder.providers.stt import STTProvider

logger = structlog.get_logger()


class GroqSTTProvider(STTProvider):
    """Groq Whisper STT provider."""

    DEFAULT_MODEL = "whisper-large-v3-turbo"

    def __init__(self, api_key: str | None = None) -> None:
        self.api_key = api_key
        self.base_url = "https://api.groq.com/openai/v1"

    async def transcribe(self, audio_path: str, model: str | None = None, **kwargs: Any) -> str:
        """Transcribe audio using Groq Whisper API."""
        import os

        model = model or self.DEFAULT_MODEL

        headers = {
            "Authorization": f"Bearer {self.api_key}",
        }

        files = None
        data = {
            "model": model,
        }

        if audio_path.startswith(("http://", "https://")):
            data["file"] = audio_path
        else:
            if not os.path.exists(audio_path):
                raise FileNotFoundError(f"Audio file not found: {audio_path}")

            with open(audio_path, "rb") as f:
                files = {"file": (os.path.basename(audio_path), f, "audio/mpeg")}
                async with httpx.AsyncClient() as client:
                    response = await client.post(
                        f"{self.base_url}/audio/transcriptions",
                        headers=headers,
                        files=files,
                        data=data,
                        timeout=60.0,
                    )

        if response.status_code != 200:
            raise Exception(f"STT error: {response.text}")

        result = response.json()
        return result.get("text", "")
