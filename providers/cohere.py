"""Cohere provider implementation."""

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


class CohereProvider(BaseProvider):
    """Cohere API provider."""

    DEFAULT_MODEL = "command-r-plus"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(api_key, base_url)
        self._client = None

    def _get_client(self) -> Any:
        """Get or create Cohere client."""
        if self._client is None:
            try:
                from cohere import AsyncClient
            except ImportError:
                raise ImportError("Cohere package not installed. Install with: pip install cohere")

            self._client = AsyncClient(
                api_key=self.api_key,
            )
        return self._client

    async def complete(
        self,
        messages: list[Message],
        model: str,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """Get completion from Cohere."""
        client = self._get_client()

        # Convert messages to Cohere format
        chat_history = []
        for msg in messages[:-1]:
            if msg.role == "user":
                chat_history.append({"role": "USER", "message": msg.content or ""})
            elif msg.role == "assistant":
                chat_history.append({"role": "CHATBOT", "message": msg.content or ""})

        last_msg = messages[-1] if messages else None

        try:
            response = await client.chat(
                model=model,
                message=last_msg.content or "",
                chat_history=chat_history,
                temperature=temperature,
                max_tokens=max_tokens,
                tools=tools,
            )

            content = response.text
            tool_calls = []

            if hasattr(response, "tool_calls") and response.tool_calls:
                for tc in response.tool_calls:
                    tool_calls.append(
                        ToolCall(
                            id=tc.id,
                            name=tc.function.name,
                            arguments=tc.function.arguments,
                        )
                    )

            return LLMResponse(
                content=content,
                tool_calls=tool_calls,
                usage={},
                finish_reason="stop",
            )

        except Exception as e:
            logger.error(f"Cohere API error: {e}")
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
        """Stream completion from Cohere."""
        # Cohere doesn't support streaming in the same way, yield a single chunk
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
        return True

    def supports_streaming(self) -> bool:
        """Check if streaming is supported."""
        return False
