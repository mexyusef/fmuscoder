"""Tests for tool system."""

import pytest
from fmuscoder.tools.base import Tool, ToolContext, ToolResult, ToolParameters
from fmuscoder.tools.registry import get_registry, ToolRegistry


class TestToolResult:
    """Tests for ToolResult dataclass."""

    def test_default_values(self):
        """Test default result values."""
        result = ToolResult(output="test output")
        
        assert result.output == "test output"
        assert result.success is True
        assert result.metadata == {}

    def test_error_result(self):
        """Test error result."""
        result = ToolResult(
            output="Error occurred",
            success=False,
            metadata={"error": "test error"},
        )
        
        assert result.success is False
        assert result.metadata["error"] == "test error"

    def test_str_representation(self):
        """Test string representation."""
        result = ToolResult(output="test")
        
        assert str(result) == "test"


class TestToolContext:
    """Tests for ToolContext dataclass."""

    def test_context_creation(self):
        """Test creating tool context."""
        ctx = ToolContext(
            session_id="test-session",
            working_dir="/tmp",
            agent_name="code",
        )
        
        assert ctx.session_id == "test-session"
        assert ctx.working_dir == "/tmp"
        assert ctx.agent_name == "code"
        assert ctx.metadata == {}

    def test_context_with_metadata(self):
        """Test context with metadata."""
        ctx = ToolContext(
            session_id="test",
            working_dir="/tmp",
            agent_name="code",
            metadata={"key": "value"},
        )
        
        assert ctx.metadata["key"] == "value"


class TestToolRegistry:
    """Tests for ToolRegistry."""

    def test_registry_singleton(self):
        """Test that registry is a singleton."""
        registry1 = get_registry()
        registry2 = get_registry()
        
        assert registry1 is registry2

    def test_list_tools(self):
        """Test listing tools."""
        registry = get_registry()
        tools = registry.list_tools()
        
        # Should have at least the built-in tools
        assert len(tools) > 0

    def test_get_tool_schema(self):
        """Test getting tool schema."""
        registry = get_registry()
        
        # Check if read tool exists
        if registry.has_tool("read"):
            schema = registry.get_tool_schema("read")
            assert schema["type"] == "function"
            assert schema["function"]["name"] == "read"
            assert "parameters" in schema["function"]


class TestToolParameters:
    """Tests for ToolParameters base class."""

    def test_parameters_instantiation(self):
        """Test that parameters can be instantiated."""
        params = ToolParameters()
        assert params is not None