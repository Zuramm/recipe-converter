#!/usr/bin/env python3
"""Debug script to show language validation step."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.services.converter import validate_language  # noqa: E402
from src.utils.config import get_supported_languages  # noqa: E402


def main():
    test_languages = ["en", "de", "fr", "invalid", "es", "xx"]

    print("=" * 80)
    print("LANGUAGE VALIDATION STEP")
    print("=" * 80)
    print(f"Supported languages: {get_supported_languages()}\n")

    for lang in test_languages:
        print(f"Testing language: {lang}")
        result = validate_language(lang)
        if result:
            print(f"  ❌ INVALID: {result.error.message}")
        else:
            print("  ✅ VALID")
        print()


if __name__ == "__main__":
    main()
