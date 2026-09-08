#!/usr/bin/env python3
"""Debug script to show prompt building step."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.services.url_extractor import extract_recipe_content  # noqa: E402
from src.services.bedrock_client import BedrockClient  # noqa: E402


def main():
    url = "https://www.spicebar.de/rezepte/kuerbis-risotto-a-la-spicebar-289"
    language = "en"

    print("=" * 80)
    print("PROMPT BUILDING STEP")
    print("=" * 80)
    print(f"URL: {url}")
    print(f"Language: {language}\n")

    try:
        # Extract content and images first
        print("Extracting recipe content...")
        extraction_result = extract_recipe_content(url, extract_images=True)

        if isinstance(extraction_result, tuple):
            recipe_text, image_urls = extraction_result
        else:
            recipe_text = extraction_result
            image_urls = []

        print(f"✅ Extracted {len(recipe_text)} characters and {len(image_urls)} images\n")

        # Build prompt
        print("Building prompt...")
        bedrock_client = BedrockClient()
        prompt = bedrock_client._build_conversion_prompt(
            recipe_text=recipe_text,
            url=url,
            language=language,
            image_urls=image_urls,
        )

        print("✅ Prompt built successfully\n")

        print("=" * 80)
        print("BUILT PROMPT")
        print("=" * 80)
        print(prompt)
        print("=" * 80)
        print(f"\nTotal prompt length: {len(prompt)} characters")

    except Exception as e:
        print(f"❌ ERROR: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
