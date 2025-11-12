"""Security utilities for input validation and sanitization."""

import re
from urllib.parse import urlparse

from src.utils.logging import get_logger

logger = get_logger(__name__)

# Security constants
MAX_URL_LENGTH = 2048  # RFC 7230 recommendation
MAX_REQUEST_ID_LENGTH = 100
MAX_RECIPE_ID_LENGTH = 200
ALLOWED_URL_SCHEMES = {"http", "https"}
BLOCKED_URL_PATTERNS = [
    r"^127\.0\.0\.1",
    r"^localhost",
    r"^0\.0\.0\.0",
    r"^192\.168\.\d+\.\d+",  # Private IP ranges
    r"^10\.\d+\.\d+\.\d+",
    r"^172\.(1[6-9]|2[0-9]|3[0-1])\.\d+\.\d+",
]


def validate_url_security(url: str) -> tuple[bool, str | None]:
    """
    Validate URL for security concerns.

    Args:
        url: URL string to validate

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not url:
        return False, "URL cannot be empty"

    # Check URL length
    if len(url) > MAX_URL_LENGTH:
        return False, f"URL exceeds maximum length of {MAX_URL_LENGTH} characters"

    try:
        parsed = urlparse(url)

        # Check scheme
        if parsed.scheme not in ALLOWED_URL_SCHEMES:
            return False, f"URL scheme must be http or https, got: {parsed.scheme}"

        # Check for blocked patterns (private IPs, localhost, etc.)
        host = parsed.hostname or ""
        for pattern in BLOCKED_URL_PATTERNS:
            if re.match(pattern, host):
                return False, f"URL hostname is blocked for security reasons: {host}"

        # Additional validation: ensure hostname is present
        if not host:
            return False, "URL must have a valid hostname"

    except Exception as e:
        logger.warning(
            "URL parsing error during security validation", extra={"url": url, "error": str(e)}
        )
        return False, f"Invalid URL format: {str(e)}"

    return True, None


def sanitize_string(value: str, max_length: int = 1000) -> str:
    """
    Sanitize string input by trimming and limiting length.

    Args:
        value: String to sanitize
        max_length: Maximum allowed length

    Returns:
        Sanitized string
    """
    if not isinstance(value, str):
        return ""

    # Remove leading/trailing whitespace
    sanitized = value.strip()

    # Limit length
    if len(sanitized) > max_length:
        sanitized = sanitized[:max_length]
        logger.warning(
            "String input truncated",
            extra={"original_length": len(value), "max_length": max_length},
        )

    return sanitized


def validate_request_id(request_id: str) -> bool:
    """
    Validate request ID format and length.

    Args:
        request_id: Request ID to validate

    Returns:
        True if valid, False otherwise
    """
    if not isinstance(request_id, str):
        return False

    if len(request_id) > MAX_REQUEST_ID_LENGTH:
        return False

    # Allow alphanumeric, hyphens, and underscores
    if not re.match(r"^[a-zA-Z0-9_-]+$", request_id):
        return False

    return True


def validate_recipe_id(recipe_id: str) -> bool:
    """
    Validate recipe ID format and length.

    Args:
        recipe_id: Recipe ID to validate

    Returns:
        True if valid, False otherwise
    """
    if not isinstance(recipe_id, str):
        return False

    if len(recipe_id) > MAX_RECIPE_ID_LENGTH:
        return False

    # Allow alphanumeric, hyphens, underscores, and dots
    if not re.match(r"^[a-zA-Z0-9_.-]+$", recipe_id):
        return False

    return True
