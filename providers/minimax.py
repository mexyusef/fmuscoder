"""MiniMax provider implementation."""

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


class MiniMaxProvider(BaseProvider):
    """MiniMax API provider."""

    DEFAULT_MODEL = "abab6.5s-chat"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(api_key, base_url)
        self._base_url = base_url or "https://api.minimax.chat/v1"

    def _get_headers(self) -> dict:
        """Get request headers."""
        return {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

    async def complete(
        self,
        messages: list[Message],
        model: str,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """Get completion from MiniMax."""
        import httpx

        # Convert messages to MiniMax format
        minimax_messages = []
        for msg in messages:
            minimax_messages.append(
                {
                    "role": msg.role,
                    "content": msg.content,
                }
            )

        payload: dict[str, Any] = {
            "model": model,
            "messages": minimax_messages,
            "temperature": temperature,
        }

        if max_tokens:
            payload["max_tokens"] = max_tokens

        if tools:
            payload["tools"] = tools

        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    f"{self._base_url}/text/chatcompletion_pro",
                    headers=self._get_headers(),
                    json=payload,
                    timeout=120.0,
                )
                response.raise_for_status()
                data = response.json()

                content = data.get("choices", [{}])[0].get("message", {}).get("content", "")
                finish_reason = data.get("choices", [{}])[0].get("finish_reason", "stop")

                return LLMResponse(
                    content=content,
                    tool_calls=[],
                    usage=data.get("usage", {}),
                    finish_reason=finish_reason,
                )

        except Exception as e:
            logger.error(f"MiniMax API error: {e}")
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
        """Stream completion from MiniMax."""
        # MiniMax doesn't support streaming, yield a single chunk
        response = await self.complete(messages, model, tools, temperature, max_tokens, **kwargs)
        yield LLMStreamChunk(content=response.content, is_finished=True)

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
        return False

    def supports_streaming(self) -> bool:
        """Check if streaming is supported."""
        return False
