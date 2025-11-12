"""Recipe validation service for JSON schema and business rules."""

from typing import List

import jsonschema
from jsonschema import ValidationError as JSONSchemaValidationError

from src.models.validation import ValidationError
from src.utils.schema import load_recipe_schema
from src.utils.logging import get_logger

logger = get_logger(__name__)


def validate_json_schema(recipe_data: dict) -> List[ValidationError]:
    """
    Validate recipe against JSON schema (per FR-004).

    Args:
        recipe_data: Recipe data as dictionary

    Returns:
        List of ValidationError objects (empty if valid)
    """
    try:
        schema = load_recipe_schema()
        jsonschema.validate(instance=recipe_data, schema=schema)
        logger.info("JSON schema validation passed")
        return []
    except JSONSchemaValidationError as e:
        error_path = ".".join(str(p) for p in e.path) if e.path else "root"
        error_message = f"JSON schema validation failed at {error_path}: {e.message}"
        logger.warning(
            "JSON schema validation failed", extra={"error": error_message, "path": error_path}
        )
        return [
            ValidationError(
                type="JSON_SCHEMA_ERROR",
                message=error_message,
                details={"path": error_path, "schema_error": str(e)},
            )
        ]
    except Exception as e:
        error_message = f"Unexpected error during JSON schema validation: {str(e)}"
        logger.error("JSON schema validation error", extra={"error": str(e)})
        return [
            ValidationError(
                type="JSON_SCHEMA_ERROR",
                message=error_message,
                details={"error": str(e)},
            )
        ]
