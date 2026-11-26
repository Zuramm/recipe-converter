"""Environment variable management for Recipe Converter API."""

import os
from dataclasses import dataclass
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


@dataclass(frozen=True)
class ModelOption:
    """User-facing model option backed by a Bedrock EU inference profile."""

    id: str
    api_model: str
    name: str
    provider: str
    tier: str
    comparable_to: str
    weight: float
    description: str
    is_default: bool = False
    # Bedrock rejects maxTokens above this. None means the shared default is fine.
    max_output_tokens: int | None = None


# Haiku-class = fast/cheap; Sonnet-class = balanced; Opus-class = premium.
AVAILABLE_MODELS: tuple[ModelOption, ...] = (
    ModelOption(
        id="haiku",
        api_model="eu.anthropic.claude-haiku-4-5-20251001-v1:0",
        name="Claude Haiku 4.5",
        provider="anthropic",
        tier="fast",
        comparable_to="haiku",
        weight=1.0,
        description="Fast, low-cost Claude. Best for straightforward recipes.",
    ),
    ModelOption(
        id="nova-lite",
        api_model="eu.amazon.nova-2-lite-v1:0",
        name="Amazon Nova 2 Lite",
        provider="amazon",
        tier="fast",
        comparable_to="haiku",
        weight=1.0,
        description="Amazon's Haiku-class model: fast and inexpensive.",
    ),
    ModelOption(
        id="sonet",
        api_model="eu.anthropic.claude-sonnet-4-6",
        name="Claude Sonnet 4.6",
        provider="anthropic",
        tier="balanced",
        comparable_to="sonet",
        weight=2.0,
        description="Balanced quality and cost. Default for conversions.",
        is_default=True,
    ),
    ModelOption(
        id="nova-pro",
        api_model="eu.amazon.nova-pro-v1:0",
        name="Amazon Nova Pro",
        provider="amazon",
        tier="balanced",
        comparable_to="sonet",
        weight=2.0,
        description="Amazon's Sonnet-class model: stronger than Nova Lite.",
        # Nova Pro (v1) rejects maxTokens outside 1..10240.
        max_output_tokens=10240,
    ),
    ModelOption(
        id="opus",
        api_model="eu.anthropic.claude-opus-4-6-v1",
        name="Claude Opus 4.6",
        provider="anthropic",
        tier="premium",
        comparable_to="opus",
        weight=4.0,
        description="Highest-quality Claude. Slowest and most expensive.",
    ),
)

DEFAULT_MODEL = next(m.id for m in AVAILABLE_MODELS if m.is_default)
MODEL_BY_ID = {m.id: m for m in AVAILABLE_MODELS}
MODEL_IDENTIFIERS = {m.id: m.api_model for m in AVAILABLE_MODELS}
MODEL_WEIGHTS = {m.id: m.weight for m in AVAILABLE_MODELS}


def get_model_option(user_model: str) -> ModelOption:
    """Look up a catalog entry by user-friendly model name."""
    if user_model not in MODEL_BY_ID:
        raise ValueError(
            f"Invalid model '{user_model}'. Valid models: {list(MODEL_IDENTIFIERS.keys())}"
        )
    return MODEL_BY_ID[user_model]


def get_model_identifier(user_model: str) -> str:
    """Get Bedrock EU inference profile ID from a user-friendly model name."""
    return get_model_option(user_model).api_model


def list_model_ids() -> list[str]:
    """Return known user-facing model ids in catalog order."""
    return [m.id for m in AVAILABLE_MODELS]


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
