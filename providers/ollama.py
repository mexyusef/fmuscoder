"""Ollama provider implementation."""

from typing import Any, AsyncIterator

import structlog

from fmuscoder.providers.base import (
    BaseProvider,
    LLMResponse,
    LLMStreamChunk,
    Message,
    ToolCall,
)

logger = structlog.get_logger()


class OllamaProvider(BaseProvider):
    """Ollama local LLM provider."""

    DEFAULT_MODEL = "llama3.2"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(api_key, base_url)
        self._base_url = base_url or "http://localhost:11434"

    def _get_client(self) -> Any:
        """Get or create httpx client."""
        if not hasattr(self, "_client"):
            import httpx

            self._client = httpx.AsyncClient(base_url=self._base_url, timeout=120.0)
        return self._client

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """Convert messages to Ollama format."""
        result = []
        for msg in messages:
            if msg.role == "tool":
                continue  # Skip tool messages for now
            result.append(
                {
                    "role": msg.role,
                    "content": msg.content,
                }
            )
        return result

    async def complete(
        self,
        messages: list[Message],
        model: str,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """Get completion from Ollama."""
        client = self._get_client()

        ollama_messages = self._convert_messages(messages)

        payload: dict[str, Any] = {
            "model": model,
            "messages": ollama_messages,
            "temperature": temperature,
            "stream": False,
        }

        if max_tokens:
            payload["num_predict"] = max_tokens

        try:
            response = await client.post("/api/chat", json=payload)
            response.raise_for_status()
            data = response.json()

            content = data.get("message", {}).get("content", "")
            finish_reason = "stop" if data.get("done", False) else None

            return LLMResponse(
                content=content,
                tool_calls=[],
                usage={},
                finish_reason=finish_reason,
            )

        except Exception as e:
            logger.error(f"Ollama API error: {e}")
            raise

    async def stream(
        self,
        messages: list[Message],
        model: str,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Stream completion from Ollama."""
        client = self._get_client()

        ollama_messages = self._convert_messages(messages)

        payload: dict[str, Any] = {
            "model": model,
            "messages": ollama_messages,
            "temperature": temperature,
            "stream": True,
        }

        if max_tokens:
            payload["num_predict"] = max_tokens

        try:
            async with client.stream("POST", "/api/chat", json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if line.strip():
                        import json

                        data = json.loads(line)
                        if "message" in data:
                            content = data["message"].get("content", "")
                            yield LLMStreamChunk(
                                content=content,
                                is_finished=data.get("done", False),
                            )

        except Exception as e:
            logger.error(f"Ollama streaming error: {e}")
            raise

    def count_tokens(self, messages: list[Message], model: str) -> int:
        """Count tokens - rough estimate."""
        total = 0
        for msg in messages:
            if msg.content:
                total += len(msg.content) // 4
        return total

    def get_default_model(self) -> str:
        """Get default model."""
        return self.DEFAULT_MODEL

    def supports_tools(self) -> bool:
        """Check if tools are supported."""
        return False  # Ollama doesn't support tools yet

    def supports_streaming(self) -> bool:
        """Check if streaming is supported."""
        return True
