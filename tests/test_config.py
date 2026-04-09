"""Tests for configuration system."""

import pytest
import tempfile
import os
from pathlib import Path

from fmuscoder.config.loader import (
    Config,
    ConfigLoader,
    ProviderConfig,
    get_config,
    create_default_config,
)


class TestProviderConfig:
    """Tests for ProviderConfig."""

    def test_default_values(self):
        """Test default provider config."""
        config = ProviderConfig()
        
        assert config.api_key == ""
        assert config.base_url is None
        assert config.default_model is None

    def test_custom_values(self):
        """Test custom provider config."""
        config = ProviderConfig(
            api_key="test-key",
            base_url="https://api.example.com",
            default_model="gpt-4o",
        )
        
        assert config.api_key == "test-key"
        assert config.base_url == "https://api.example.com"
        assert config.default_model == "gpt-4o"


class TestConfig:
    """Tests for Config."""

    def test_default_values(self):
        """Test default config values."""
        config = Config()
        
        assert config.default_agent == "code"
        assert config.model == "gpt-4o-mini"
        assert config.provider == "openai"
        assert config.temperature == 0.7
        assert config.log_level == "INFO"

    def test_provider_configs(self):
        """Test provider configurations."""
        config = Config()
        
        assert hasattr(config, "providers")
        assert isinstance(config.providers, dict)


class TestConfigLoader:
    """Tests for ConfigLoader."""

    def test_load_default_config(self):
        """Test loading default config when no file exists."""
        with tempfile.TemporaryDirectory() as tmpdir:
            loader = ConfigLoader(config_path=Path(tmpdir) / "config.toml")
            config = loader.load()
            
            assert config is not None
            assert config.default_agent == "code"

    def test_save_and_load_config(self):
        """Test saving and loading config."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.toml"
            loader = ConfigLoader(config_path=config_path)
            
            # Save a config
            config = Config(
                model="gpt-4o",
                provider="anthropic",
                temperature=0.5,
            )
            loader.save(config)
            
            # Load it back
            loaded = loader.load()
            
            assert loaded.model == "gpt-4o"
            assert loaded.provider == "anthropic"
            assert loaded.temperature == 0.5


class TestGetConfig:
    """Tests for get_config function."""

    def test_get_config_returns_config(self):
        """Test that get_config returns a Config object."""
        config = get_config()
        
        assert isinstance(config, Config)
        assert hasattr(config, "model")
        assert hasattr(config, "provider")


class TestCreateDefaultConfig:
    """Tests for create_default_config."""

    def test_create_default_config(self):
        """Test creating default config file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            config_path = Path(tmpdir) / "config.toml"
            create_default_config(config_path)
            
            assert config_path.exists()
            
            # Verify content
            loader = ConfigLoader(config_path=config_path)
            config = loader.load()
            
            assert config is not None