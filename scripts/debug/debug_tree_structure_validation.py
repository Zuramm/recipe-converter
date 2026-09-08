#!/usr/bin/env python3
"""Debug script to show tree structure validation step."""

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
    print("TREE STRUCTURE VALIDATION STEP")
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

        # Validate JSON schema first
        print("Validating JSON schema...")
        schema_errors = validate_json_schema(recipe_data)
        if schema_errors:
            print("❌ Schema validation failed, skipping tree validation")
            sys.exit(1)

        print("✅ JSON schema validation passed\n")

        # Validate indices
        print("Validating step indices...")
        index_errors = validate_indices(recipe_data)
        if index_errors:
            print("❌ Index validation failed, skipping tree validation")
            sys.exit(1)

        print("✅ Index validation passed\n")

        # Validate tree structure
        print("Validating tree structure...")
        validation_errors = validate_tree_structure(recipe_data)

        if validation_errors:
            print(f"❌ Tree structure validation failed ({len(validation_errors)} errors)\n")
            print("=" * 80)
            print("VALIDATION ERRORS")
            print("=" * 80)
            for i, error in enumerate(validation_errors, 1):
                print(f"\n{i}. {error.type}: {error.message}")
                if error.details:
                    print(f"   Details: {error.details}")
            print("=" * 80)
        else:
            print("✅ Tree structure validation passed\n")

            # Show tree structure
            print("=" * 80)
            print("TREE STRUCTURE")
            print("=" * 80)
            steps = recipe_data.get("steps", [])
            root_count = sum(1 for step in steps if not step.get("requires", []))

            print(f"Total steps: {len(steps)}")
            print(f"Root steps: {root_count}\n")

            # Build dependency graph
            adjacency_list = [[] for _ in range(len(steps))]
            for step_idx, step in enumerate(steps):
                requires = step.get("requires", [])
                for req_idx in requires:
                    if isinstance(req_idx, int) and 0 <= req_idx < len(steps):
                        adjacency_list[req_idx].append(step_idx)

            # Print tree structure
            def print_tree(node_idx, indent=0, visited=None):
                if visited is None:
                    visited = set()
                if node_idx in visited:
                    return
                visited.add(node_idx)

                step = steps[node_idx]
                title = step.get("title", "N/A")
                prefix = "  " * indent + ("└─ " if indent > 0 else "")
                print(f"{prefix}Step {node_idx}: '{title}'")

                children = adjacency_list[node_idx]
                for child_idx in children:
                    print_tree(child_idx, indent + 1, visited)

            # Find root
            root_indices = [idx for idx, step in enumerate(steps) if not step.get("requires", [])]
            if root_indices:
                print("Dependency tree:")
                for root_idx in root_indices:
                    print_tree(root_idx)
            print("=" * 80)

    except Exception as e:
        print(f"❌ ERROR: {e}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
