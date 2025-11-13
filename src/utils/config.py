"""Environment variable management for Recipe Converter API."""

import os
from typing import List


def get_anthropic_api_key() -> str:
    """
    Get Anthropic API key from environment variable.

    Returns:
        API key string

    Raises:
        ValueError: If ANTHROPIC_API_KEY is not set
    """
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise ValueError(
            "ANTHROPIC_API_KEY environment variable is required. "
            "Set it in your .env file or environment."
        )
    return api_key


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
