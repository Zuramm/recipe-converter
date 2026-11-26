"""Lambda handler for Recipe Converter API."""

import json
import os
import re
import uuid
from typing import Any, Dict, Optional

import boto3

from src.models.request import ConversionRequest
from src.models.response import (
    ErrorResponse,
    JobStatusResponse,
    JobSubmissionResponse,
    ModelsResponse,
)
from src.services.job_service import create_job_or_return_existing, get_job
from src.utils.config import get_state_machine_arn, get_websocket_url
from src.utils.logging import setup_logging, get_logger
from src.utils.model_selection import ModelSelection
from src.utils.rate_limiter import get_rate_limiter

# Setup logging on module import
setup_logging()
logger = get_logger(__name__)


def _extract_user_id(event: Dict[str, Any]) -> Optional[str]:
    """Extract Cognito sub from HTTP JWT or WebSocket authorizer context."""
    authorizer = (event.get("requestContext") or {}).get("authorizer") or {}
    claims = (authorizer.get("jwt") or {}).get("claims") or {}
    sub = claims.get("sub") or authorizer.get("sub")
    if sub:
        return str(sub)
    return None


def _unauthorized_response(headers: Dict[str, str]) -> Dict[str, Any]:
    error_response = ErrorResponse(
        error={
            "code": "UNAUTHORIZED",
            "message": "Authentication required",
            "details": None,
        }
    )
    return {
        "statusCode": 401,
        "headers": headers,
        "body": error_response.model_dump_json(),
    }


def _job_not_found_response(headers: Dict[str, str]) -> Dict[str, Any]:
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


def _start_conversion_execution(job_id: str) -> None:
    """Start Step Functions execution for a new conversion job."""
    try:
        client = boto3.client("stepfunctions", region_name=os.getenv("AWS_REGION", "eu-central-1"))
        client.start_execution(
            stateMachineArn=get_state_machine_arn(),
            name=f"job-{job_id}",
            input=json.dumps({"jobId": job_id}),
        )
        logger.info("Step Functions execution started", extra={"job_id": job_id})
    except Exception as e:
        logger.error(
            "Failed to start Step Functions execution",
            extra={"job_id": job_id, "error": str(e)},
            exc_info=True,
        )


def convert(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Lambda handler for POST /convert endpoint (async job submission)."""
    request_id = str(uuid.uuid4())
    headers = {
        "Content-Type": "application/json",
        "X-Request-ID": request_id,
        "X-Poll-Interval": "3",
    }

    try:
        user_id = _extract_user_id(event)
        if not user_id:
            logger.warning("Missing user identity", extra={"request_id": request_id})
            return _unauthorized_response(headers)

        model = ModelSelection.get_default_model()
        if event.get("body") is not None:
            try:
                if isinstance(event.get("body"), str):
                    body = json.loads(event["body"])
                else:
                    body = event.get("body", {})
                model = ModelSelection.normalize_model(body.get("model"))
                if not ModelSelection.is_valid_model(model):
                    model = ModelSelection.get_default_model()
            except json.JSONDecodeError, AttributeError:
                pass

        rate_limiter = get_rate_limiter()
        if not rate_limiter.is_allowed(user_id, model=model):
            remaining_budget = rate_limiter.get_remaining_budget(user_id)
            logger.warning(
                "Rate limit exceeded",
                extra={
                    "request_id": request_id,
                    "user_id": user_id,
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
            headers["X-RateLimit-Limit"] = "10.0"
            headers["X-RateLimit-Remaining"] = str(max(0.0, remaining_budget))
            return {
                "statusCode": 429,
                "headers": headers,
                "body": error_response.model_dump_json(),
            }

        if event.get("body") is None:
            logger.error("Missing request body", extra={"request_id": request_id})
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
                "has_text": bool(body.get("text")),
                "text_length": len(body.get("text") or ""),
                "language": body.get("language"),
                "model": body.get("model", ModelSelection.get_default_model()),
            },
        )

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

        logger.info(
            "Creating or retrieving job",
            extra={"request_id": request_id, "user_id": user_id},
        )
        job = create_job_or_return_existing(request, user_id)

        logger.info(
            "Job created/retrieved",
            extra={
                "request_id": request_id,
                "job_id": job.jobId,
                "status": job.status.value,
            },
        )

        if job.status.value == "pending":
            _start_conversion_execution(job.jobId)

        remaining_budget = rate_limiter.get_remaining_budget(user_id)
        headers["X-RateLimit-Limit"] = "10.0"
        headers["X-RateLimit-Remaining"] = str(max(0.0, remaining_budget))

        ws_url = get_websocket_url() or None
        response = JobSubmissionResponse(
            jobId=job.jobId,
            status=job.status.value,
            message=(
                "Job submitted successfully. Connect to websocketUrl with ?token=<idToken>, "
                'subscribe with {"action":"subscribe","jobId":"..."}, '
                "then GET /status/{jobId} with Authorization: Bearer <idToken> for the result."
            ),
            websocketUrl=ws_url,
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
    uuid_pattern = re.compile(
        r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
        re.IGNORECASE,
    )
    return bool(uuid_pattern.match(job_id))


def get_job_status(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Lambda handler for GET /status/{jobId} endpoint."""
    request_id = str(uuid.uuid4())
    headers = {
        "Content-Type": "application/json",
        "X-Request-ID": request_id,
    }

    try:
        user_id = _extract_user_id(event)
        if not user_id:
            logger.warning("Missing user identity", extra={"request_id": request_id})
            return _unauthorized_response(headers)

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

        logger.info(
            "Retrieving job status",
            extra={"request_id": request_id, "job_id": job_id},
        )
        job = get_job(job_id)

        if not job or job.userId != user_id:
            logger.warning(
                "Job not found",
                extra={"request_id": request_id, "job_id": job_id, "user_id": user_id},
            )
            return _job_not_found_response(headers)

        response_data = {
            "jobId": job.jobId,
            "status": job.status.value,
            "createdAt": job.createdAt,
            "updatedAt": job.updatedAt,
            "completedAt": job.completedAt,
            "model": job.request.model,
        }

        if job.status.value == "completed" and job.result:
            response_data["result"] = job.result

        if job.status.value == "failed" and job.error:
            response_data["error"] = job.error

        if job.status.value in ("pending", "processing"):
            headers["X-Poll-Interval"] = "3"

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


def list_models(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Lambda handler for GET /models (public catalog of conversion models)."""
    request_id = str(uuid.uuid4())
    headers = {
        "Content-Type": "application/json",
        "X-Request-ID": request_id,
    }
    response = ModelsResponse(**ModelSelection.list_models_payload())
    return {
        "statusCode": 200,
        "headers": headers,
        "body": response.model_dump_json(),
    }
