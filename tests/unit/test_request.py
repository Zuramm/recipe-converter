"""Unit tests for request models."""

import pytest
from pydantic import ValidationError

from src.models.request import MAX_RECIPE_TEXT_LENGTH, ConversionRequest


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

    def test_valid_request_with_nova_lite_model(self):
        request = ConversionRequest(
            url="https://example.com/recipe", language="en", model="nova-lite"
        )
        assert request.model == "nova-lite"

    def test_valid_request_with_opus_model(self):
        request = ConversionRequest(url="https://example.com/recipe", language="en", model="opus")
        assert request.model == "opus"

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

    def test_model_with_empty_string_defaults_to_sonet(self):
        """Test that empty string model defaults to sonet."""
        # Empty string should be normalized and defaulted
        request = ConversionRequest(url="https://example.com/recipe", language="en", model="")
        assert request.model == "sonet"

    def test_model_with_none_defaults_to_sonet(self):
        """Test that None model defaults to sonet."""
        # None should default to sonet
        request = ConversionRequest(url="https://example.com/recipe", language="en", model=None)
        assert request.model == "sonet"

    def test_model_with_whitespace_normalized(self):
        """Test that model with whitespace is normalized."""
        # Whitespace should be stripped and normalized
        request = ConversionRequest(
            url="https://example.com/recipe", language="en", model="  HAIKU  "
        )
        assert request.model == "haiku"

    def test_model_boundary_conditions(self):
        """Test boundary conditions for model parameter."""
        # Valid models should work
        request1 = ConversionRequest(url="https://example.com/recipe", language="en", model="haiku")
        assert request1.model == "haiku"

        request2 = ConversionRequest(url="https://example.com/recipe", language="en", model="sonet")
        assert request2.model == "sonet"

        # Invalid models should raise ValidationError
        with pytest.raises(ValidationError):
            ConversionRequest(url="https://example.com/recipe", language="en", model="invalid")

    def test_model_with_special_characters(self):
        """Test that model with special characters raises ValidationError."""
        with pytest.raises(ValidationError):
            ConversionRequest(url="https://example.com/recipe", language="en", model="haiku-v2")

        with pytest.raises(ValidationError):
            ConversionRequest(url="https://example.com/recipe", language="en", model="haiku_sonet")

    def test_text_only_request_is_valid(self):
        request = ConversionRequest(text="Boil pasta until al dente.", language="en")
        assert request.url is None
        assert request.text == "Boil pasta until al dente."
        assert request.identity_value().startswith("text:")
        assert request.source_url_str() == ""

    def test_text_is_stripped(self):
        request = ConversionRequest(text="  Boil pasta until al dente.  ", language="en")
        assert request.text == "Boil pasta until al dente."

    def test_same_text_shares_identity(self):
        a = ConversionRequest(text="Boil pasta until al dente.", language="en")
        b = ConversionRequest(text="Boil pasta until al dente.", language="en")
        c = ConversionRequest(text="Fry onions until golden.", language="en")
        assert a.identity_value() == b.identity_value()
        assert a.identity_value() != c.identity_value()

    def test_url_or_text_required(self):
        with pytest.raises(ValidationError):
            ConversionRequest(language="en")
        with pytest.raises(ValidationError):
            ConversionRequest(text="   ", language="en")

    def test_url_and_text_rejected(self):
        with pytest.raises(ValidationError):
            ConversionRequest(
                url="https://example.com/recipe",
                text="Boil pasta until al dente.",
                language="en",
            )

    def test_text_too_long_rejected(self):
        with pytest.raises(ValidationError):
            ConversionRequest(text="x" * (MAX_RECIPE_TEXT_LENGTH + 1), language="en")
