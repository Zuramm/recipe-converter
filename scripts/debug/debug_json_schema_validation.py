#!/usr/bin/env python3
"""Debug script to show JSON schema validation step."""

import sys
import json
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
from src.services.converter import _extract_json_from_response  # noqa: E402
from src.services.validator import validate_json_schema  # noqa: E402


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
    print("JSON SCHEMA VALIDATION STEP")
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

        # Extract JSON
        print("Extracting JSON from response...")
        json_text = _extract_json_from_response(json_response)
        recipe_data = json.loads(json_text)

        print("✅ JSON extracted and parsed\n")

        # Validate JSON schema
        print("Validating JSON schema...")
        validation_errors = validate_json_schema(recipe_data)

        if validation_errors:
            print(f"❌ Schema validation failed ({len(validation_errors)} errors)\n")
            print("=" * 80)
            print("VALIDATION ERRORS")
            print("=" * 80)
            for i, error in enumerate(validation_errors, 1):
                print(f"\n{i}. {error.type}: {error.message}")
                if error.details:
                    print(f"   Details: {error.details}")
            print("=" * 80)
        else:
            print("✅ JSON schema validation passed\n")

            print("=" * 80)
            print("VALIDATED RECIPE DATA")
            print("=" * 80)
            print(f"Recipe name: {recipe_data.get('name', 'N/A')}")
            print(f"Description: {recipe_data.get('description', 'N/A')[:100]}...")
            print(f"Preparation duration: {recipe_data.get('preparationDuration', 'N/A')}")
            print(f"Cooking duration: {recipe_data.get('cookingDuration', 'N/A')}")
            print(f"Number of steps: {len(recipe_data.get('steps', []))}")
            print(f"Number of ingredients: {len(recipe_data.get('ingredients', []))}")
            print("=" * 80)

    except Exception as e:
        print(f"❌ ERROR: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
