#!/usr/bin/env python3
"""Debug script to show URL extraction step."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.services.url_extractor import extract_recipe_content  # noqa: E402


def main():
    url = "https://www.spicebar.de/rezepte/kuerbis-risotto-a-la-spicebar-289"

    print("=" * 80)
    print("URL EXTRACTION STEP")
    print("=" * 80)
    print(f"URL: {url}\n")

    try:
        # Extract content and images
        extraction_result = extract_recipe_content(url, extract_images=True)

        if isinstance(extraction_result, tuple):
            recipe_text, image_urls = extraction_result
        else:
            recipe_text = extraction_result
            image_urls = []

        print("✅ Extraction successful")
        print(f"Extracted text length: {len(recipe_text)} characters")
        print(f"Extracted images: {len(image_urls)} URLs\n")

        print("=" * 80)
        print("EXTRACTED RECIPE TEXT (first 500 chars)")
        print("=" * 80)
        print(recipe_text[:500])
        if len(recipe_text) > 500:
            print(f"\n... (truncated, total length: {len(recipe_text)} characters)")
        print("\n" + "=" * 80)

        if image_urls:
            print("EXTRACTED IMAGE URLS")
            print("=" * 80)
            for i, img_url in enumerate(image_urls[:10], 1):  # Show first 10
                print(f"{i}. {img_url}")
            if len(image_urls) > 10:
                print(f"\n... (showing first 10 of {len(image_urls)} images)")
            print("=" * 80 + "\n")
        else:
            print("NO IMAGES FOUND")
            print("=" * 80 + "\n")

    except Exception as e:
        print(f"❌ ERROR: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
