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

    def test_get_api_model_name_nova_lite(self):
        api_name = ModelSelection.get_api_model_name("nova-lite")
        assert api_name == "eu.amazon.nova-2-lite-v1:0"

    def test_get_api_model_name_nova_pro(self):
        api_name = ModelSelection.get_api_model_name("nova-pro")
        assert api_name == "eu.amazon.nova-pro-v1:0"

    def test_get_api_model_name_opus(self):
        api_name = ModelSelection.get_api_model_name("opus")
        assert api_name == "eu.anthropic.claude-opus-4-6-v1"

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

    def test_is_valid_model_new_options(self):
        assert ModelSelection.is_valid_model("nova-lite") is True
        assert ModelSelection.is_valid_model("nova-pro") is True
        assert ModelSelection.is_valid_model("opus") is True

    def test_is_valid_model_invalid(self):
        assert ModelSelection.is_valid_model("gpt") is False

    def test_get_default_model(self):
        assert ModelSelection.get_default_model() == "sonet"

    def test_normalize_model_none(self):
        assert ModelSelection.normalize_model(None) == "sonet"

    def test_normalize_model_whitespace(self):
        assert ModelSelection.normalize_model("  HAIKU  ") == "haiku"

    def test_list_models_payload_includes_comparables(self):
        payload = ModelSelection.list_models_payload()
        assert payload["default"] == "sonet"
        ids = [m["id"] for m in payload["models"]]
        assert ids == ["haiku", "nova-lite", "sonet", "nova-pro", "opus"]
        by_id = {m["id"]: m for m in payload["models"]}
        assert by_id["nova-lite"]["comparableTo"] == "haiku"
        assert by_id["nova-pro"]["comparableTo"] == "sonet"
        assert ModelSelection.get_max_output_tokens("nova-pro") == 10240
        assert ModelSelection.get_max_output_tokens("nova-lite") is None
        assert ModelSelection.get_max_output_tokens("sonet") is None
        assert by_id["opus"]["comparableTo"] == "opus"
        assert by_id["sonet"]["default"] is True
