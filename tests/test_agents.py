"""Tests for agent system."""

import pytest
from fmuscoder.agents.base import Agent, AgentConfig, AgentContext


class TestAgentConfig:
    """Tests for AgentConfig dataclass."""

    def test_default_values(self):
        """Test default config values."""
        config = AgentConfig(name="test")
        
        assert config.name == "test"
        assert config.description == ""
        assert config.system_prompt == ""
        assert config.model is None
        assert config.provider is None
        assert config.max_iterations == 30

    def test_custom_values(self):
        """Test custom config values."""
        config = AgentConfig(
            name="custom",
            description="Custom agent",
            system_prompt="You are a custom agent",
            model="gpt-4o",
            provider="openai",
            max_iterations=50,
        )
        
        assert config.name == "custom"
        assert config.description == "Custom agent"
        assert config.system_prompt == "You are a custom agent"
        assert config.model == "gpt-4o"
        assert config.provider == "openai"
        assert config.max_iterations == 50


class TestAgent:
    """Tests for Agent class."""

    def test_create_code_agent(self):
        """Test creating code agent."""
        agent = Agent.create_code_agent()
        
        assert agent.config.name == "code"
        assert agent.config.description == "Default coding agent"
        assert "software engineer" in agent.config.system_prompt.lower()
        assert agent.config.max_iterations == 30

    def test_create_plan_agent(self):
        """Test creating plan agent."""
        agent = Agent.create_plan_agent()
        
        assert agent.config.name == "plan"
        assert agent.config.description == "Planning agent - read only"
        assert agent.config.max_iterations == 10

    def test_create_debug_agent(self):
        """Test creating debug agent."""
        agent = Agent.create_debug_agent()
        
        assert agent.config.name == "debug"
        assert agent.config.description == "Debugging agent"
        assert "debugging" in agent.config.system_prompt.lower()

    def test_create_agent_with_model_override(self):
        """Test creating agent with model override."""
        agent = Agent.create_code_agent(model="gpt-4o-mini", provider="groq")
        
        assert agent.config.model == "gpt-4o-mini"
        assert agent.config.provider == "groq"

    def test_create_loop(self):
        """Test creating agent loop."""
        agent = Agent.create_code_agent()
        loop = agent.create_loop(
            session_id="test-session",
            working_dir="/tmp",
        )
        
        assert loop is not None
        assert loop.ctx.session_id == "test-session"
        assert loop.ctx.working_dir == "/tmp"


class TestAgentContext:
    """Tests for AgentContext class."""

    def test_context_initialization(self):
        """Test context initialization."""
        agent = Agent.create_code_agent()
        ctx = AgentContext(
            agent=agent,
            session_id="test-session",
            working_dir="/tmp",
        )
        
        assert ctx.agent == agent
        assert ctx.session_id == "test-session"
        assert ctx.working_dir == "/tmp"
        assert ctx.loop is not None