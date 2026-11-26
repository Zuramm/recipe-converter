"""Job service for DynamoDB operations."""

import json
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from botocore.exceptions import ClientError

from src.models.job import ConversionJob, JobStatus, JobError, JobResult
from src.models.request import ConversionRequest
from src.services.validator import (
    validate_json_schema,
    validate_indices,
    validate_tree_structure,
)
from src.utils.dynamodb import get_dynamodb_client, get_jobs_table_name
from src.utils.logging import get_logger

logger = get_logger(__name__)


def _request_to_dynamodb_map(request: ConversionRequest) -> dict:
    """Serialize ConversionRequest fields present on the job."""
    request_map = {
        "language": {"S": request.language},
        "model": {"S": request.model},
    }
    if request.url is not None:
        request_map["url"] = {"S": str(request.url)}
    if request.text is not None:
        request_map["text"] = {"S": request.text}
    return request_map


def _job_to_dynamodb_item(job: ConversionJob) -> dict:
    """
    Convert ConversionJob Pydantic model to DynamoDB item format.

    Args:
        job: ConversionJob model instance

    Returns:
        Dictionary in DynamoDB item format
    """
    item = {
        "jobId": {"S": job.jobId},
        "status": {"S": job.status.value},
        "createdAt": {"S": job.createdAt.isoformat()},
        "updatedAt": {"S": job.updatedAt.isoformat()},
        "request": {"M": _request_to_dynamodb_map(job.request)},
        "ttl": {"N": str(job.ttl)},
    }

    if job.completedAt:
        item["completedAt"] = {"S": job.completedAt.isoformat()}

    if job.result:
        # Serialize recipe to JSON string for DynamoDB
        recipe_json = job.result.recipe.model_dump_json()
        item["result"] = {"M": {"recipe": {"S": recipe_json}}}
        # Also parse it back to M format for better querying (optional, but cleaner)
        # For now, storing as JSON string is simpler

    if job.error:
        error_dict = {
            "code": {"S": job.error.code},
            "message": {"S": job.error.message},
        }
        if job.error.details:
            error_dict["details"] = {"S": json.dumps(job.error.details)}
        item["error"] = {"M": error_dict}

    if job.userId:
        item["userId"] = {"S": job.userId}

    # Add GSI attributes for duplicate detection (URL, or text:{sha256} for posted text)
    item["url"] = {"S": job.request.identity_value()}
    item["id-language"] = {"S": f"{job.request.identity_value()}#{job.request.language}"}

    return item


def _dynamodb_item_to_job(item: dict) -> ConversionJob:
    """
    Convert DynamoDB item to ConversionJob Pydantic model.

    Args:
        item: DynamoDB item dictionary

    Returns:
        ConversionJob model instance
    """

    # Helper to extract string values
    def get_str(key: str) -> str:
        return item[key]["S"]

    def get_optional_str(key: str) -> Optional[str]:
        return item.get(key, {}).get("S")

    def get_map(key: str) -> dict:
        return item[key]["M"]

    # Parse timestamps
    created_at = datetime.fromisoformat(get_str("createdAt"))
    updated_at = datetime.fromisoformat(get_str("updatedAt"))
    completed_at = None
    if "completedAt" in item:
        completed_at = datetime.fromisoformat(get_str("completedAt"))

    # Parse request
    request_map = get_map("request")
    # Model field may not exist in old records (backward compatibility)
    model = request_map.get("model", {}).get("S", "sonet")
    request = ConversionRequest(
        url=request_map.get("url", {}).get("S"),
        text=request_map.get("text", {}).get("S"),
        language=request_map["language"]["S"],
        model=model,
    )

    # Parse result
    result = None
    if "result" in item:
        result_map = get_map("result")
        recipe_json = result_map["recipe"]["S"]
        from src.models.recipe import Recipe

        recipe = Recipe.model_validate_json(recipe_json)
        result = JobResult(recipe=recipe)

    # Parse error
    error = None
    if "error" in item:
        error_map = get_map("error")
        error_details = None
        if "details" in error_map:
            details_str = error_map["details"]["S"]
            error_details = json.loads(details_str) if details_str else None
        error = JobError(
            code=error_map["code"]["S"],
            message=error_map["message"]["S"],
            details=error_details,
        )

    return ConversionJob(
        jobId=get_str("jobId"),
        status=JobStatus(get_str("status")),
        createdAt=created_at,
        updatedAt=updated_at,
        completedAt=completed_at,
        request=request,
        result=result,
        error=error,
        userId=get_optional_str("userId"),
        ttl=int(item["ttl"]["N"]),
    )


def create_job(request: ConversionRequest, user_id: str) -> ConversionJob:
    """
    Create a new conversion job in DynamoDB.

    Args:
        request: Conversion request
        user_id: Cognito user sub that owns the job

    Returns:
        Created ConversionJob instance
    """
    now = datetime.now(timezone.utc)
    ttl_timestamp = int((now.timestamp() + 24 * 60 * 60))  # 24 hours from now

    job = ConversionJob(
        jobId=str(uuid4()),
        status=JobStatus.PENDING,
        createdAt=now,
        updatedAt=now,
        completedAt=None,
        request=request,
        result=None,
        error=None,
        userId=user_id,
        ttl=ttl_timestamp,
    )

    dynamodb = get_dynamodb_client()
    table_name = get_jobs_table_name()

    try:
        item = _job_to_dynamodb_item(job)
        dynamodb.put_item(TableName=table_name, Item=item)
        logger.info(
            "Job created successfully",
            extra={"job_id": job.jobId, "status": job.status.value},
        )
        return job
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        if error_code == "ResourceNotFoundException":
            logger.error(
                "DynamoDB table not found",
                extra={"job_id": job.jobId, "table_name": table_name},
                exc_info=True,
            )
            raise ValueError(f"DynamoDB table not found: {table_name}") from e
        elif error_code == "ConditionalCheckFailedException":
            logger.warning(
                "Conditional check failed during job creation",
                extra={"job_id": job.jobId},
                exc_info=True,
            )
            raise ValueError("Job creation failed due to conditional check") from e
        elif error_code == "ProvisionedThroughputExceededException":
            logger.error(
                "DynamoDB throughput exceeded",
                extra={"job_id": job.jobId, "table_name": table_name},
                exc_info=True,
            )
            raise RuntimeError("DynamoDB throughput exceeded, please retry") from e
        else:
            logger.error(
                "Failed to create job in DynamoDB",
                extra={"job_id": job.jobId, "error_code": error_code, "error": str(e)},
                exc_info=True,
            )
            raise


def get_job(job_id: str) -> Optional[ConversionJob]:
    """
    Retrieve a job by job ID from DynamoDB.

    Args:
        job_id: Job identifier

    Returns:
        ConversionJob if found, None otherwise
    """
    dynamodb = get_dynamodb_client()
    table_name = get_jobs_table_name()

    try:
        response = dynamodb.get_item(TableName=table_name, Key={"jobId": {"S": job_id}})
        if "Item" not in response:
            return None
        return _dynamodb_item_to_job(response["Item"])
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        if error_code == "ResourceNotFoundException":
            logger.error(
                "DynamoDB table not found",
                extra={"job_id": job_id, "table_name": table_name},
                exc_info=True,
            )
            raise ValueError(f"DynamoDB table not found: {table_name}") from e
        elif error_code == "ProvisionedThroughputExceededException":
            logger.error(
                "DynamoDB throughput exceeded",
                extra={"job_id": job_id, "table_name": table_name},
                exc_info=True,
            )
            raise RuntimeError("DynamoDB throughput exceeded, please retry") from e
        else:
            logger.error(
                "Failed to retrieve job from DynamoDB",
                extra={"job_id": job_id, "error_code": error_code, "error": str(e)},
                exc_info=True,
            )
            raise


def update_job_status(
    job_id: str,
    status: JobStatus,
    result: Optional[JobResult] = None,
    error: Optional[JobError] = None,
) -> ConversionJob:
    """
    Update job status and related fields in DynamoDB.

    Args:
        job_id: Job identifier
        status: New job status
        result: Optional result (for completed jobs)
        error: Optional error (for failed jobs)

    Returns:
        Updated ConversionJob instance

    Raises:
        ValueError: If job not found or result validation fails
    """
    # Validate result.recipe matches Recipe schema when status is completed
    if status == JobStatus.COMPLETED and result:
        recipe = result.recipe
        # Convert Pydantic model to dict for validation
        # Use mode='json' to serialize HttpUrl and other complex types to JSON-compatible types
        recipe_dict = recipe.model_dump(mode="json")
        # Validate JSON schema
        schema_errors = validate_json_schema(recipe_dict)
        if schema_errors:
            raise ValueError(f"Recipe validation failed: {[e.message for e in schema_errors]}")
        # Validate indices
        index_errors = validate_indices(recipe_dict)
        if index_errors:
            raise ValueError(f"Index validation failed: {[e.message for e in index_errors]}")
        # Validate tree structure
        tree_errors = validate_tree_structure(recipe_dict)
        if tree_errors:
            raise ValueError(
                f"Tree structure validation failed: {[e.message for e in tree_errors]}"
            )
        logger.info(
            "Recipe validation passed for completed job",
            extra={"job_id": job_id},
        )
    now = datetime.now(timezone.utc)
    dynamodb = get_dynamodb_client()
    table_name = get_jobs_table_name()

    # Build update expression
    update_expr = "SET #status = :status, updatedAt = :updatedAt"
    expr_attr_names = {"#status": "status"}
    expr_attr_values = {
        ":status": {"S": status.value},
        ":updatedAt": {"S": now.isoformat()},
    }

    # Add completedAt if status is completed or failed
    if status in (JobStatus.COMPLETED, JobStatus.FAILED):
        update_expr += ", completedAt = :completedAt"
        expr_attr_values[":completedAt"] = {"S": now.isoformat()}

    # Add result if provided
    if result:
        recipe_json = result.recipe.model_dump_json()
        update_expr += ", #result = :result"
        expr_attr_names["#result"] = "result"
        expr_attr_values[":result"] = {"M": {"recipe": {"S": recipe_json}}}

    # Add error if provided
    if error:
        error_dict = {
            "code": {"S": error.code},
            "message": {"S": error.message},
        }
        if error.details:
            error_dict["details"] = {"S": json.dumps(error.details)}
        update_expr += ", #error = :error"
        expr_attr_names["#error"] = "error"
        expr_attr_values[":error"] = {"M": error_dict}

    try:
        response = dynamodb.update_item(
            TableName=table_name,
            Key={"jobId": {"S": job_id}},
            UpdateExpression=update_expr,
            ExpressionAttributeNames=expr_attr_names,
            ExpressionAttributeValues=expr_attr_values,
            ReturnValues="ALL_NEW",
        )
        return _dynamodb_item_to_job(response["Attributes"])
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        if error_code == "ResourceNotFoundException":
            logger.error(
                "Job not found in DynamoDB",
                extra={"job_id": job_id, "table_name": table_name},
                exc_info=True,
            )
            raise ValueError(f"Job not found: {job_id}") from e
        elif error_code == "ConditionalCheckFailedException":
            logger.warning(
                "Conditional check failed during job update",
                extra={"job_id": job_id, "status": status.value},
                exc_info=True,
            )
            raise ValueError("Job update failed due to conditional check") from e
        elif error_code == "ProvisionedThroughputExceededException":
            logger.error(
                "DynamoDB throughput exceeded",
                extra={"job_id": job_id, "table_name": table_name},
                exc_info=True,
            )
            raise RuntimeError("DynamoDB throughput exceeded, please retry") from e
        else:
            logger.error(
                "Failed to update job in DynamoDB",
                extra={
                    "job_id": job_id,
                    "status": status.value,
                    "error_code": error_code,
                    "error": str(e),
                },
                exc_info=True,
            )
            raise


def find_duplicate_job(url: str, language: str, user_id: str) -> Optional[ConversionJob]:
    """
    Find existing job by owner, source identity, and language using GSI.

    Args:
        url: Recipe URL, or `text:{sha256}` identity for posted text
        language: Language code
        user_id: Cognito user sub

    Returns:
        Existing ConversionJob if found, None otherwise
    """
    dynamodb = get_dynamodb_client()
    table_name = get_jobs_table_name()
    id_language_key = f"{url}#{language}"

    try:
        response = dynamodb.query(
            TableName=table_name,
            IndexName="userId-id-language-index",
            KeyConditionExpression="#userId = :userId AND #id_lang = :id_lang",
            ExpressionAttributeNames={
                "#userId": "userId",
                "#id_lang": "id-language",
            },
            ExpressionAttributeValues={
                ":userId": {"S": user_id},
                ":id_lang": {"S": id_language_key},
            },
        )

        items = response.get("Items", [])
        if not items:
            return None

        # Filter for active jobs (pending, processing, or recently completed)
        now = datetime.now(timezone.utc)
        cutoff_time = now.timestamp() - (24 * 60 * 60)  # 24 hours ago

        for item in items:
            job = _dynamodb_item_to_job(item)
            # Return if pending or processing
            if job.status in (JobStatus.PENDING, JobStatus.PROCESSING):
                return job
            # Return if completed within 24 hours
            if job.status == JobStatus.COMPLETED and job.completedAt:
                if job.completedAt.timestamp() > cutoff_time:
                    return job
            # Skip failed jobs (allow retry)

        return None
    except ClientError as e:
        error_code = e.response.get("Error", {}).get("Code", "Unknown")
        if error_code == "ResourceNotFoundException":
            logger.error(
                "DynamoDB table or index not found",
                extra={
                    "url": url,
                    "language": language,
                    "table_name": table_name,
                },
                exc_info=True,
            )
            raise ValueError(f"DynamoDB table or index not found: {table_name}") from e
        elif error_code == "ProvisionedThroughputExceededException":
            logger.error(
                "DynamoDB throughput exceeded",
                extra={
                    "url": url,
                    "language": language,
                    "table_name": table_name,
                },
                exc_info=True,
            )
            raise RuntimeError("DynamoDB throughput exceeded, please retry") from e
        else:
            logger.error(
                "Failed to query duplicate jobs from DynamoDB",
                extra={
                    "url": url,
                    "language": language,
                    "error_code": error_code,
                    "error": str(e),
                },
                exc_info=True,
            )
            raise


def create_job_or_return_existing(request: ConversionRequest, user_id: str) -> ConversionJob:
    """
    Create a new job or return existing job if duplicate found.

    Checks for existing jobs with the same owner, source (URL or posted text),
    and language before creating.

    Args:
        request: Conversion request
        user_id: Cognito user sub

    Returns:
        ConversionJob instance (newly created or existing)
    """
    existing_job = find_duplicate_job(
        url=request.identity_value(), language=request.language, user_id=user_id
    )

    if existing_job:
        logger.info(
            "Duplicate job found, returning existing job",
            extra={
                "job_id": existing_job.jobId,
                "url": request.identity_value(),
                "language": request.language,
                "user_id": user_id,
            },
        )
        return existing_job

    return create_job(request, user_id)
