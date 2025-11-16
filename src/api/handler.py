"""Lambda handler for Recipe Converter API."""

import json
import os
import re
import uuid
from typing import Any, Dict

import boto3

from src.models.request import ConversionRequest
from src.models.response import ErrorResponse, JobStatusResponse, JobSubmissionResponse
from src.services.job_processor import process_job
from src.services.job_service import create_job_or_return_existing, get_job
from src.utils.logging import setup_logging, get_logger
from src.utils.rate_limiter import get_rate_limiter

# Setup logging on module import
setup_logging()
logger = get_logger(__name__)


def _extract_ip_address(event: Dict[str, Any]) -> str:
    """
    Extract client IP address from API Gateway event.

    Args:
        event: API Gateway event

    Returns:
        IP address string, defaults to "unknown" if not found
    """
    # Try HTTP API v2 format first
    request_context = event.get("requestContext", {})
    if "http" in request_context:
        return request_context["http"].get("sourceIp", "unknown")
    # Fallback to v1 format
    if "identity" in request_context:
        return request_context["identity"].get("sourceIp", "unknown")
    return "unknown"


def _invoke_processor_lambda(job_id: str) -> None:
    """
    Asynchronously invoke processor Lambda function.

    Args:
        job_id: Job identifier to process
    """
    try:
        lambda_client = boto3.client("lambda", region_name=os.getenv("AWS_REGION", "eu-central-1"))
        function_name = os.getenv("PROCESSOR_FUNCTION_NAME", "recipe-converter-api-dev-processJob")

        lambda_client.invoke(
            FunctionName=function_name,
            InvocationType="Event",  # Async invocation
            Payload=json.dumps({"jobId": job_id}),
        )
        logger.info("Processor Lambda invoked asynchronously", extra={"job_id": job_id})
    except Exception as e:
        logger.error(
            "Failed to invoke processor Lambda",
            extra={"job_id": job_id, "error": str(e)},
            exc_info=True,
        )
        # Don't fail the request if invocation fails - job is already created


def convert(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for POST /convert endpoint (async job submission).

    Args:
        event: API Gateway event
        context: Lambda context

    Returns:
        API Gateway response with status code and body
    """
    # Generate request ID for observability
    request_id = str(uuid.uuid4())
    headers = {
        "Content-Type": "application/json",
        "X-Request-ID": request_id,
        "X-Poll-Interval": "3",
    }

    try:
        # Extract IP address for rate limiting
        ip_address = _extract_ip_address(event)

        # Parse request body to get model for rate limiting
        # We need the model before rate limiting, but handle errors gracefully
        model = "sonet"  # Default for backward compatibility
        if event.get("body") is not None:
            try:
                if isinstance(event.get("body"), str):
                    body = json.loads(event["body"])
                else:
                    body = event.get("body", {})
                # Extract model if provided, default to sonet
                model = body.get("model", "sonet")
                # Normalize model (lowercase)
                if model:
                    model = model.lower()
                    if model not in ["haiku", "sonet"]:
                        model = "sonet"  # Fallback to default if invalid
            except (json.JSONDecodeError, AttributeError):
                # If body parsing fails, use default model
                pass

        # Check rate limit with model
        rate_limiter = get_rate_limiter()
        if not rate_limiter.is_allowed(ip_address, model=model):
            remaining_budget = rate_limiter.get_remaining_budget(ip_address)
            logger.warning(
                "Rate limit exceeded",
                extra={
                    "request_id": request_id,
                    "ip_address": ip_address,
                    "model": model,
                    "remaining_budget": remaining_budget,
                },
            )
            error_response = ErrorResponse(
                error={
                    "code": "RATE_LIMIT_EXCEEDED",
                    "message": "Too many requests. Please try again later.",
                    "details": {
                        "model": model,
                        "remaining_budget": remaining_budget,
                        "budget": 10.0,
                    },
                }
            )
            # Add rate limit headers
            headers["X-RateLimit-Limit"] = "10.0"
            headers["X-RateLimit-Remaining"] = str(max(0.0, remaining_budget))
            return {
                "statusCode": 429,
                "headers": headers,
                "body": error_response.model_dump_json(),
            }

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
                "model": body.get("model", "sonet"),  # Log model selection
            },
        )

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

        # Create job or return existing
        logger.info(
            "Creating or retrieving job",
            extra={"request_id": request_id},
        )
        job = create_job_or_return_existing(request)

        # Log job creation
        logger.info(
            "Job created/retrieved",
            extra={
                "request_id": request_id,
                "job_id": job.jobId,
                "status": job.status.value,
            },
        )

        # Invoke processor Lambda asynchronously (only for new jobs)
        if job.status.value == "pending":
            _invoke_processor_lambda(job.jobId)

        # Add rate limit headers to successful response
        remaining_budget = rate_limiter.get_remaining_budget(ip_address)
        headers["X-RateLimit-Limit"] = "10.0"
        headers["X-RateLimit-Remaining"] = str(max(0.0, remaining_budget))

        # Return job submission response
        response = JobSubmissionResponse(
            jobId=job.jobId,
            status=job.status.value,
            message="Job submitted successfully. Poll /status/{jobId} to check progress.",
        )

        return {
            "statusCode": 200,
            "headers": headers,
            "body": response.model_dump_json(),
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


def _is_valid_uuid(job_id: str) -> bool:
    """
    Validate that job ID is a valid UUID format.

    Args:
        job_id: Job identifier string

    Returns:
        True if valid UUID format, False otherwise
    """
    uuid_pattern = re.compile(
        r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
        re.IGNORECASE,
    )
    return bool(uuid_pattern.match(job_id))


def get_job_status(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Lambda handler for GET /status/{jobId} endpoint.

    Args:
        event: API Gateway event
        context: Lambda context

    Returns:
        API Gateway response with status code and body
    """
    # Generate request ID for observability
    request_id = str(uuid.uuid4())
    headers = {
        "Content-Type": "application/json",
        "X-Request-ID": request_id,
    }

    try:
        # Extract job ID from path parameters
        path_parameters = event.get("pathParameters") or {}
        job_id = path_parameters.get("jobId")

        if not job_id:
            logger.error(
                "Missing job ID in path parameters",
                extra={"request_id": request_id},
            )
            error_response = ErrorResponse(
                error={
                    "code": "INVALID_REQUEST",
                    "message": "Job ID is required in path",
                    "details": None,
                }
            )
            return {
                "statusCode": 400,
                "headers": headers,
                "body": error_response.model_dump_json(),
            }

        # Validate job ID format (UUID)
        if not _is_valid_uuid(job_id):
            logger.error(
                "Invalid job ID format",
                extra={"request_id": request_id, "job_id": job_id},
            )
            error_response = ErrorResponse(
                error={
                    "code": "INVALID_REQUEST",
                    "message": "Invalid job ID format. Must be a valid UUID.",
                    "details": None,
                }
            )
            return {
                "statusCode": 400,
                "headers": headers,
                "body": error_response.model_dump_json(),
            }

        # Retrieve job from DynamoDB
        logger.info(
            "Retrieving job status",
            extra={"request_id": request_id, "job_id": job_id},
        )
        job = get_job(job_id)

        if not job:
            logger.warning(
                "Job not found",
                extra={"request_id": request_id, "job_id": job_id},
            )
            error_response = ErrorResponse(
                error={
                    "code": "JOB_NOT_FOUND",
                    "message": "Job not found or expired",
                    "details": None,
                }
            )
            return {
                "statusCode": 404,
                "headers": headers,
                "body": error_response.model_dump_json(),
            }

        # Build response based on job status
        response_data = {
            "jobId": job.jobId,
            "status": job.status.value,
            "createdAt": job.createdAt,
            "updatedAt": job.updatedAt,
            "completedAt": job.completedAt,
            "model": job.request.model,  # Include model used for conversion
        }

        # Add result if completed
        if job.status.value == "completed" and job.result:
            response_data["result"] = job.result

        # Add error if failed
        if job.status.value == "failed" and job.error:
            response_data["error"] = job.error

        # Add poll interval header for pending/processing status
        if job.status.value in ("pending", "processing"):
            headers["X-Poll-Interval"] = "3"

        # Log status query
        logger.info(
            "Job status retrieved",
            extra={
                "request_id": request_id,
                "job_id": job_id,
                "status": job.status.value,
            },
        )

        response = JobStatusResponse(**response_data)
        return {
            "statusCode": 200,
            "headers": headers,
            "body": response.model_dump_json(),
        }

    except Exception as e:
        logger.error(
            "Unexpected error in get_job_status handler",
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


def process_job_handler(event: Dict[str, Any], context: Any) -> None:
    """
    Lambda handler for processor Lambda function.

    Processes a job asynchronously by calling process_job service.

    Args:
        event: Lambda event containing jobId
        context: Lambda context
    """
    try:
        # Extract job ID from event
        if isinstance(event.get("jobId"), str):
            job_id = event["jobId"]
        elif isinstance(event.get("body"), str):
            body = json.loads(event["body"])
            job_id = body.get("jobId")
        else:
            body = event.get("body", {})
            job_id = body.get("jobId")

        if not job_id:
            logger.error("Missing jobId in processor Lambda event", extra={"event": event})
            return

        logger.info("Processor Lambda invoked", extra={"job_id": job_id})
        process_job(job_id)
        logger.info("Processor Lambda completed", extra={"job_id": job_id})

    except Exception as e:
        logger.error(
            "Unexpected error in processor Lambda handler",
            extra={"event": event, "error": str(e)},
            exc_info=True,
        )
        # Don't raise - let Lambda handle retries
