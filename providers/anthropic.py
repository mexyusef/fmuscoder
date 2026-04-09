"""Anthropic provider implementation."""

import json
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


class AnthropicProvider(BaseProvider):
    """Anthropic Claude API provider."""

    DEFAULT_MODEL = "claude-sonnet-4-20250514"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(api_key, base_url)
        self._client = None

    def _get_client(self) -> Any:
        """Get or create Anthropic client."""
        if self._client is None:
            try:
                from anthropic import AsyncAnthropic
            except ImportError:
                raise ImportError(
                    "Anthropic package not installed. "
                    "Install with: pip install fmuscoder[anthropic]"
                )

            self._client = AsyncAnthropic(
                api_key=self.api_key,
                base_url=self.base_url,
            )
        return self._client

    def _convert_messages(self, messages: list[Message]) -> tuple[str | None, list[dict]]:
        """Convert internal messages to Anthropic format.

        Returns:
            Tuple of (system_prompt, messages)
        """
        system_prompt = None
        anthropic_messages = []

        for msg in messages:
            if msg.role == "system":
                system_prompt = msg.content
            elif msg.role == "user":
                anthropic_messages.append(
                    {
                        "role": "user",
                        "content": msg.content or "",
                    }
                )
            elif msg.role == "assistant":
                content = []
                if msg.content:
                    content.append({"type": "text", "text": msg.content})

                if msg.tool_calls:
                    for tc in msg.tool_calls:
                        content.append(
                            {
                                "type": "tool_use",
                                "id": tc["id"],
                                "name": tc["name"],
                                "input": tc["arguments"],
                            }
                        )

                anthropic_messages.append(
                    {
                        "role": "assistant",
                        "content": content,
                    }
                )
            elif msg.role == "tool":
                anthropic_messages.append(
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": msg.tool_call_id,
                                "content": msg.content or "",
                            }
                        ],
                    }
                )

        return system_prompt, anthropic_messages

    def _convert_tools(self, tools: list[dict] | None) -> list[dict] | None:
        """Convert tool schemas to Anthropic format."""
        if not tools:
            return None

        return [
            {
                "name": tool["function"]["name"],
                "description": tool["function"]["description"],
                "input_schema": tool["function"]["parameters"],
            }
            for tool in tools
        ]

    def _extract_tool_calls(self, content: list) -> list[ToolCall]:
        """Extract tool calls from Anthropic response content."""
        tool_calls = []

        for block in content:
            if block.type == "tool_use":
                tool_calls.append(
                    ToolCall(
                        id=block.id,
                        name=block.name,
                        arguments=block.input,
                    )
                )

        return tool_calls

    async def complete(
        self,
        messages: list[Message],
        model: str,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """Get completion from Anthropic."""
        client = self._get_client()

        system_prompt, anthropic_messages = self._convert_messages(messages)
        anthropic_tools = self._convert_tools(tools)

        params: dict[str, Any] = {
            "model": model,
            "messages": anthropic_messages,
            "temperature": temperature,
            "max_tokens": max_tokens or 4096,
        }

        if system_prompt:
            params["system"] = system_prompt

        if anthropic_tools:
            params["tools"] = anthropic_tools

        params.update(kwargs)

        try:
            response = await client.messages.create(**params)

            # Extract text content
            content = None
            for block in response.content:
                if block.type == "text":
                    content = block.text
                    break

            tool_calls = self._extract_tool_calls(response.content)

            usage = {
                "prompt_tokens": response.usage.input_tokens,
                "completion_tokens": response.usage.output_tokens,
                "total_tokens": response.usage.input_tokens + response.usage.output_tokens,
            }

            return LLMResponse(
                content=content,
                tool_calls=tool_calls,
                usage=usage,
                finish_reason=response.stop_reason,
            )

        except Exception as e:
            logger.error(f"Anthropic API error: {e}")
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
        """Stream completion from Anthropic."""
        client = self._get_client()

        system_prompt, anthropic_messages = self._convert_messages(messages)
        anthropic_tools = self._convert_tools(tools)

        params: dict[str, Any] = {
            "model": model,
            "messages": anthropic_messages,
            "temperature": temperature,
            "max_tokens": max_tokens or 4096,
            "stream": True,
        }

        if system_prompt:
            params["system"] = system_prompt

        if anthropic_tools:
            params["tools"] = anthropic_tools

        params.update(kwargs)

        try:
            tool_calls_buffer: dict[str, dict] = {}

            async with client.messages.stream(**params) as stream:
                async for event in stream:
                    if event.type == "content_block_delta":
                        if hasattr(event.delta, "text"):
                            yield LLMStreamChunk(content=event.delta.text)
                    elif event.type == "content_block_start":
                        # Handle tool_use blocks
                        if (
                            hasattr(event, "content_block")
                            and event.content_block.type == "tool_use"
                        ):
                            block = event.content_block
                            tool_calls_buffer[block.id] = {
                                "id": block.id,
                                "name": block.name,
                                "arguments": block.input if hasattr(block, "input") else {},
                            }
                    elif event.type == "message_stop":
                        # Yield any tool calls before finishing
                        if tool_calls_buffer:
                            yield LLMStreamChunk(
                                tool_calls=[
                                    ToolCall(
                                        id=tc["id"],
                                        name=tc["name"],
                                        arguments=tc["arguments"],
                                    )
                                    for tc in tool_calls_buffer.values()
                                ]
                            )
                        yield LLMStreamChunk(is_finished=True)

        except Exception as e:
            logger.error(f"Anthropic streaming error: {e}")
            raise

    def count_tokens(self, messages: list[Message], model: str) -> int:
        """Rough token count for Anthropic."""
        total = 0
        for msg in messages:
            if msg.content:
                # Anthropic uses ~4 chars per token on average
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
        return True
