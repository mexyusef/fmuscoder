"""LLM Provider abstraction for FmusCoder.

Supports multiple providers through a unified interface.
"""

from __future__ import annotations

import abc
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

from pydantic import BaseModel


class Message(BaseModel):
    """A chat message."""

    role: str  # "system", "user", "assistant", "tool"
    content: str | list[dict] | None = None  # str for text, list for multimodal
    tool_calls: list[dict] | None = None
    tool_call_id: str | None = None
    name: str | None = None  # For tool responses


@dataclass
class ToolCall:
    """A tool call from the LLM."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    """Response from an LLM."""

    content: str | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: dict[str, int] = field(default_factory=dict)
    finish_reason: str | None = None


@dataclass
class LLMStreamChunk:
    """A chunk of a streaming response."""

    content: str | None = None
    tool_calls: list[ToolCall] | None = None
    is_finished: bool = False


class BaseProvider(abc.ABC):
    """Base class for LLM providers.

    All providers must implement these methods to provide a consistent interface.
    """

    def __init__(self, api_key: str | None = None, base_url: str | None = None) -> None:
        """Initialize the provider.

        Args:
            api_key: API key for authentication
            base_url: Optional custom base URL for the API
        """
        self.api_key = api_key
        self.base_url = base_url

    @abc.abstractmethod
    async def complete(
        self,
        messages: list[Message],
        model: str,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> LLMResponse:
        """Get a completion from the LLM.

        Args:
            messages: List of conversation messages
            model: Model identifier
            tools: Optional list of tool schemas for function calling
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate
            **kwargs: Additional provider-specific parameters

        Returns:
            LLMResponse containing the generated content and any tool calls
        """
        raise NotImplementedError

    @abc.abstractmethod
    async def stream(
        self,
        messages: list[Message],
        model: str,
        tools: list[dict] | None = None,
        temperature: float = 0.7,
        max_tokens: int | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[LLMStreamChunk]:
        """Stream a completion from the LLM.

        Args:
            messages: List of conversation messages
            model: Model identifier
            tools: Optional list of tool schemas for function calling
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate
            **kwargs: Additional provider-specific parameters

        Yields:
            LLMStreamChunk objects as they arrive
        """
        raise NotImplementedError

    @abc.abstractmethod
    def count_tokens(self, messages: list[Message], model: str) -> int:
        """Count tokens in messages.

        Args:
            messages: List of messages to count
            model: Model identifier

        Returns:
            Number of tokens
        """
        raise NotImplementedError

    @abc.abstractmethod
    def get_default_model(self) -> str:
        """Get the default model for this provider.

        Returns:
            Default model identifier
        """
        raise NotImplementedError

    @abc.abstractmethod
    def supports_tools(self) -> bool:
        """Check if this provider supports tool calling.

        Returns:
            True if tools are supported
        """
        raise NotImplementedError

    @abc.abstractmethod
    def supports_streaming(self) -> bool:
        """Check if this provider supports streaming.

        Returns:
            True if streaming is supported
        """
        raise NotImplementedError
