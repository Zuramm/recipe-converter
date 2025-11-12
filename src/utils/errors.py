"""Error response utilities for structured error formatting (per FR-010)."""

from typing import Optional, Dict, Any, List

from src.models.response import ErrorResponse, ErrorInfo, ErrorDetails
from src.models.validation import ValidationError


def create_error_response(
    code: str, message: str, details: Optional[Dict[str, Any]] = None
) -> ErrorResponse:
    """
    Create a structured error response (per FR-010).

    Args:
        code: Error code (e.g., 'INVALID_LANGUAGE', 'URL_EXTRACTION_FAILED')
        message: Human-readable error message
        details: Optional additional error context

    Returns:
        ErrorResponse object
    """
    error_info = ErrorInfo(code=code, message=message)
    if details:
        error_info.details = ErrorDetails(**details)

    return ErrorResponse(error=error_info)


def create_invalid_language_error(language: str, supported: List[str]) -> ErrorResponse:
    """Create error response for invalid language."""
    return create_error_response(
        code="INVALID_LANGUAGE",
        message=f"Language '{language}' is not supported. Supported languages: {', '.join(supported)}",
        details={"provided": language, "supported": supported},
    )


def create_url_extraction_error(url: str, reason: str) -> ErrorResponse:
    """Create error response for URL extraction failure (per FR-002)."""
    return create_error_response(
        code="URL_EXTRACTION_FAILED",
        message="Failed to extract recipe content from URL",
        details={"url": url, "reason": reason},
    )


def create_llm_api_error(api_error: str) -> ErrorResponse:
    """Create error response for LLM API failure (per FR-003)."""
    return create_error_response(
        code="LLM_API_ERROR",
        message="Claude API is unavailable or returned an error",
        details={"apiError": api_error},
    )


def create_validation_failed_error(validation_errors: List[ValidationError]) -> ErrorResponse:
    """Create error response for validation failure."""
    errors_data = [
        {"type": e.type, "message": e.message, "details": e.details} for e in validation_errors
    ]
    return create_error_response(
        code="VALIDATION_FAILED",
        message="Recipe validation failed",
        details={"errors": errors_data},
    )


def create_max_retries_exceeded_error(
    attempts: int, validation_errors: List[ValidationError]
) -> ErrorResponse:
    """Create error response for max retries exceeded (per FR-010)."""
    errors_data = [
        {"type": e.type, "message": e.message, "details": e.details} for e in validation_errors
    ]
    return create_error_response(
        code="MAX_RETRIES_EXCEEDED",
        message=f"Recipe validation failed after {attempts - 1} retry attempts",
        details={"attempts": attempts, "lastErrors": errors_data},
    )
