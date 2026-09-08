#!/usr/bin/env python3
"""Debug script to show image validation step."""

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
from src.services.validator import (  # noqa: E402
    validate_json_schema,
    validate_indices,
    validate_tree_structure,
)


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
    print("IMAGE VALIDATION STEP")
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

        print(f"✅ Extracted {len(recipe_text)} characters")
        print(f"✅ Extracted {len(image_urls)} images from URL\n")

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

        # Validate JSON schema first
        print("Validating JSON schema...")
        schema_errors = validate_json_schema(recipe_data)
        if schema_errors:
            print("❌ Schema validation failed, skipping image validation")
            sys.exit(1)

        print("✅ JSON schema validation passed\n")

        # Validate indices
        print("Validating step indices...")
        index_errors = validate_indices(recipe_data)
        if index_errors:
            print("❌ Index validation failed, skipping image validation")
            sys.exit(1)

        print("✅ Index validation passed\n")

        # Validate tree structure
        print("Validating tree structure...")
        tree_errors = validate_tree_structure(recipe_data)
        if tree_errors:
            print("❌ Tree validation failed, skipping image validation")
            sys.exit(1)

        print("✅ Tree structure validation passed\n")

        # Validate images
        print("Validating and normalizing image URLs...")
        from urllib.parse import urljoin
        from pydantic import HttpUrl, ValidationError as PydanticValidationError

        original_images = recipe_data.get("images", [])
        if original_images is None:
            original_images = []

        print(f"Original images from Claude: {len(original_images)}")

        validated_images = []
        seen = set()
        filtered_count = 0

        for img_url in original_images:
            try:
                # Normalize relative URLs to absolute
                if not img_url.startswith(("http://", "https://")):
                    img_url = urljoin(str(url), img_url)

                # Validate URL format
                HttpUrl(img_url)

                # Deduplicate
                if img_url not in seen:
                    validated_images.append(img_url)
                    seen.add(img_url)
            except (PydanticValidationError, ValueError) as e:
                filtered_count += 1
                print(f"  ⚠️  Filtered invalid URL: {img_url} ({str(e)})")

        print("✅ Image validation complete\n")

        print("=" * 80)
        print("IMAGE VALIDATION RESULTS")
        print("=" * 80)
        print(f"Images extracted from URL: {len(image_urls)}")
        print(f"Images returned by Claude: {len(original_images)}")
        print(f"Invalid URLs filtered: {filtered_count}")
        print(f"Validated images: {len(validated_images)}\n")

        if validated_images:
            print("Validated image URLs:")
            for i, img_url in enumerate(validated_images, 1):
                print(f"  {i}. {img_url}")
        else:
            print("No validated images found")
        print("=" * 80)

    except Exception as e:
        print(f"❌ ERROR: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
