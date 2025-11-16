"""Unit tests for request models."""

import pytest
from pydantic import ValidationError

from src.models.request import ConversionRequest


class TestConversionRequestModel:
    """Test ConversionRequest model validation."""

    def test_valid_request_without_model(self):
        """Test that request without model parameter is valid (defaults to sonet)."""
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        assert str(request.url) == "https://example.com/recipe"
        assert request.language == "en"
        # Model should default to "sonet" when not provided
        # This test will pass once we implement the model field
        # assert request.model == "sonet"

    def test_valid_request_with_haiku_model(self):
        """Test that request with haiku model is valid."""
        request = ConversionRequest(url="https://example.com/recipe", language="en", model="haiku")
        assert request.model == "haiku"

    def test_valid_request_with_sonet_model(self):
        """Test that request with sonet model is valid."""
        request = ConversionRequest(url="https://example.com/recipe", language="en", model="sonet")
        assert request.model == "sonet"

    def test_invalid_model_value(self):
        """Test that invalid model value raises ValidationError."""
        with pytest.raises(ValidationError) as exc_info:
            ConversionRequest(
                url="https://example.com/recipe", language="en", model="invalid-model"
            )
        errors = exc_info.value.errors()
        assert len(errors) > 0
        # Check that error mentions model field
        error_fields = [error["loc"] for error in errors]
        assert any("model" in str(loc) for loc in error_fields)

    def test_model_case_insensitive(self):
        """Test that model values are normalized to lowercase."""
        # Model values are normalized to lowercase, so "Haiku" becomes "haiku"
        request = ConversionRequest(url="https://example.com/recipe", language="en", model="Haiku")
        assert request.model == "haiku"

    def test_model_defaults_to_sonet(self):
        """Test that model defaults to sonet when not provided."""
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        assert request.model == "sonet"
