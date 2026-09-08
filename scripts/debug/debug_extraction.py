#!/usr/bin/env python3
"""Debug script to show what text is extracted from a recipe URL."""

import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.services.url_extractor import extract_recipe_content  # noqa: E402


def main():
    url = "https://www.hellofresh.de/recipes/kartoffelklosse-mit-bacon-rahmschwammerln-631a02a8837df2d6af04e5b9"

    print("=" * 80)
    print("EXTRACTING RECIPE CONTENT FROM URL")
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

        print(f"Extracted text length: {len(recipe_text)} characters")
        print(f"Extracted images: {len(image_urls)} URLs\n")

        print("=" * 80)
        print("EXTRACTED RECIPE TEXT")
        print("=" * 80)
        print(recipe_text)
        print("\n" + "=" * 80)

        if image_urls:
            print("EXTRACTED IMAGE URLS")
            print("=" * 80)
            for i, img_url in enumerate(image_urls, 1):
                print(f"{i}. {img_url}")
            print("=" * 80 + "\n")
        else:
            print("NO IMAGES FOUND")
            print("=" * 80 + "\n")

        # Show what would be sent to Claude (build prompt manually to avoid API key requirement)
        print("=" * 80)
        print("PROMPT SENT TO CLAUDE")
        print("=" * 80)

        # Build the prompt the same way BedrockClient does
        prompt_template = """You are tasked with converting cooking recipes from natural language into a structured JSON format for a recipe database. You will extract and organize all recipe information according to a specific schema.

Here is the recipe text to convert:
<recipe_text>
{recipe}
</recipe_text>

Here is the target language for all titles and notes in the output:
<target_language>
{language}
</target_language>

Here is the source URL:
<source_url>
{url}
</source_url>
"""

        if image_urls:
            image_section = f"""

## Image URLs

The following image URLs were found on the recipe page:
{chr(10).join(f"- {img_url}" for img_url in image_urls[:50])}

Please identify which images are relevant to the recipe:
- **Include**: Images of the finished dish, ingredients, cooking steps, or preparation techniques
- **Exclude**: Ads, navigation icons, author photos, social media buttons, logos, or other non-recipe images

Prioritize the most relevant recipe images. Include relevant image URLs in the `images` array in your JSON response. If no images are relevant, include an empty `images` array.
"""
        else:
            image_section = ""

        full_prompt = (
            prompt_template.format(recipe=recipe_text, url=url, language="en") + image_section
        )
        print(full_prompt)
        print("=" * 80)
        print(f"\nTotal prompt length: {len(full_prompt)} characters")

    except Exception as e:
        print(f"ERROR: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
