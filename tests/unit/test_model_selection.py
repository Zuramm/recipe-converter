"""Unit tests for model selection utility."""

import pytest

from src.utils.model_selection import ModelSelection


class TestModelSelection:
    """Test ModelSelection utility class."""

    def test_get_api_model_name_haiku(self):
        """Test getting Bedrock profile for haiku."""
        api_name = ModelSelection.get_api_model_name("haiku")
        assert api_name == "eu.anthropic.claude-haiku-4-5-20251001-v1:0"

    def test_get_api_model_name_sonet(self):
        """Test getting Bedrock profile for sonet."""
        api_name = ModelSelection.get_api_model_name("sonet")
        assert api_name == "eu.anthropic.claude-sonnet-4-6"

    def test_get_api_model_name_invalid(self):
        """Test that invalid model name raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            ModelSelection.get_api_model_name("invalid")
        assert "Invalid model" in str(exc_info.value)

    def test_is_valid_model_haiku(self):
        """Test that haiku is recognized as valid model."""
        assert ModelSelection.is_valid_model("haiku") is True

    def test_is_valid_model_sonet(self):
        assert ModelSelection.is_valid_model("sonet") is True

    def test_is_valid_model_invalid(self):
        assert ModelSelection.is_valid_model("gpt") is False

    def test_get_default_model(self):
        assert ModelSelection.get_default_model() == "sonet"

    def test_normalize_model_none(self):
        assert ModelSelection.normalize_model(None) == "sonet"

    def test_normalize_model_whitespace(self):
        assert ModelSelection.normalize_model("  HAIKU  ") == "haiku"
