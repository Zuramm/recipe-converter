"""Main conversion orchestration service."""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import List, Optional, Tuple, Union

from src.models.request import ConversionRequest
from src.models.response import ConversionResponse, ErrorResponse
from src.models.recipe import Recipe
from src.models.validation import ValidationError
from src.services.url_extractor import extract_recipe_content, URLExtractionError
from src.services.bedrock_client import BedrockClient, BedrockAPIError
from src.services.postprocess import postprocess_llm_recipe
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


def _source_url(request: ConversionRequest) -> str:
    """Request URL string, or empty when converting posted text."""
    return request.source_url_str()


@dataclass
class ConversionAttemptTrace:
    """One LLM attempt captured for eval collection."""

    attempt_number: int
    started_at: datetime
    duration_ms: int
    raw_response: str
    parsed_recipe: Optional[dict]
    validation_errors: List[dict]
    retry_reason: Optional[str]
    usage: dict


@dataclass
class ConversionTrace:
    """Full conversion trace for eval collection. Does not affect conversion results."""

    extracted_text: Optional[str] = None
    image_urls: List[str] = field(default_factory=list)
    extraction_error: Optional[str] = None
    attempts: List[ConversionAttemptTrace] = field(default_factory=list)
    prompt_text: Optional[str] = None
    api_model: Optional[str] = None


def _usage_from_client(client: BedrockClient) -> dict:
    meta = getattr(client, "last_call_meta", None) or {}
    input_tokens = meta.get("input_tokens")
    output_tokens = meta.get("output_tokens")
    return {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "usage_unavailable": input_tokens is None and output_tokens is None,
        "estimated_cost_usd": None,
        "api_model": meta.get("api_model"),
        "prompt": meta.get("prompt"),
    }


def _validation_error_dicts(errors: List[ValidationError]) -> List[dict]:
    return [{"type": e.type, "message": e.message, "details": e.details} for e in errors]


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
    result, _trace = convert_recipe_traced(request)
    return result


def convert_recipe_traced(
    request: ConversionRequest,
    recipe_text: Optional[str] = None,
    image_urls: Optional[List[str]] = None,
    prompt_template: Optional[str] = None,
    system_prompt: Optional[str] = None,
) -> Tuple[Union[ConversionResponse, ErrorResponse], ConversionTrace]:
    """
    Same conversion loop as convert_recipe, plus an eval trace.

    If recipe_text is provided, URL extraction is skipped.
    If the request includes text (and recipe_text is omitted), that text is used instead of fetching the URL.
    If prompt_template is provided, it replaces the production conversion prompt.
    If system_prompt is provided, it is sent as the Claude system message.
    """
    trace = ConversionTrace()

    def done(
        result: Union[ConversionResponse, ErrorResponse],
    ) -> Tuple[Union[ConversionResponse, ErrorResponse], ConversionTrace]:
        return result, trace

    logger.info(
        "Starting recipe conversion",
        extra={
            "url": _source_url(request) or None,
            "has_text": request.text is not None,
            "language": request.language,
        },
    )

    # Validate language (per FR-001)
    language_error = validate_language(request.language)
    if language_error:
        return done(language_error)

    if recipe_text is None and request.text is not None:
        recipe_text = request.text

    provided_text = recipe_text is not None
    if provided_text:
        recipe_text = recipe_text or ""
        image_urls = list(image_urls or [])
        trace.extracted_text = recipe_text
        trace.image_urls = image_urls
    else:
        image_urls = []

    # Extract recipe content and images from URL (only once, reused for all retries)
    try:
        if provided_text:
            extraction_result = None
        else:
            logger.info("Extracting recipe content and images from URL")
            extraction_result = extract_recipe_content(_source_url(request), extract_images=True)

        # Handle return type: can be str or tuple[str, List[str]]
        if not provided_text:
            if isinstance(extraction_result, tuple):
                recipe_text, image_urls = extraction_result
            else:
                recipe_text = extraction_result
                image_urls = []
            trace.extracted_text = recipe_text
            trace.image_urls = list(image_urls or [])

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

        logger.info(
            "Extracted recipe content and images",
            extra={"text_length": len(recipe_text), "image_count": len(image_urls)},
        )

    except URLExtractionError as e:
        logger.error("URL extraction failed", extra={"error": str(e)})
        trace.extraction_error = str(e)
        return done(create_url_extraction_error(_source_url(request), str(e)))
    except Exception as e:
        # Handle image extraction failures gracefully (per FR-009)
        if provided_text:
            raise
        logger.warning(
            "Image extraction failed, continuing without images",
            extra={"url": _source_url(request), "error": str(e)},
        )
        # Try to extract just text content without images
        try:
            recipe_text = extract_recipe_content(_source_url(request), extract_images=False)
            image_urls = []
            trace.extracted_text = recipe_text
            trace.image_urls = []
        except URLExtractionError as url_error:
            logger.error("URL extraction failed", extra={"error": str(url_error)})
            trace.extraction_error = str(url_error)
            return done(create_url_extraction_error(_source_url(request), str(url_error)))

    # Retry loop: up to 3 retries, 4 total attempts (per FR-008)
    bedrock_client = BedrockClient()
    conversation_history = []
    last_validation_errors: List[ValidationError] = []

    for attempt in range(1, MAX_CONVERSION_ATTEMPTS + 1):
        attempt_started = datetime.now(timezone.utc)
        json_response = ""
        parsed_for_trace = None
        try:
            logger.info(
                "Claude API conversion attempt",
                extra={
                    "attempt": attempt,
                    "max_attempts": MAX_CONVERSION_ATTEMPTS,
                },
            )

            def record_attempt(
                retry_reason: Optional[str] = None,
                extra_errors: Optional[List[ValidationError]] = None,
            ) -> None:
                usage_meta = _usage_from_client(bedrock_client)
                if usage_meta.get("prompt"):
                    trace.prompt_text = usage_meta.get("prompt")
                if usage_meta.get("api_model"):
                    trace.api_model = usage_meta.get("api_model")
                errors_src = extra_errors if extra_errors is not None else last_validation_errors
                now = datetime.now(timezone.utc)
                trace.attempts.append(
                    ConversionAttemptTrace(
                        attempt_number=attempt,
                        started_at=attempt_started,
                        duration_ms=int((now - attempt_started).total_seconds() * 1000),
                        raw_response=json_response or "",
                        parsed_recipe=parsed_for_trace,
                        validation_errors=_validation_error_dicts(errors_src or []),
                        retry_reason=retry_reason,
                        usage={
                            "input_tokens": usage_meta.get("input_tokens"),
                            "output_tokens": usage_meta.get("output_tokens"),
                            "usage_unavailable": usage_meta.get("usage_unavailable", True),
                            "estimated_cost_usd": usage_meta.get("estimated_cost_usd"),
                        },
                    )
                )

            # Call Claude API (with feedback if retrying)
            if attempt == 1:
                json_response = bedrock_client.convert_recipe(
                    recipe_text=recipe_text,
                    url=_source_url(request),
                    language=request.language,
                    model=request.model,
                    prompt_template=prompt_template,
                    system_prompt=system_prompt,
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
                json_response = bedrock_client.convert_recipe_with_feedback(
                    recipe_text=recipe_text,
                    url=_source_url(request),
                    language=request.language,
                    model=request.model,
                    conversation_history=conversation_history,
                    validation_errors=validation_feedback,
                    prompt_template=prompt_template,
                    system_prompt=system_prompt,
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
                retry_reason = last_validation_errors[0].message
                record_attempt(retry_reason=retry_reason)
                if attempt == MAX_CONVERSION_ATTEMPTS:
                    return done(
                        create_max_retries_exceeded_error(
                            MAX_CONVERSION_ATTEMPTS, last_validation_errors
                        )
                    )
                continue

            processed = postprocess_llm_recipe(
                recipe_data,
                source_url=_source_url(request) or None,
                image_urls=image_urls,
            )
            if not processed.ok:
                last_validation_errors = processed.errors
                parsed_for_trace = processed.recipe or recipe_data
                retry_reason = (
                    processed.errors[0].message if processed.errors else "postprocess failed"
                )
                logger.error("Postprocess rejected recipe: %s", retry_reason)
                record_attempt(retry_reason=retry_reason)
                if attempt == MAX_CONVERSION_ATTEMPTS:
                    return done(
                        create_max_retries_exceeded_error(
                            MAX_CONVERSION_ATTEMPTS, last_validation_errors
                        )
                    )
                continue

            recipe_data = processed.recipe
            parsed_for_trace = recipe_data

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
                        source_url = _source_url(request)

                        for img_url in original_images:
                            try:
                                # Normalize relative URLs to absolute
                                if not img_url.startswith(("http://", "https://")):
                                    if not source_url:
                                        continue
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
                    parsed_for_trace = recipe_data
                    record_attempt(retry_reason=None)
                    return done(ConversionResponse(recipe=recipe))
                except Exception as e:
                    # Edge case: Pydantic validation error (shouldn't happen after schema validation, but handle it)
                    logger.error(
                        "Failed to create Recipe object: %s",
                        e,
                        extra={"attempt": attempt},
                    )
                    validation_errors = [
                        ValidationError(
                            type="JSON_SCHEMA_ERROR",
                            message=f"Failed to create recipe object: {e}",
                            details={"error": str(e)},
                        )
                    ]

            # Validation failed - log retry reason (per FR-013)
            last_validation_errors = validation_errors
            first = validation_errors[0].message if validation_errors else "validation failed"
            logger.warning(
                "Recipe validation failed, will retry: %s",
                first,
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
                record_attempt(retry_reason="max retries exceeded")
                return done(
                    create_max_retries_exceeded_error(
                        MAX_CONVERSION_ATTEMPTS, last_validation_errors
                    )
                )
            record_attempt(
                retry_reason=(
                    validation_errors[0].message if validation_errors else "validation failed"
                )
            )

        except BedrockAPIError as e:
            # LLM API errors are unrecoverable - return immediately (per FR-003)
            logger.error("Claude API error", extra={"error": str(e)})
            record_attempt(retry_reason=str(e))
            return done(create_llm_api_error(str(e)))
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
            record_attempt(retry_reason=str(e))
            if attempt == MAX_CONVERSION_ATTEMPTS:
                return done(
                    create_max_retries_exceeded_error(
                        MAX_CONVERSION_ATTEMPTS, last_validation_errors
                    )
                )
            continue
        except Exception as e:
            logger.error(
                "Unexpected error during conversion: %s: %s",
                type(e).__name__,
                e,
                exc_info=True,
            )
            return done(create_llm_api_error(f"{type(e).__name__}: {e}"))

    # Should never reach here, but just in case
    return done(create_max_retries_exceeded_error(MAX_CONVERSION_ATTEMPTS, last_validation_errors))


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


# Internal error types keep spec names; the LLM sees cooking-tree wording.
_LLM_ERROR_TYPE_LABELS = {
    "MULTIPLE_ROOTS": "MULTIPLE_FINAL_STEPS",
    "NO_ROOT": "NO_FINAL_STEP",
}


def _llm_error_type(error_type: str) -> str:
    return _LLM_ERROR_TYPE_LABELS.get(error_type, error_type)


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
        # Messages already use step ids. Do not dump details: they include
        # internal array indexes (root_indices, step_index, cycle_path, …).
        error_messages.append(f"{i}. {_llm_error_type(error.type)}: {error.message}")

    error_messages.append(
        "\nPlease correct these errors and return a valid recipe JSON that passes all validation checks."
    )

    return "\n".join(error_messages)
