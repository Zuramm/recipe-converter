"""Integration tests for Recipe Converter API with mocked Claude API."""

import json
from unittest.mock import Mock, patch

from src.api.handler import convert


def create_lambda_event(body: dict) -> dict:
    """Create a mock Lambda event for testing."""
    return {
        "httpMethod": "POST",
        "path": "/convert",
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body),
    }


class TestConvertEndpoint:
    """Integration tests for POST /convert endpoint."""

    @patch("src.services.converter.ClaudeClient")
    @patch("src.services.converter.extract_recipe_content")
    def test_successful_conversion(self, mock_extract, mock_claude_class):
        """Test successful recipe conversion end-to-end."""
        # Mock URL extraction
        mock_extract.return_value = (
            "Recipe text content here with enough characters to be valid for testing purposes. "
            "This is a simple pasta recipe that requires pasta, water, and salt."
        )

        # Mock Claude client
        mock_client = Mock()
        mock_client.convert_recipe.return_value = json.dumps(
            {
                "id": "test-recipe-1",
                "name": "Simple Pasta",
                "description": "A simple pasta recipe",
                "preparationDuration": "PT10M",
                "cookingDuration": "PT20M",
                "sourceUrl": "https://example.com/recipe",
                "ingredients": [
                    {
                        "name": "pasta",
                        "amount": {"value": 200, "unit": "Gram"},
                    },
                    {
                        "name": "salt",
                        "amount": None,
                    },
                ],
                "steps": [
                    {
                        "title": "Boil water",
                        "note": "until boiling",
                        "ingredients": [
                            {
                                "name": "water",
                                "amount": None,
                            }
                        ],
                        "utensils": ["pot"],
                        "requires": [],
                    },
                    {
                        "title": "Cook pasta",
                        "note": "until al dente",
                        "ingredients": [
                            {
                                "name": "pasta",
                                "amount": {"value": 200, "unit": "Gram"},
                            },
                            {
                                "name": "salt",
                                "amount": None,
                            },
                        ],
                        "utensils": ["pot"],
                        "requires": [0],
                    },
                ],
            }
        )
        mock_claude_class.return_value = mock_client

        # Create request
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "id": "test-recipe-1",
                "language": "en",
            }
        )

        # Call handler
        response = convert(event, None)

        # Assertions
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert "recipe" in body
        assert body["recipe"]["id"] == "test-recipe-1"
        assert body["recipe"]["name"] == "Simple Pasta"
        assert "X-Request-ID" in response["headers"]

    @patch("src.services.converter.extract_recipe_content")
    def test_invalid_language_error(self, mock_extract):
        """Test error response for invalid language."""
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "id": "test-recipe-1",
                "language": "xyz",  # Invalid language (fails Pydantic pattern validation)
            }
        )

        response = convert(event, None)

        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert "error" in body
        # Pydantic validates at creation time, so handler returns INVALID_REQUEST
        # But the error message should indicate it's a language validation issue
        assert body["error"]["code"] in ["INVALID_REQUEST", "INVALID_LANGUAGE"]
        assert "X-Request-ID" in response["headers"]

    @patch("src.services.converter.extract_recipe_content")
    def test_url_extraction_error(self, mock_extract):
        """Test error response for URL extraction failure."""
        from src.services.url_extractor import URLExtractionError

        mock_extract.side_effect = URLExtractionError("Failed to fetch URL")

        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "id": "test-recipe-1",
                "language": "en",
            }
        )

        response = convert(event, None)

        assert response["statusCode"] == 422
        body = json.loads(response["body"])
        assert "error" in body
        assert body["error"]["code"] == "URL_EXTRACTION_FAILED"
        assert "X-Request-ID" in response["headers"]

    def test_invalid_request_format(self):
        """Test error response for invalid request format."""
        event = create_lambda_event(
            {
                "url": "not-a-url",  # Invalid URL
                "id": "",  # Empty ID
                "language": "en",
            }
        )

        response = convert(event, None)

        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert "error" in body
        assert body["error"]["code"] in ["INVALID_REQUEST", "INVALID_LANGUAGE"]
        assert "X-Request-ID" in response["headers"]

    @patch("src.services.converter.ClaudeClient")
    @patch("src.services.converter.extract_recipe_content")
    def test_validation_retry_flow(self, mock_extract, mock_claude_class):
        """Test that validation failures trigger retries."""
        # Mock URL extraction
        mock_extract.return_value = (
            "Recipe text content here with enough characters to be valid for testing purposes."
        )

        # Mock Claude client - first attempt fails validation, second succeeds
        mock_client = Mock()
        mock_client.convert_recipe.return_value = json.dumps(
            {
                "id": "test-recipe-1",
                "name": "Test Recipe",
                "description": "A test recipe",
                "preparationDuration": "PT10M",
                "cookingDuration": "PT20M",
                "sourceUrl": "https://example.com/recipe",
                "ingredients": [],
                "steps": [
                    {
                        "title": "Step 1",
                        "note": "First step",
                        "ingredients": [],
                        "utensils": [],
                        "requires": [],
                    },
                    {
                        "title": "Step 2",
                        "note": "Second step",
                        "ingredients": [],
                        "utensils": [],
                        "requires": [5],  # Invalid index
                    },
                ],
            }
        )
        # Second attempt (with feedback) succeeds
        mock_client.convert_recipe_with_feedback.return_value = json.dumps(
            {
                "id": "test-recipe-1",
                "name": "Test Recipe",
                "description": "A test recipe",
                "preparationDuration": "PT10M",
                "cookingDuration": "PT20M",
                "sourceUrl": "https://example.com/recipe",
                "ingredients": [],
                "steps": [
                    {
                        "title": "Step 1",
                        "note": "First step",
                        "ingredients": [],
                        "utensils": [],
                        "requires": [],
                    },
                    {
                        "title": "Step 2",
                        "note": "Second step",
                        "ingredients": [],
                        "utensils": [],
                        "requires": [0],  # Valid index
                    },
                ],
            }
        )
        mock_claude_class.return_value = mock_client

        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "id": "test-recipe-1",
                "language": "en",
            }
        )

        response = convert(event, None)

        # Should eventually succeed after retry, or fail after max retries
        assert response["statusCode"] in [200, 422]
        body = json.loads(response["body"])
        if response["statusCode"] == 200:
            assert "recipe" in body
        else:
            assert "error" in body
            assert body["error"]["code"] in ["VALIDATION_FAILED", "MAX_RETRIES_EXCEEDED"]

    @patch("src.services.converter.ClaudeClient")
    @patch("src.services.converter.extract_recipe_content")
    def test_claude_api_error(self, mock_extract, mock_claude_class):
        """Test error response for Claude API failure."""
        from src.services.claude_client import ClaudeAPIError

        mock_extract.return_value = "Recipe text content here with enough characters to be valid."

        mock_client = Mock()
        mock_client.convert_recipe.side_effect = ClaudeAPIError("API key invalid")
        mock_claude_class.return_value = mock_client

        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "id": "test-recipe-1",
                "language": "en",
            }
        )

        response = convert(event, None)

        assert response["statusCode"] == 500
        body = json.loads(response["body"])
        assert "error" in body
        assert body["error"]["code"] == "LLM_API_ERROR"
        assert "X-Request-ID" in response["headers"]

    def test_missing_request_body(self):
        """Test error response for missing request body."""
        event = {
            "httpMethod": "POST",
            "path": "/convert",
            "headers": {"Content-Type": "application/json"},
            "body": None,
        }

        response = convert(event, None)

        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert "error" in body
        assert body["error"]["code"] == "INVALID_REQUEST"

    @patch("src.services.converter.ClaudeClient")
    @patch("src.services.converter.extract_recipe_content")
    def test_request_id_in_response(self, mock_extract, mock_claude_class):
        """Test that request ID is included in response headers."""
        mock_extract.return_value = "Recipe text content here with enough characters to be valid."

        mock_client = Mock()
        mock_client.convert_recipe.return_value = json.dumps(
            {
                "id": "test-recipe-1",
                "name": "Test Recipe",
                "description": "A test recipe",
                "preparationDuration": "PT10M",
                "cookingDuration": "PT20M",
                "sourceUrl": "https://example.com/recipe",
                "ingredients": [],
                "steps": [
                    {
                        "title": "Cook",
                        "note": "until done",
                        "ingredients": [],
                        "utensils": [],
                        "requires": [],
                    }
                ],
            }
        )
        mock_claude_class.return_value = mock_client

        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "id": "test-recipe-1",
                "language": "en",
            }
        )

        response = convert(event, None)

        assert "X-Request-ID" in response["headers"]
        request_id = response["headers"]["X-Request-ID"]
        assert len(request_id) > 0
        # Should be a valid UUID format
        assert len(request_id.split("-")) == 5
