"""Unit tests for Bedrock request bodies and response parsing."""

import pytest

from src.services.bedrock_client import (
    DEFAULT_MAX_TOKENS,
    BedrockAPIError,
    build_bedrock_request_body,
    extract_bedrock_text,
    resolve_max_tokens,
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


def test_nova_pro_caps_max_tokens():
    body = build_bedrock_request_body(
        [{"role": "user", "content": "hello"}],
        max_tokens=DEFAULT_MAX_TOKENS,
        provider="amazon",
        model="nova-pro",
    )
    assert body["inferenceConfig"]["maxTokens"] == 10240
    assert resolve_max_tokens("nova-pro") == 10240


def test_nova_lite_keeps_default_max_tokens():
    body = build_bedrock_request_body(
        [{"role": "user", "content": "hello"}],
        max_tokens=DEFAULT_MAX_TOKENS,
        provider="amazon",
        model="nova-lite",
    )
    assert body["inferenceConfig"]["maxTokens"] == DEFAULT_MAX_TOKENS


def test_explicit_max_tokens_below_nova_pro_cap_is_kept():
    body = build_bedrock_request_body(
        [{"role": "user", "content": "hello"}],
        max_tokens=100,
        provider="amazon",
        model="nova-pro",
    )
    assert body["inferenceConfig"]["maxTokens"] == 100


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
