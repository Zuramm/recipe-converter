"""Utility to load recipe schema from repository root."""

import json
from pathlib import Path
from typing import Dict, Any


def load_recipe_schema() -> Dict[str, Any]:
    """
    Load recipe.schema.json from repository root.

    Returns:
        Dictionary containing the JSON schema.

    Raises:
        FileNotFoundError: If recipe.schema.json is not found.
        json.JSONDecodeError: If the schema file is not valid JSON.
    """
    # Get repository root (assuming this file is in src/utils/)
    repo_root = Path(__file__).parent.parent.parent
    schema_path = repo_root / "recipe.schema.json"

    if not schema_path.exists():
        raise FileNotFoundError(
            f"Recipe schema not found at {schema_path}. "
            "Ensure recipe.schema.json exists in repository root."
        )

    with open(schema_path, "r", encoding="utf-8") as f:
        schema = json.load(f)

    return schema
