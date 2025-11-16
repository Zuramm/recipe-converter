"""Unit tests for model selection utility."""

import pytest

from src.utils.model_selection import ModelSelection


class TestModelSelection:
    """Test ModelSelection utility class."""

    def test_get_api_model_name_haiku(self):
        """Test getting API model name for haiku."""
        api_name = ModelSelection.get_api_model_name("haiku")
        assert api_name == "claude-3-5-haiku-20241022"

    def test_get_api_model_name_sonet(self):
        """Test getting API model name for sonet."""
        api_name = ModelSelection.get_api_model_name("sonet")
        assert api_name == "claude-sonnet-4-20250514"

    def test_get_api_model_name_invalid(self):
        """Test that invalid model name raises ValueError."""
        with pytest.raises(ValueError) as exc_info:
            ModelSelection.get_api_model_name("invalid")
        assert "Invalid model" in str(exc_info.value)

    def test_is_valid_model_haiku(self):
        """Test that haiku is recognized as valid model."""
        assert ModelSelection.is_valid_model("haiku") is True

    def test_is_valid_model_sonet(self):
        """Test that sonet is recognized as valid model."""
        assert ModelSelection.is_valid_model("sonet") is True

    def test_is_valid_model_invalid(self):
        """Test that invalid model is not recognized."""
        assert ModelSelection.is_valid_model("invalid") is False

    def test_get_default_model(self):
        """Test that default model is sonet."""
        assert ModelSelection.get_default_model() == "sonet"

    def test_normalize_model_with_value(self):
        """Test normalizing model with provided value."""
        assert ModelSelection.normalize_model("haiku") == "haiku"
        assert ModelSelection.normalize_model("sonet") == "sonet"

    def test_normalize_model_none(self):
        """Test normalizing model with None (should default to sonet)."""
        assert ModelSelection.normalize_model(None) == "sonet"

    def test_normalize_model_lowercase(self):
        """Test that normalize_model lowercases the input."""
        assert ModelSelection.normalize_model("HAIKU") == "haiku"
        assert ModelSelection.normalize_model("SONET") == "sonet"
