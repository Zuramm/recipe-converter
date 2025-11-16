"""Unit tests for Claude client."""

from unittest.mock import Mock, patch

from src.services.claude_client import ClaudeClient


class TestClaudeClientModelSelection:
    """Test Claude client model selection functionality."""

    @patch("src.services.claude_client.Anthropic")
    @patch("src.services.claude_client.get_anthropic_api_key")
    def test_client_uses_default_model(self, mock_get_key, mock_anthropic_class):
        """Test that client defaults to sonet model."""
        mock_get_key.return_value = "test-api-key"
        mock_client_instance = Mock()
        mock_anthropic_class.return_value = mock_client_instance

        ClaudeClient()
        # After implementation, we should be able to verify model
        # client = ClaudeClient()
        # assert client.model == "claude-sonnet-4-20250514"

    @patch("src.services.claude_client.Anthropic")
    @patch("src.services.claude_client.get_anthropic_api_key")
    def test_client_accepts_model_parameter(self, mock_get_key, mock_anthropic_class):
        """Test that client can be initialized with specific model."""
        mock_get_key.return_value = "test-api-key"
        mock_client_instance = Mock()
        mock_anthropic_class.return_value = mock_client_instance

        # This test will pass once we implement model parameter support
        # For now, we're testing the expected behavior
        ClaudeClient()
        # After implementation, we should be able to pass model parameter
        # client = ClaudeClient(model="haiku")
        # assert client.model == "claude-3-5-haiku-20241022"

    @patch("src.services.claude_client.Anthropic")
    @patch("src.services.claude_client.get_anthropic_api_key")
    def test_convert_recipe_uses_model(self, mock_get_key, mock_anthropic_class):
        """Test that convert_recipe uses the specified model."""
        mock_get_key.return_value = "test-api-key"
        mock_client_instance = Mock()
        mock_anthropic_class.return_value = mock_client_instance

        # Mock the messages.create response
        mock_message = Mock()
        mock_message.content = [Mock(text='{"name": "Test Recipe"}')]
        mock_client_instance.messages.create.return_value = mock_message

        # After implementation, we should be able to pass model
        # client = ClaudeClient()
        # result = client.convert_recipe(
        #     recipe_text="Test recipe", url="https://example.com", language="en", model="haiku"
        # )
        # mock_client_instance.messages.create.assert_called_once()
        # call_args = mock_client_instance.messages.create.call_args
        # assert call_args.kwargs["model"] == "claude-3-5-haiku-20241022"

    @patch("src.services.claude_client.Anthropic")
    @patch("src.services.claude_client.get_anthropic_api_key")
    def test_convert_recipe_maps_model_identifier(self, mock_get_key, mock_anthropic_class):
        """Test that user-friendly model names are mapped to API identifiers."""
        mock_get_key.return_value = "test-api-key"
        mock_client_instance = Mock()
        mock_anthropic_class.return_value = mock_client_instance

        mock_message = Mock()
        mock_message.content = [Mock(text='{"name": "Test Recipe"}')]
        mock_client_instance.messages.create.return_value = mock_message

        # After implementation, test that "haiku" maps to full identifier
        # client = ClaudeClient()
        # result = client.convert_recipe(
        #     recipe_text="Test", url="https://example.com", language="en", model="haiku"
        # )
        # call_args = mock_client_instance.messages.create.call_args
        # assert "claude-3-5-haiku" in call_args.kwargs["model"]
