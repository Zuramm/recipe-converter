"""Main conversion orchestration service."""

from src.models.response import ErrorResponse
from src.utils.config import is_language_supported, get_supported_languages
from src.utils.errors import create_invalid_language_error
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
            "Invalid language requested", extra={"language": language, "supported": supported}
        )
        return create_invalid_language_error(language, supported)
    return None
