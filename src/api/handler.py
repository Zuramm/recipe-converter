"""Lambda handler for Recipe Converter API."""

import json
import uuid
from typing import Any, Dict

from src.models.request import ConversionRequest
from src.models.response import ConversionResponse, ErrorResponse
from src.services.converter import convert_recipe
from src.utils.logging import setup_logging, get_logger
from src.utils.security import sanitize_string, validate_recipe_id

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
    # Generate request ID for observability
    request_id = str(uuid.uuid4())
    headers = {"Content-Type": "application/json", "X-Request-ID": request_id}

    try:
        # Parse request body
        if event.get("body") is None:
            logger.error(
                "Missing request body",
                extra={"request_id": request_id},
            )
            error_response = ErrorResponse(
                error={
                    "code": "INVALID_REQUEST",
                    "message": "Request body is required",
                    "details": None,
                }
            )
            return {
                "statusCode": 400,
                "headers": headers,
                "body": error_response.model_dump_json(),
            }

        if isinstance(event.get("body"), str):
            body = json.loads(event["body"])
        else:
            body = event.get("body", {})

        logger.info(
            "Received conversion request",
            extra={
                "request_id": request_id,
                "url": body.get("url"),
                "language": body.get("language"),
            },
        )

        # Sanitize and validate inputs
        if "id" in body:
            body["id"] = sanitize_string(body["id"], max_length=200)
            if not validate_recipe_id(body["id"]):
                logger.error(
                    "Invalid recipe ID format",
                    extra={"request_id": request_id, "recipe_id": body.get("id")},
                )
                error_response = ErrorResponse(
                    error={
                        "code": "INVALID_REQUEST",
                        "message": "Invalid recipe ID format",
                        "details": None,
                    }
                )
                return {
                    "statusCode": 400,
                    "headers": headers,
                    "body": error_response.model_dump_json(),
                }

        # Create conversion request
        try:
            request = ConversionRequest(**body)
        except Exception as e:
            logger.error(
                "Invalid request format",
                extra={"request_id": request_id, "error": str(e), "body": body},
            )
            error_response = ErrorResponse(
                error={
                    "code": "INVALID_REQUEST",
                    "message": f"Invalid request format: {str(e)}",
                    "details": None,
                }
            )
            return {
                "statusCode": 400,
                "headers": headers,
                "body": error_response.model_dump_json(),
            }

        # Call converter
        logger.info(
            "Processing conversion request",
            extra={"request_id": request_id, "recipe_id": request.id},
        )
        result = convert_recipe(request)

        # Handle response
        if isinstance(result, ConversionResponse):
            logger.info(
                "Conversion request completed successfully",
                extra={"request_id": request_id, "recipe_id": request.id},
            )
            return {
                "statusCode": 200,
                "headers": headers,
                "body": result.model_dump_json(),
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

            logger.warning(
                "Conversion request failed",
                extra={
                    "request_id": request_id,
                    "error_code": error_code,
                    "recipe_id": request.id,
                },
            )
            return {
                "statusCode": status_code,
                "headers": headers,
                "body": result.model_dump_json(),
            }
        else:
            # Unexpected response type
            logger.error(
                "Unexpected response type from converter",
                extra={"request_id": request_id, "type": type(result)},
            )
            error_response = ErrorResponse(
                error={
                    "code": "INTERNAL_ERROR",
                    "message": "Unexpected error occurred",
                    "details": None,
                }
            )
            return {
                "statusCode": 500,
                "headers": headers,
                "body": error_response.model_dump_json(),
            }

    except Exception as e:
        logger.error(
            "Unexpected error in Lambda handler",
            extra={"request_id": request_id, "error": str(e)},
            exc_info=True,
        )
        error_response = ErrorResponse(
            error={
                "code": "INTERNAL_ERROR",
                "message": "An unexpected error occurred",
                "details": None,
            }
        )
        return {
            "statusCode": 500,
            "headers": headers,
            "body": error_response.model_dump_json(),
        }
