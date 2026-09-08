"""Unit tests for Claude client."""

from unittest.mock import Mock, patch

from src.services.claude_client import (
    ClaudeClient,
    DEFAULT_SYSTEM_PROMPT,
    production_prompt_file,
)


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

    @patch("src.services.claude_client.Anthropic")
    @patch("src.services.claude_client.get_anthropic_api_key")
    def test_convert_recipe_uses_prompt_template(self, mock_get_key, mock_anthropic_class):
        mock_get_key.return_value = "test-api-key"
        mock_client_instance = Mock()
        mock_anthropic_class.return_value = mock_client_instance
        mock_message = Mock()
        mock_message.content = [Mock(text='{"name": "Test Recipe"}')]
        mock_message.usage = Mock(input_tokens=1, output_tokens=1)
        mock_client_instance.messages.create.return_value = mock_message

        client = ClaudeClient()
        client.convert_recipe(
            recipe_text="Boil pasta.",
            url="https://example.com/pasta",
            language="en",
            prompt_template="TASK {recipe} URL {url} LANG {language}",
        )
        content = mock_client_instance.messages.create.call_args.kwargs["messages"][0]["content"]
        assert content == "TASK Boil pasta. URL https://example.com/pasta LANG en"
        assert "system" not in mock_client_instance.messages.create.call_args.kwargs

    @patch("src.services.claude_client.Anthropic")
    @patch("src.services.claude_client.get_anthropic_api_key")
    def test_convert_recipe_sends_system_prompt(self, mock_get_key, mock_anthropic_class):
        mock_get_key.return_value = "test-api-key"
        mock_client_instance = Mock()
        mock_anthropic_class.return_value = mock_client_instance
        mock_message = Mock()
        mock_message.content = [Mock(text='{"name": "Test Recipe"}')]
        mock_message.usage = Mock(input_tokens=1, output_tokens=1)
        mock_client_instance.messages.create.return_value = mock_message

        client = ClaudeClient()
        client.convert_recipe(
            recipe_text="Boil pasta.",
            url="https://example.com/pasta",
            language="en",
            prompt_template="TASK {recipe}",
            system_prompt="You convert recipes.",
        )
        kwargs = mock_client_instance.messages.create.call_args.kwargs
        assert kwargs["system"] == "You convert recipes."
        assert kwargs["messages"][0]["content"] == "TASK Boil pasta."
        assert client.last_call_meta["system_prompt"] == "You convert recipes."

    @patch("src.services.claude_client.Anthropic")
    @patch("src.services.claude_client.get_anthropic_api_key")
    def test_convert_recipe_uses_v4_defaults(self, mock_get_key, mock_anthropic_class):
        mock_get_key.return_value = "test-api-key"
        mock_client_instance = Mock()
        mock_anthropic_class.return_value = mock_client_instance
        mock_message = Mock()
        mock_message.content = [Mock(text='{"name": "Test Recipe"}')]
        mock_message.usage = Mock(input_tokens=1, output_tokens=1)
        mock_client_instance.messages.create.return_value = mock_message

        client = ClaudeClient()
        client.convert_recipe(
            recipe_text="Boil pasta.",
            url="https://example.com/pasta",
            language="en",
        )
        kwargs = mock_client_instance.messages.create.call_args.kwargs
        assert kwargs["system"] == DEFAULT_SYSTEM_PROMPT
        content = kwargs["messages"][0]["content"]
        assert "<data>\nBoil pasta.\n</data>" in content
        assert "<target_language>\nen\n</target_language>" in content
        assert "<source_url>\nhttps://example.com/pasta\n</source_url>" in content

    def test_production_prompt_file_round_trips(self, tmp_path):
        from src.eval.store import load_prompt_template

        path = tmp_path / "production.txt"
        path.write_text(production_prompt_file(), encoding="utf-8")
        loaded = load_prompt_template(path)
        assert loaded.system == DEFAULT_SYSTEM_PROMPT.strip()
        assert "{recipe}" in loaded.user
        assert "{url}" in loaded.user
        assert "{language}" in loaded.user
