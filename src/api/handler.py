"""Lambda handler for Recipe Converter API."""

import json
from typing import Any, Dict

from src.models.request import ConversionRequest
from src.models.response import ConversionResponse, ErrorResponse
from src.services.converter import convert_recipe
from src.utils.logging import setup_logging, get_logger

# Setup logging on module import
setup_logging()
logger = get_logger(__name__)


def convert(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for POST /convert endpoint.

    Args:
        event: API Gateway event
        context: Lambda context

    Returns:
        API Gateway response with status code and body
    """
    try:
        # Parse request body
        if isinstance(event.get("body"), str):
            body = json.loads(event["body"])
        else:
            body = event.get("body", {})

        # Create conversion request
        try:
            request = ConversionRequest(**body)
        except Exception as e:
            logger.error("Invalid request format", extra={"error": str(e), "body": body})
            error_response = ErrorResponse(
                error={
                    "code": "INVALID_REQUEST",
                    "message": f"Invalid request format: {str(e)}",
                    "details": None,
                }
            )
            return {
                "statusCode": 400,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(error_response.model_dump()),
            }

        # Call converter
        result = convert_recipe(request)

        # Handle response
        if isinstance(result, ConversionResponse):
            return {
                "statusCode": 200,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(result.model_dump()),
            }
        elif isinstance(result, ErrorResponse):
            # Determine status code based on error type
            error_code = result.error.code
            if error_code == "INVALID_LANGUAGE" or error_code == "INVALID_REQUEST":
                status_code = 400
            elif error_code == "URL_EXTRACTION_FAILED":
                status_code = 422
            elif error_code == "VALIDATION_FAILED":
                status_code = 422
            elif error_code == "MAX_RETRIES_EXCEEDED":
                status_code = 422
            elif error_code == "LLM_API_ERROR":
                status_code = 500
            else:
                status_code = 422

            return {
                "statusCode": status_code,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(result.model_dump()),
            }
        else:
            # Unexpected response type
            logger.error("Unexpected response type from converter", extra={"type": type(result)})
            error_response = ErrorResponse(
                error={
                    "code": "INTERNAL_ERROR",
                    "message": "Unexpected error occurred",
                    "details": None,
                }
            )
            return {
                "statusCode": 500,
                "headers": {"Content-Type": "application/json"},
                "body": json.dumps(error_response.model_dump()),
            }

    except Exception as e:
        logger.error("Unexpected error in Lambda handler", extra={"error": str(e)}, exc_info=True)
        error_response = ErrorResponse(
            error={
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred",
                "details": None,
            }
        )
        return {
            "statusCode": 500,
            "headers": {"Content-Type": "application/json"},
            "body": json.dumps(error_response.model_dump()),
        }
