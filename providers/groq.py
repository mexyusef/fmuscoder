"""Groq provider implementation - fast inference."""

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


class GroqProvider(BaseProvider):
    """Groq API provider - extremely fast inference."""

    DEFAULT_MODEL = "llama-3.3-70b-versatile"

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        super().__init__(api_key, base_url)
        self._client = None

    def _get_client(self) -> Any:
        """Get or create Groq client."""
        if self._client is None:
            try:
                from groq import AsyncGroq
            except ImportError:
                raise ImportError(
                    "Groq package not installed. " "Install with: pip install fmuscoder[groq]"
                )

            base_url = self.base_url or "https://api.groq.com"
            if base_url.endswith("/openai/v1"):
                base_url = base_url[: -len("/openai/v1")]

            self._client = AsyncGroq(
                api_key=self.api_key,
                base_url=base_url,
            )
        return self._client

    def _convert_messages(self, messages: list[Message]) -> list[dict]:
        """Convert internal messages to OpenAI format (Groq is compatible)."""
        result = []
        for msg in messages:
            groq_msg: dict[str, Any] = {"role": msg.role}

            if msg.content:
                groq_msg["content"] = msg.content

            if msg.tool_calls:
                groq_msg["tool_calls"] = [
                    {
                        "id": tc["id"],
                        "type": "function",
                        "function": {
                            "name": tc["name"],
                            "arguments": json.dumps(tc["arguments"]),
                        },
                    }
                    for tc in msg.tool_calls
                ]

            if msg.tool_call_id:
                groq_msg["tool_call_id"] = msg.tool_call_id

            if msg.name:
                groq_msg["name"] = msg.name

            result.append(groq_msg)

        return result

    def _convert_tools(self, tools: list[dict] | None) -> list[dict] | None:
        """Convert tool schemas to Groq format."""
        if not tools:
            return None

        return [
            {
                "type": "function",
                "function": {
                    "name": tool["function"]["name"],
                    "description": tool["function"]["description"],
                    "parameters": tool["function"]["parameters"],
                },
            }
            for tool in tools
        ]

    def _should_retry_no_tools(self, error: Exception) -> bool:
        message = str(error).lower()
        return (
            "failed_generation" in message
            or "failed to call a function" in message
            or "tool call validation failed" in message
        )

    def _extract_tool_calls(self, response: Any) -> list[ToolCall]:
        """Extract tool calls from Groq response."""
        tool_calls = []

        if hasattr(response.choices[0].message, "tool_calls"):
            for tc in response.choices[0].message.tool_calls or []:
                try:
                    args = json.loads(tc.function.arguments)
                except json.JSONDecodeError:
                    args = {}

                tool_calls.append(
                    ToolCall(
                        id=tc.id,
                        name=tc.function.name,
                        arguments=args,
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
        """Get completion from Groq."""
        client = self._get_client()

        groq_messages = self._convert_messages(messages)
        groq_tools = self._convert_tools(tools)

        params: dict[str, Any] = {
            "model": model,
            "messages": groq_messages,
            "temperature": temperature,
        }

        if max_tokens:
            params["max_tokens"] = max_tokens

        if groq_tools:
            params["tools"] = groq_tools
            params["tool_choice"] = "auto"

        params.update(kwargs)

        try:
            response = await client.chat.completions.create(**params)

            content = response.choices[0].message.content
            tool_calls = self._extract_tool_calls(response)

            usage = {}
            if hasattr(response, "usage"):
                usage = {
                    "prompt_tokens": response.usage.prompt_tokens,
                    "completion_tokens": response.usage.completion_tokens,
                    "total_tokens": response.usage.total_tokens,
                }

            return LLMResponse(
                content=content,
                tool_calls=tool_calls,
                usage=usage,
                finish_reason=response.choices[0].finish_reason,
            )

        except Exception as e:
            if groq_tools and self._should_retry_no_tools(e):
                logger.warning("Groq tool call failed; retrying with tool_choice=none")
                params["tool_choice"] = "none"
                response = await client.chat.completions.create(**params)

                content = response.choices[0].message.content
                usage = {}
                if hasattr(response, "usage"):
                    usage = {
                        "prompt_tokens": response.usage.prompt_tokens,
                        "completion_tokens": response.usage.completion_tokens,
                        "total_tokens": response.usage.total_tokens,
                    }

                return LLMResponse(
                    content=content,
                    tool_calls=[],
                    usage=usage,
                    finish_reason=response.choices[0].finish_reason,
                )

            logger.error(f"Groq API error: {e}")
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
        """Stream completion from Groq."""
        client = self._get_client()

        groq_messages = self._convert_messages(messages)
        groq_tools = self._convert_tools(tools)

        params: dict[str, Any] = {
            "model": model,
            "messages": groq_messages,
            "temperature": temperature,
            "stream": True,
        }

        if max_tokens:
            params["max_tokens"] = max_tokens

        if groq_tools:
            params["tools"] = groq_tools
            params["tool_choice"] = "auto"

        params.update(kwargs)

        try:
            stream = await client.chat.completions.create(**params)

            async for chunk in stream:
                delta = chunk.choices[0].delta

                content = delta.content
                tool_calls = None

                if hasattr(delta, "tool_calls") and delta.tool_calls:
                    tool_calls = []
                    for tc in delta.tool_calls:
                        try:
                            args = json.loads(tc.function.arguments)
                        except (json.JSONDecodeError, AttributeError):
                            args = {}

                        tool_calls.append(
                            ToolCall(
                                id=tc.id or "",
                                name=tc.function.name or "",
                                arguments=args,
                            )
                        )

                yield LLMStreamChunk(
                    content=content,
                    tool_calls=tool_calls,
                    is_finished=chunk.choices[0].finish_reason is not None,
                )

        except Exception as e:
            if groq_tools and self._should_retry_no_tools(e):
                logger.warning("Groq tool call failed; retrying with tool_choice=none")
                params["tool_choice"] = "none"
                stream = await client.chat.completions.create(**params)

                async for chunk in stream:
                    delta = chunk.choices[0].delta
                    content = delta.content
                    yield LLMStreamChunk(
                        content=content,
                        tool_calls=None,
                        is_finished=chunk.choices[0].finish_reason is not None,
                    )
                return

            logger.error(f"Groq streaming error: {e}")
            raise

    def count_tokens(self, messages: list[Message], model: str) -> int:
        """Rough token count."""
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
        return True
