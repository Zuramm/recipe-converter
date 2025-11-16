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
    create_max_retries_exceeded_error,
)
from src.utils.logging import get_logger

logger = get_logger(__name__)

# Constants
MAX_CONVERSION_ATTEMPTS = 4  # Initial attempt + 3 retries (per FR-008)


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
    Conversion orchestration with retry logic: URL extraction → Claude API → validation → retry if needed.

    Args:
        request: Conversion request with URL and language

    Returns:
        ConversionResponse with recipe, or ErrorResponse if conversion fails
    """
    logger.info(
        "Starting recipe conversion",
        extra={
            "url": str(request.url),
            "language": request.language,
        },
    )

    # Validate language (per FR-001)
    language_error = validate_language(request.language)
    if language_error:
        return language_error

    # Extract recipe content and images from URL (only once, reused for all retries)
    try:
        logger.info("Extracting recipe content and images from URL")
        extraction_result = extract_recipe_content(str(request.url), extract_images=True)

        # Handle return type: can be str or tuple[str, List[str]]
        if isinstance(extraction_result, tuple):
            recipe_text, image_urls = extraction_result
        else:
            recipe_text = extraction_result
            image_urls = []

        # Edge case: Validate recipe text length before processing
        if len(recipe_text) > 50000:
            logger.warning(
                "Recipe text is very long, may impact performance",
                extra={"length": len(recipe_text)},
            )
        if len(recipe_text) < 100:
            logger.warning(
                "Recipe text is very short, may not contain enough information",
                extra={"length": len(recipe_text)},
            )

        # Limit images to first 50 to avoid overwhelming the AI prompt
        original_image_count = len(image_urls)
        if len(image_urls) > 50:
            image_urls = image_urls[:50]
            logger.info(
                "Limited images to first 50",
                extra={
                    "original_count": original_image_count,
                    "limited_count": len(image_urls),
                },
            )

        logger.info(
            "Extracted recipe content and images",
            extra={"text_length": len(recipe_text), "image_count": len(image_urls)},
        )

    except URLExtractionError as e:
        logger.error("URL extraction failed", extra={"error": str(e)})
        return create_url_extraction_error(str(request.url), str(e))
    except Exception as e:
        # Handle image extraction failures gracefully (per FR-009)
        logger.warning(
            "Image extraction failed, continuing without images",
            extra={"url": str(request.url), "error": str(e)},
        )
        # Try to extract just text content without images
        try:
            recipe_text = extract_recipe_content(str(request.url), extract_images=False)
            image_urls = []
        except URLExtractionError as url_error:
            logger.error("URL extraction failed", extra={"error": str(url_error)})
            return create_url_extraction_error(str(request.url), str(url_error))

    # Retry loop: up to 3 retries, 4 total attempts (per FR-008)
    claude_client = ClaudeClient()
    conversation_history = []
    last_validation_errors: List[ValidationError] = []

    for attempt in range(1, MAX_CONVERSION_ATTEMPTS + 1):
        try:
            logger.info(
                "Claude API conversion attempt",
                extra={
                    "attempt": attempt,
                    "max_attempts": MAX_CONVERSION_ATTEMPTS,
                },
            )

            # Call Claude API (with feedback if retrying)
            if attempt == 1:
                json_response = claude_client.convert_recipe(
                    recipe_text=recipe_text,
                    url=str(request.url),
                    language=request.language,
                    model=request.model,
                    image_urls=image_urls,
                )
                # Store initial assistant response for conversation history
                conversation_history.append(
                    {
                        "role": "assistant",
                        "content": [{"type": "text", "text": json_response}],
                    }
                )
            else:
                # Retry with validation feedback
                validation_feedback = format_validation_errors_for_llm(last_validation_errors)
                json_response = claude_client.convert_recipe_with_feedback(
                    recipe_text=recipe_text,
                    url=str(request.url),
                    language=request.language,
                    model=request.model,
                    conversation_history=conversation_history,
                    validation_errors=validation_feedback,
                    image_urls=image_urls,
                )
                # Add user feedback and assistant response to history
                conversation_history.append(
                    {
                        "role": "user",
                        "content": validation_feedback,
                    }
                )
                conversation_history.append(
                    {
                        "role": "assistant",
                        "content": [{"type": "text", "text": json_response}],
                    }
                )

            # Parse JSON response
            json_text = _extract_json_from_response(json_response)
            try:
                recipe_data = json.loads(json_text)
            except json.JSONDecodeError as e:
                # Edge case: Invalid JSON from Claude
                logger.error(
                    "Failed to parse Claude response as JSON",
                    extra={
                        "attempt": attempt,
                        "error": str(e),
                    },
                )
                last_validation_errors = [
                    ValidationError(
                        type="JSON_SCHEMA_ERROR",
                        message=f"Invalid JSON response from Claude API: {str(e)}",
                        details={"error": str(e), "response_preview": json_text[:200]},
                    )
                ]
                if attempt == MAX_CONVERSION_ATTEMPTS:
                    return create_max_retries_exceeded_error(
                        MAX_CONVERSION_ATTEMPTS, last_validation_errors
                    )
                continue

            # Edge case: Check for missing required fields before validation
            required_fields = [
                "name",
                "description",
                "preparationDuration",
                "cookingDuration",
                "sourceUrl",
                "steps",
                "ingredients",
            ]
            missing_fields = [field for field in required_fields if field not in recipe_data]
            if missing_fields:
                logger.warning(
                    "Recipe data missing required fields",
                    extra={
                        "attempt": attempt,
                        "missing_fields": missing_fields,
                    },
                )
                last_validation_errors = [
                    ValidationError(
                        type="JSON_SCHEMA_ERROR",
                        message=f"Missing required fields: {', '.join(missing_fields)}",
                        details={"missing_fields": missing_fields},
                    )
                ]
                if attempt == MAX_CONVERSION_ATTEMPTS:
                    return create_max_retries_exceeded_error(
                        MAX_CONVERSION_ATTEMPTS, last_validation_errors
                    )
                continue

            # Validate recipe (per FR-004, FR-005, FR-006)
            logger.info("Validating recipe", extra={"attempt": attempt})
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

            # If validation passed, return success
            if not validation_errors:
                try:
                    # Handle optional images property (default to empty list if not present)
                    if "images" not in recipe_data:
                        recipe_data["images"] = []
                    elif recipe_data["images"] is None:
                        recipe_data["images"] = []

                    # Re-validate and re-normalize image URLs (per FR-003, FR-004, FR-005)
                    if recipe_data.get("images"):
                        from urllib.parse import urljoin
                        from pydantic import HttpUrl, ValidationError as PydanticValidationError

                        original_images = recipe_data["images"]
                        validated_images = []
                        seen = set()
                        source_url = str(request.url)

                        for img_url in original_images:
                            try:
                                # Normalize relative URLs to absolute
                                if not img_url.startswith(("http://", "https://")):
                                    img_url = urljoin(source_url, img_url)

                                # Validate URL format
                                HttpUrl(img_url)

                                # Deduplicate
                                if img_url not in seen:
                                    validated_images.append(img_url)
                                    seen.add(img_url)
                            except (PydanticValidationError, ValueError) as e:
                                # Filter out invalid URLs with logging
                                logger.debug(
                                    "Filtering out invalid image URL from Claude response",
                                    extra={"url": img_url, "error": str(e)},
                                )
                                continue

                        recipe_data["images"] = validated_images
                        logger.info(
                            "Validated and normalized image URLs",
                            extra={
                                "original_count": len(original_images),
                                "validated_count": len(validated_images),
                            },
                        )

                    recipe = Recipe(**recipe_data)
                    logger.info(
                        "Recipe conversion successful",
                        extra={
                            "attempt": attempt,
                            "image_count": len(recipe.images) if recipe.images else 0,
                        },
                    )
                    return ConversionResponse(recipe=recipe)
                except Exception as e:
                    # Edge case: Pydantic validation error (shouldn't happen after schema validation, but handle it)
                    logger.error(
                        "Failed to create Recipe object from validated data",
                        extra={
                            "attempt": attempt,
                            "error": str(e),
                        },
                    )
                    last_validation_errors = [
                        ValidationError(
                            type="JSON_SCHEMA_ERROR",
                            message=f"Failed to create recipe object: {str(e)}",
                            details={"error": str(e)},
                        )
                    ]
                if attempt == MAX_CONVERSION_ATTEMPTS:
                    return create_max_retries_exceeded_error(
                        MAX_CONVERSION_ATTEMPTS, last_validation_errors
                    )
                    continue

            # Validation failed - log retry reason (per FR-013)
            last_validation_errors = validation_errors
            logger.warning(
                "Recipe validation failed, will retry",
                extra={
                    "attempt": attempt,
                    "error_count": len(validation_errors),
                    "errors": [e.type for e in validation_errors],
                },
            )

            # If this was the last attempt, return max retries error
            if attempt == MAX_CONVERSION_ATTEMPTS:
                logger.error(
                    "Max retries exceeded",
                    extra={
                        "attempts": MAX_CONVERSION_ATTEMPTS,
                    },
                )
                return create_max_retries_exceeded_error(
                    MAX_CONVERSION_ATTEMPTS, last_validation_errors
                )

        except ClaudeAPIError as e:
            # LLM API errors are unrecoverable - return immediately (per FR-003)
            logger.error("Claude API error", extra={"error": str(e)})
            return create_llm_api_error(str(e))
        except json.JSONDecodeError as e:
            # This should not be reached due to earlier handling, but keep as fallback
            logger.error(
                "Failed to parse Claude API response as JSON",
                extra={"attempt": attempt, "error": str(e)},
            )
            # Treat JSON decode error as validation error for retry
            last_validation_errors = [
                ValidationError(
                    type="JSON_SCHEMA_ERROR",
                    message=f"Invalid JSON response: {str(e)}",
                    details={"error": str(e)},
                )
            ]
            if attempt == MAX_CONVERSION_ATTEMPTS:
                return create_max_retries_exceeded_error(
                    MAX_CONVERSION_ATTEMPTS, last_validation_errors
                )
            continue
        except Exception as e:
            logger.error(
                "Unexpected error during conversion",
                extra={"attempt": attempt, "error": str(e)},
            )
            return create_llm_api_error(f"Unexpected error: {str(e)}")

    # Should never reach here, but just in case
    return create_max_retries_exceeded_error(MAX_CONVERSION_ATTEMPTS, last_validation_errors)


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

    Converts validation errors into a human-readable format that can be fed back
    to Claude API to help it correct the recipe structure.

    Args:
        validation_errors: List of validation errors to format

    Returns:
        Formatted error message string for LLM, or empty string if no errors
    """
    if not validation_errors:
        return ""

    error_messages = [
        "The recipe conversion has the following validation errors that need to be fixed:\n"
    ]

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
