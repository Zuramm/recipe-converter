"""Environment variable management for Recipe Converter API."""

import os
from pathlib import Path
from typing import List

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def get_supported_languages() -> List[str]:
    """
    Get list of supported languages from environment variable or default.

    Returns:
        List of ISO 639-1 language codes (e.g., ['en', 'de', 'fr'])
    """
    languages_str = os.getenv("SUPPORTED_LANGUAGES", "en,de,fr,es,it,pt,nl,pl,ru,ja,ko,zh")
    languages = [lang.strip().lower() for lang in languages_str.split(",") if lang.strip()]
    return languages


def is_language_supported(language: str) -> bool:
    """
    Check if a language code is in the supported languages list.

    Args:
        language: ISO 639-1 language code to check

    Returns:
        True if language is supported, False otherwise
    """
    supported = get_supported_languages()
    return language.lower() in supported


# User-friendly names → Bedrock EU inference profile IDs
MODEL_IDENTIFIERS = {
    "haiku": "eu.anthropic.claude-haiku-4-5-20251001-v1:0",
    "sonet": "eu.anthropic.claude-sonnet-4-6",
}


def get_model_identifier(user_model: str) -> str:
    """
    Get Bedrock inference profile ID from user-friendly model name.

    Args:
        user_model: User-friendly model name ("haiku" or "sonet")

    Returns:
        Bedrock EU inference profile ID

    Raises:
        ValueError: If user_model is not a valid model name
    """
    if user_model not in MODEL_IDENTIFIERS:
        raise ValueError(
            f"Invalid model '{user_model}'. Valid models: {list(MODEL_IDENTIFIERS.keys())}"
        )
    return MODEL_IDENTIFIERS[user_model]


def get_payload_bucket_name() -> str:
    """S3 bucket for Bedrock invoke payloads (Step Functions path)."""
    bucket = os.getenv("PAYLOAD_BUCKET_NAME")
    if not bucket:
        raise ValueError("PAYLOAD_BUCKET_NAME environment variable is required")
    return bucket


def get_connections_table_name() -> str:
    return os.getenv("CONNECTIONS_TABLE_NAME", "recipe-converter-ws-connections-dev")


def get_state_machine_arn() -> str:
    arn = os.getenv("STATE_MACHINE_ARN")
    if not arn:
        raise ValueError("STATE_MACHINE_ARN environment variable is required")
    return arn


def get_websocket_url() -> str:
    return os.getenv("WEBSOCKET_URL", "")
