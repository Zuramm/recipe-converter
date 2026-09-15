"""Unit tests for Bedrock request bodies and response parsing."""

import pytest

from src.services.bedrock_client import (
    BedrockAPIError,
    build_bedrock_request_body,
    extract_bedrock_text,
)
from src.utils.model_selection import ModelSelection


def test_anthropic_request_body():
    body = build_bedrock_request_body(
        [{"role": "user", "content": "hello"}],
        system_prompt="sys",
        max_tokens=100,
        provider="anthropic",
    )
    assert body["anthropic_version"] == "bedrock-2023-05-31"
    assert body["max_tokens"] == 100
    assert body["system"] == "sys"
    assert body["messages"][0]["content"] == "hello"


def test_nova_request_body():
    body = build_bedrock_request_body(
        [{"role": "user", "content": "hello"}],
        system_prompt="sys",
        max_tokens=100,
        provider="amazon",
    )
    assert body["schemaVersion"] == "messages-v1"
    assert body["inferenceConfig"]["maxTokens"] == 100
    assert body["system"] == [{"text": "sys"}]
    assert body["messages"][0]["content"] == [{"text": "hello"}]


def test_extract_anthropic_text():
    text = extract_bedrock_text({"content": [{"type": "text", "text": "recipe json"}]})
    assert text == "recipe json"


def test_extract_nova_text():
    text = extract_bedrock_text(
        {"output": {"message": {"role": "assistant", "content": [{"text": "nova json"}]}}}
    )
    assert text == "nova json"


def test_extract_missing_text_raises():
    with pytest.raises(BedrockAPIError):
        extract_bedrock_text({"output": {}})


def test_nova_lite_uses_amazon_provider():
    assert ModelSelection.get_provider("nova-lite") == "amazon"
    assert ModelSelection.get_provider("haiku") == "anthropic"
