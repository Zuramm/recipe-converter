"""Unit tests for Bedrock client (Claude on Bedrock)."""

import json
from unittest.mock import MagicMock, Mock, patch

from src.services.bedrock_client import (
    DEFAULT_SYSTEM_PROMPT,
    BedrockClient,
    production_prompt_file,
)
from src.services.claude_client import ClaudeClient


def _mock_bedrock_response(text: str, input_tokens: int = 1, output_tokens: int = 1):
    body = {
        "content": [{"type": "text", "text": text}],
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }
    mock_response = {"body": MagicMock()}
    mock_response["body"].read.return_value = json.dumps(body).encode("utf-8")
    return mock_response


class TestBedrockClient:
    @patch("src.services.bedrock_client.boto3.client")
    def test_client_alias(self, mock_boto):
        mock_boto.return_value = Mock()
        assert isinstance(ClaudeClient(), BedrockClient)

    @patch("src.services.bedrock_client.boto3.client")
    def test_convert_recipe_uses_prompt_template(self, mock_boto):
        mock_client = Mock()
        mock_boto.return_value = mock_client
        mock_client.invoke_model.return_value = _mock_bedrock_response('{"name": "Test Recipe"}')

        client = BedrockClient()
        client.convert_recipe(
            recipe_text="Boil pasta.",
            url="https://example.com/pasta",
            language="en",
            prompt_template="TASK {recipe} URL {url} LANG {language}",
        )
        body = json.loads(mock_client.invoke_model.call_args.kwargs["body"])
        assert body["messages"][0]["content"] == (
            "TASK Boil pasta. URL https://example.com/pasta LANG en"
        )
        assert "system" not in body

    @patch("src.services.bedrock_client.boto3.client")
    def test_convert_recipe_sends_system_prompt(self, mock_boto):
        mock_client = Mock()
        mock_boto.return_value = mock_client
        mock_client.invoke_model.return_value = _mock_bedrock_response('{"name": "Test Recipe"}')

        client = BedrockClient()
        client.convert_recipe(
            recipe_text="Boil pasta.",
            url="https://example.com/pasta",
            language="en",
            prompt_template="TASK {recipe}",
            system_prompt="You convert recipes.",
        )
        body = json.loads(mock_client.invoke_model.call_args.kwargs["body"])
        assert body["system"] == "You convert recipes."
        assert body["messages"][0]["content"] == "TASK Boil pasta."
        assert client.last_call_meta["system_prompt"] == "You convert recipes."

    @patch("src.services.bedrock_client.boto3.client")
    def test_convert_recipe_uses_v4_defaults(self, mock_boto):
        mock_client = Mock()
        mock_boto.return_value = mock_client
        mock_client.invoke_model.return_value = _mock_bedrock_response('{"name": "Test Recipe"}')

        client = BedrockClient()
        client.convert_recipe(
            recipe_text="Boil pasta.",
            url="https://example.com/pasta",
            language="en",
        )
        body = json.loads(mock_client.invoke_model.call_args.kwargs["body"])
        assert body["system"] == DEFAULT_SYSTEM_PROMPT
        content = body["messages"][0]["content"]
        assert "<data>\nBoil pasta.\n</data>" in content
        assert "<target_language>\nen\n</target_language>" in content
        assert "<source_url>\nhttps://example.com/pasta\n</source_url>" in content
        assert (
            "eu.anthropic.claude-sonnet-4-6" in mock_client.invoke_model.call_args.kwargs["modelId"]
        )

    @patch("src.services.bedrock_client.boto3.client")
    def test_convert_recipe_maps_haiku(self, mock_boto):
        mock_client = Mock()
        mock_boto.return_value = mock_client
        mock_client.invoke_model.return_value = _mock_bedrock_response('{"name": "Test"}')

        client = BedrockClient()
        client.convert_recipe(
            recipe_text="Boil pasta.",
            url="https://example.com/pasta",
            language="en",
            model="haiku",
        )
        model_id = mock_client.invoke_model.call_args.kwargs["modelId"]
        assert "haiku" in model_id
        assert model_id.startswith("eu.")

    def test_production_prompt_file_round_trips(self, tmp_path):
        from src.eval.store import load_prompt_template

        path = tmp_path / "production.txt"
        path.write_text(production_prompt_file(), encoding="utf-8")
        loaded = load_prompt_template(path)
        assert loaded.system == DEFAULT_SYSTEM_PROMPT.strip()
        assert "{recipe}" in loaded.user
        assert "{url}" in loaded.user
        assert "{language}" in loaded.user
