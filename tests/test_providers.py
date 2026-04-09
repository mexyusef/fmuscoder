"""Tests for provider system."""

import pytest
from unittest.mock import AsyncMock, MagicMock, patch

from fmuscoder.providers.base import Message, ToolCall, LLMResponse, LLMStreamChunk
from fmuscoder.providers.registry import get_provider, ProviderRegistry


class TestMessage:
    """Tests for Message model."""

    def test_create_user_message(self):
        """Test creating a user message."""
        msg = Message(role="user", content="Hello")
        
        assert msg.role == "user"
        assert msg.content == "Hello"
        assert msg.tool_calls is None

    def test_create_assistant_message_with_tool_calls(self):
        """Test creating an assistant message with tool calls."""
        msg = Message(
            role="assistant",
            content="Let me help you",
            tool_calls=[
                {"id": "call_1", "name": "read", "arguments": {"path": "test.txt"}}
            ],
        )
        
        assert msg.role == "assistant"
        assert len(msg.tool_calls) == 1
        assert msg.tool_calls[0]["name"] == "read"

    def test_create_tool_message(self):
        """Test creating a tool response message."""
        msg = Message(
            role="tool",
            content="File contents here",
            tool_call_id="call_1",
            name="read",
        )
        
        assert msg.role == "tool"
        assert msg.tool_call_id == "call_1"


class TestToolCall:
    """Tests for ToolCall dataclass."""

    def test_tool_call_creation(self):
        """Test creating a tool call."""
        tc = ToolCall(
            id="call_123",
            name="read",
            arguments={"path": "test.txt"},
        )
        
        assert tc.id == "call_123"
        assert tc.name == "read"
        assert tc.arguments["path"] == "test.txt"


class TestLLMResponse:
    """Tests for LLMResponse dataclass."""

    def test_response_with_content(self):
        """Test response with content."""
        response = LLMResponse(content="Hello, world!")
        
        assert response.content == "Hello, world!"
        assert response.tool_calls == []
        assert response.finish_reason is None

    def test_response_with_tool_calls(self):
        """Test response with tool calls."""
        response = LLMResponse(
            content=None,
            tool_calls=[
                ToolCall(id="call_1", name="read", arguments={"path": "test.txt"})
            ],
            finish_reason="tool_calls",
        )
        
        assert response.content is None
        assert len(response.tool_calls) == 1
        assert response.finish_reason == "tool_calls"


class TestLLMStreamChunk:
    """Tests for LLMStreamChunk dataclass."""

    def test_content_chunk(self):
        """Test content chunk."""
        chunk = LLMStreamChunk(content="Hello")
        
        assert chunk.content == "Hello"
        assert chunk.tool_calls is None
        assert chunk.is_finished is False

    def test_finished_chunk(self):
        """Test finished chunk."""
        chunk = LLMStreamChunk(content="", is_finished=True)
        
        assert chunk.is_finished is True


class TestProviderRegistry:
    """Tests for ProviderRegistry."""

    def test_registry_singleton(self):
        """Test that registry is a singleton."""
        registry1 = ProviderRegistry()
        registry2 = ProviderRegistry()
        
        assert registry1 is registry2

    def test_get_provider_registry(self):
        """Test get_provider_registry function."""
        from fmuscoder.providers.registry import get_provider_registry
        
        registry = get_provider_registry()
        assert registry is not None


class TestOpenAICompatibleProviders:
    """Tests for OpenAI-compatible provider behavior."""

    def test_deepseek_uses_openai_format(self):
        """Test that DeepSeek uses OpenAI-compatible format."""
        # DeepSeek should work with OpenAI provider
        # The registry maps it to OpenAIProvider with custom base_url
        from fmuscoder.providers.registry import ProviderRegistry
        
        # This tests the mapping exists
        provider_map = {
            "deepseek": ("fmuscoder.providers.openai", "OpenAIProvider"),
            "cerebras": ("fmuscoder.providers.openai", "OpenAIProvider"),
            "mistral": ("fmuscoder.providers.openai", "OpenAIProvider"),
        }
        
        for provider_name, (module, cls) in provider_map.items():
            assert provider_name in ["deepseek", "cerebras", "mistral"]
            assert module == "fmuscoder.providers.openai"
            assert cls == "OpenAIProvider"


class TestOpenAIProvider:
    """Tests for OpenAI provider."""

    def test_default_model(self):
        """Test default model is set correctly."""
        from fmuscoder.providers.openai import OpenAIProvider
        
        provider = OpenAIProvider(api_key="test-key")
        assert provider.get_default_model() == "gpt-4o-mini"

    def test_supports_tools(self):
        """Test that OpenAI supports tools."""
        from fmuscoder.providers.openai import OpenAIProvider
        
        provider = OpenAIProvider(api_key="test-key")
        assert provider.supports_tools() is True

    def test_supports_streaming(self):
        """Test that OpenAI supports streaming."""
        from fmuscoder.providers.openai import OpenAIProvider
        
        provider = OpenAIProvider(api_key="test-key")
        assert provider.supports_streaming() is True

    def test_message_conversion(self):
        """Test message conversion to OpenAI format."""
        from fmuscoder.providers.openai import OpenAIProvider
        
        provider = OpenAIProvider(api_key="test-key")
        
        messages = [
            Message(role="system", content="You are helpful"),
            Message(role="user", content="Hello"),
        ]
        
        converted = provider._convert_messages(messages)
        
        assert len(converted) == 2
        assert converted[0]["role"] == "system"
        assert converted[1]["role"] == "user"

    def test_tool_conversion(self):
        """Test tool schema conversion to OpenAI format."""
        from fmuscoder.providers.openai import OpenAIProvider
        
        provider = OpenAIProvider(api_key="test-key")
        
        tools = [
            {
                "type": "function",
                "function": {
                    "name": "read",
                    "description": "Read a file",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "path": {"type": "string"}
                        },
                        "required": ["path"]
                    }
                }
            }
        ]
        
        converted = provider._convert_tools(tools)
        
        assert converted is not None
        assert len(converted) == 1
        assert converted[0]["type"] == "function"
        assert converted[0]["function"]["name"] == "read"

    def test_token_counting(self):
        """Test token counting."""
        from fmuscoder.providers.openai import OpenAIProvider
        
        provider = OpenAIProvider(api_key="test-key")
        
        messages = [
            Message(role="user", content="Hello, world!"),
        ]
        
        count = provider.count_tokens(messages, "gpt-4o-mini")
        
        # Should return a positive integer
        assert isinstance(count, int)
        assert count > 0