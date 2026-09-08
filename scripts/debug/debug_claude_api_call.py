#!/usr/bin/env python3
"""Debug script to show Claude API call step."""

import sys
import os
from pathlib import Path

# Load .env file if it exists
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.services.url_extractor import extract_recipe_content  # noqa: E402
from src.services.bedrock_client import BedrockClient  # noqa: E402


def main():
    url = "https://www.spicebar.de/rezepte/kuerbis-risotto-a-la-spicebar-289"
    language = "en"
    model = "sonet"

    # Check for API key
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY environment variable is required")
        print("Set it with: export ANTHROPIC_API_KEY=your_key_here")
        sys.exit(1)

    print("=" * 80)
    print("CLAUDE API CALL STEP")
    print("=" * 80)
    print(f"URL: {url}")
    print(f"Language: {language}")
    print(f"Model: {model}\n")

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

        # Call Claude API
        print("Calling Claude API...")
        bedrock_client = BedrockClient()
        json_response = bedrock_client.convert_recipe(
            recipe_text=recipe_text,
            url=url,
            language=language,
            model=model,
            image_urls=image_urls,
        )

        print("✅ Claude API call successful\n")

        print("=" * 80)
        print("CLAUDE API RESPONSE (first 1000 chars)")
        print("=" * 80)
        print(json_response[:1000])
        if len(json_response) > 1000:
            print(f"\n... (truncated, total length: {len(json_response)} characters)")
        print("=" * 80)

    except Exception as e:
        print(f"❌ ERROR: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
