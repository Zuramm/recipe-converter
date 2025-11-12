"""Main conversion orchestration service."""

import json
import re
from typing import List, Union

from src.models.request import ConversionRequest
from src.models.response import ConversionResponse, ErrorResponse
from src.models.recipe import Recipe
from src.models.validation import ValidationError
from src.services.url_extractor import extract_recipe_content, URLExtractionError
from src.services.claude_client import ClaudeClient, ClaudeAPIError
from src.services.validator import (
    validate_json_schema,
    validate_indices,
    validate_tree_structure,
)
from src.utils.config import is_language_supported, get_supported_languages
from src.utils.errors import (
    create_invalid_language_error,
    create_url_extraction_error,
    create_llm_api_error,
    create_validation_failed_error,
)
from src.utils.logging import get_logger

logger = get_logger(__name__)


def validate_language(language: str) -> ErrorResponse | None:
    """
    Validate language parameter against allowlist (per FR-001).

    Args:
        language: Language code to validate

    Returns:
        ErrorResponse if invalid, None if valid
    """
    if not is_language_supported(language):
        supported = get_supported_languages()
        logger.warning(
            "Invalid language requested",
            extra={"language": language, "supported": supported},
        )
        return create_invalid_language_error(language, supported)
    return None


def convert_recipe(
    request: ConversionRequest,
) -> Union[ConversionResponse, ErrorResponse]:
    """
    Basic conversion orchestration: URL extraction → Claude API → return response (no validation yet).

    Args:
        request: Conversion request with URL, ID, and language

    Returns:
        ConversionResponse with recipe, or ErrorResponse if conversion fails
    """
    logger.info(
        "Starting recipe conversion",
        extra={
            "recipe_id": request.id,
            "url": str(request.url),
            "language": request.language,
        },
    )

    # Validate language (per FR-001)
    language_error = validate_language(request.language)
    if language_error:
        return language_error

    # Extract recipe content from URL
    try:
        logger.info("Extracting recipe content from URL", extra={"recipe_id": request.id})
        recipe_text = extract_recipe_content(str(request.url))
    except URLExtractionError as e:
        logger.error("URL extraction failed", extra={"recipe_id": request.id, "error": str(e)})
        return create_url_extraction_error(str(request.url), str(e))

    # Call Claude API for conversion
    try:
        logger.info("Calling Claude API for conversion", extra={"recipe_id": request.id})
        claude_client = ClaudeClient()
        json_response = claude_client.convert_recipe(
            recipe_text=recipe_text,
            recipe_id=request.id,
            url=str(request.url),
            language=request.language,
        )
    except ClaudeAPIError as e:
        logger.error("Claude API error", extra={"recipe_id": request.id, "error": str(e)})
        return create_llm_api_error(str(e))

    # Parse JSON response (extract JSON from code block if present)
    try:
        # Extract JSON from response - Claude may include analysis and JSON code block
        json_text = _extract_json_from_response(json_response)
        recipe_data = json.loads(json_text)

        # Validate recipe (per FR-004, FR-005, FR-006)
        logger.info("Validating recipe", extra={"recipe_id": request.id})
        validation_errors = []

        # JSON schema validation
        schema_errors = validate_json_schema(recipe_data)
        validation_errors.extend(schema_errors)

        # Index validation (only if schema validation passed)
        if not schema_errors:
            index_errors = validate_indices(recipe_data)
            validation_errors.extend(index_errors)

            # Tree structure validation (only if index validation passed)
            if not index_errors:
                tree_errors = validate_tree_structure(recipe_data)
                validation_errors.extend(tree_errors)

        # If validation failed, return error (retry logic will be added in US3)
        if validation_errors:
            logger.warning(
                "Recipe validation failed",
                extra={"recipe_id": request.id, "error_count": len(validation_errors)},
            )
            return create_validation_failed_error(validation_errors)

        # Create Recipe object from validated data
        recipe = Recipe(**recipe_data)
        logger.info("Recipe conversion successful", extra={"recipe_id": request.id})
        return ConversionResponse(recipe=recipe)
    except json.JSONDecodeError as e:
        logger.error(
            "Failed to parse Claude API response as JSON",
            extra={"recipe_id": request.id, "error": str(e)},
        )
        return create_llm_api_error(f"Invalid JSON response from Claude API: {str(e)}")
    except Exception as e:
        logger.error(
            "Failed to create recipe from Claude API response",
            extra={"recipe_id": request.id, "error": str(e)},
        )
        return create_llm_api_error(f"Failed to process Claude API response: {str(e)}")


def _extract_json_from_response(response_text: str) -> str:
    """
    Extract JSON from Claude response which may include analysis and JSON code block.

    Args:
        response_text: Full response text from Claude API

    Returns:
        JSON string extracted from response

    Raises:
        ValueError: If no valid JSON found in response
    """
    # Try to find JSON code block (```json ... ```)
    # Pattern to match JSON code blocks
    json_block_pattern = r"```(?:json)?\s*(\{.*?\})\s*```"
    match = re.search(json_block_pattern, response_text, re.DOTALL)
    if match:
        return match.group(1)

    # Try to find JSON object directly (starts with { and ends with })
    json_object_pattern = r"(\{.*\})"
    match = re.search(json_object_pattern, response_text, re.DOTALL)
    if match:
        json_candidate = match.group(1)
        # Validate it's valid JSON by trying to parse it
        try:
            json.loads(json_candidate)
            return json_candidate
        except json.JSONDecodeError:
            pass

    # If no JSON found, try parsing the whole response
    try:
        json.loads(response_text)
        return response_text
    except json.JSONDecodeError:
        raise ValueError("No valid JSON found in Claude API response")


def format_validation_errors_for_llm(validation_errors: List[ValidationError]) -> str:
    """
    Format validation errors for LLM feedback (per FR-007).

    Args:
        validation_errors: List of validation errors

    Returns:
        Formatted error message string for LLM
    """
    if not validation_errors:
        return ""

    error_messages = []
    error_messages.append(
        "The recipe conversion has the following validation errors that need to be fixed:\n"
    )

    for i, error in enumerate(validation_errors, 1):
        error_msg = f"{i}. {error.type}: {error.message}"
        if error.details:
            # Add relevant details
            details_str = ", ".join(f"{k}: {v}" for k, v in error.details.items() if v is not None)
            if details_str:
                error_msg += f" ({details_str})"
        error_messages.append(error_msg)

    error_messages.append(
        "\nPlease correct these errors and return a valid recipe JSON that passes all validation checks."
    )

    return "\n".join(error_messages)
