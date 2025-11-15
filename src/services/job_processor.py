"""Job processor service for background conversion execution."""

from datetime import datetime, timezone

from src.models.job import JobError, JobResult, JobStatus
from src.models.response import ConversionResponse, ErrorResponse
from src.services.converter import convert_recipe
from src.services.job_service import get_job, update_job_status
from src.utils.logging import get_logger

logger = get_logger(__name__)

# Job timeout: 5 minutes (per FR-016)
JOB_TIMEOUT_SECONDS = 5 * 60


def process_job(job_id: str) -> None:
    """
    Process a conversion job asynchronously.

    Loads job, updates status to processing, executes conversion, and updates job with result or error.

    Args:
        job_id: Job identifier to process
    """
    logger.info("Starting job processing", extra={"job_id": job_id})

    try:
        # Load job from DynamoDB
        job = get_job(job_id)
        if not job:
            logger.error("Job not found for processing", extra={"job_id": job_id})
            return

        # Check for timeout (job created >5 minutes ago)
        now = datetime.now(timezone.utc)
        age_seconds = (now - job.createdAt).total_seconds()
        if age_seconds > JOB_TIMEOUT_SECONDS:
            logger.warning(
                "Job timeout detected",
                extra={"job_id": job_id, "age_seconds": age_seconds},
            )
            error = JobError(
                code="TIMEOUT",
                message=f"Job exceeded {JOB_TIMEOUT_SECONDS // 60} minute processing timeout",
                details={"age_seconds": age_seconds},
            )
            update_job_status(
                job_id=job_id,
                status=JobStatus.FAILED,
                error=error,
            )
            logger.info("Job marked as failed due to timeout", extra={"job_id": job_id})
            return

        # Update status to processing
        logger.info(
            "Updating job status to processing",
            extra={"job_id": job_id, "previous_status": job.status.value},
        )
        job = update_job_status(job_id=job_id, status=JobStatus.PROCESSING)

        # Execute conversion
        logger.info(
            "Executing conversion",
            extra={
                "job_id": job_id,
                "recipe_id": job.request.id,
                "url": str(job.request.url),
                "language": job.request.language,
            },
        )
        result = convert_recipe(job.request)

        # Handle conversion result
        if isinstance(result, ConversionResponse):
            # Conversion successful
            logger.info(
                "Conversion completed successfully",
                extra={"job_id": job_id, "recipe_id": job.request.id},
            )
            job_result = JobResult(recipe=result.recipe)
            update_job_status(
                job_id=job_id,
                status=JobStatus.COMPLETED,
                result=job_result,
            )
            logger.info("Job marked as completed", extra={"job_id": job_id})
        elif isinstance(result, ErrorResponse):
            # Conversion failed
            error_code = result.error.code
            logger.warning(
                "Conversion failed",
                extra={
                    "job_id": job_id,
                    "recipe_id": job.request.id,
                    "error_code": error_code,
                },
            )

            # Map error codes to job error codes
            job_error_code = error_code
            if error_code == "MAX_RETRIES_EXCEEDED":
                job_error_code = "VALIDATION_FAILED"
            elif error_code == "INVALID_LANGUAGE":
                job_error_code = "INVALID_REQUEST"

            error = JobError(
                code=job_error_code,
                message=result.error.message,
                details=result.error.details.model_dump() if result.error.details else None,
            )
            update_job_status(
                job_id=job_id,
                status=JobStatus.FAILED,
                error=error,
            )
            logger.info(
                "Job marked as failed", extra={"job_id": job_id, "error_code": job_error_code}
            )
        else:
            # Unexpected result type
            logger.error(
                "Unexpected result type from converter",
                extra={"job_id": job_id, "type": type(result)},
            )
            error = JobError(
                code="INTERNAL_ERROR",
                message="Unexpected error during conversion",
                details={"result_type": str(type(result))},
            )
            update_job_status(
                job_id=job_id,
                status=JobStatus.FAILED,
                error=error,
            )
            logger.info(
                "Job marked as failed due to unexpected result type", extra={"job_id": job_id}
            )

    except ValueError as e:
        # Validation errors from update_job_status
        logger.error(
            "Validation error during job processing",
            extra={"job_id": job_id, "error": str(e)},
            exc_info=True,
        )
        error = JobError(
            code="VALIDATION_FAILED",
            message=f"Recipe validation failed: {str(e)}",
            details={"validation_error": str(e)},
        )
        try:
            update_job_status(
                job_id=job_id,
                status=JobStatus.FAILED,
                error=error,
            )
        except Exception:
            logger.error(
                "Failed to update job status after validation error",
                extra={"job_id": job_id},
                exc_info=True,
            )
    except Exception as e:
        # Unexpected error
        logger.error(
            "Unexpected error during job processing",
            extra={"job_id": job_id, "error": str(e)},
            exc_info=True,
        )
        error = JobError(
            code="INTERNAL_ERROR",
            message=f"An unexpected error occurred: {str(e)}",
            details={"error_type": type(e).__name__, "error_message": str(e)},
        )
        try:
            update_job_status(
                job_id=job_id,
                status=JobStatus.FAILED,
                error=error,
            )
        except Exception:
            logger.error(
                "Failed to update job status after unexpected error",
                extra={"job_id": job_id},
                exc_info=True,
            )
