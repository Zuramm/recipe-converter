"""Backward-compatible re-exports; implementation lives in bedrock_client."""

from src.services.bedrock_client import (  # noqa: F401
    DEFAULT_CONVERSION_PROMPT,
    DEFAULT_SYSTEM_PROMPT,
    BedrockAPIError,
    BedrockClient,
    ClaudeAPIError,
    ClaudeClient,
    build_bedrock_request_body,
    build_conversion_prompt,
    normalize_messages_for_bedrock,
    production_prompt_file,
    resolve_prompt_defaults,
)
