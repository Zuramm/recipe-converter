"""Step Functions task handlers for recipe conversion."""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List
from urllib.parse import urlparse

import boto3

from src.models.job import JobError, JobResult, JobStatus
from src.models.recipe import Recipe
from src.models.validation import ValidationError
from src.services.converter import (
    MAX_CONVERSION_ATTEMPTS,
    _extract_json_from_response,
    format_validation_errors_for_llm,
)
from src.services.job_service import get_job, update_job_status
from src.services.postprocess import postprocess_llm_recipe
from src.services.url_extractor import URLExtractionError, extract_recipe_content
from src.services.validator import (
    validate_indices,
    validate_json_schema,
    validate_tree_structure,
)
from src.services.bedrock_client import (
    BedrockAPIError,
    build_bedrock_request_body,
    build_conversion_prompt,
    extract_bedrock_text,
    normalize_messages_for_bedrock,
    resolve_max_tokens,
    resolve_prompt_defaults,
)
from src.utils.config import get_payload_bucket_name
from src.utils.logging import get_logger, setup_logging
from src.utils.model_selection import ModelSelection

setup_logging()
logger = get_logger(__name__)

JOB_TIMEOUT_SECONDS = 5 * 60


def _validation_feedback_message(feedback: str) -> str:
    """User-turn text sent to Bedrock after a failed conversion attempt."""
    return (
        "The previous recipe conversion had validation errors. "
        "Please correct them and return a valid JSON response.\n\n"
        f"Validation Errors:\n{feedback}\n\n"
        "Please fix these issues and return a corrected recipe JSON "
        "following the same schema requirements."
    )


def _s3_client():
    return boto3.client("s3", region_name=os.getenv("AWS_REGION", "eu-central-1"))


def _put_json(bucket: str, key: str, payload: dict) -> str:
    _s3_client().put_object(
        Bucket=bucket,
        Key=key,
        Body=json.dumps(payload).encode("utf-8"),
        ContentType="application/json",
    )
    return f"s3://{bucket}/{key}"


def _get_json(s3_uri: str) -> dict:
    parsed = urlparse(s3_uri)
    bucket = parsed.netloc
    key = parsed.path.lstrip("/")
    obj = _s3_client().get_object(Bucket=bucket, Key=key)
    return json.loads(obj["Body"].read())


def _get_text_from_bedrock_output(s3_uri: str) -> str:
    """Read Bedrock InvokeModel output from S3 and extract assistant text."""
    data = _get_json(s3_uri)
    try:
        return extract_bedrock_text(data)
    except BedrockAPIError as e:
        raise ValueError(str(e)) from e


def check_and_mark_processing(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Validate job age and mark as processing. Input: {jobId}."""
    job_id = event["jobId"]
    job = get_job(job_id)
    if not job:
        raise ValueError(f"Job not found: {job_id}")

    now = datetime.now(timezone.utc)
    age_seconds = (now - job.createdAt).total_seconds()
    if age_seconds > JOB_TIMEOUT_SECONDS:
        update_job_status(
            job_id=job_id,
            status=JobStatus.FAILED,
            error=JobError(
                code="TIMEOUT",
                message=f"Job exceeded {JOB_TIMEOUT_SECONDS // 60} minute processing timeout",
                details={"age_seconds": age_seconds},
            ),
        )
        raise ValueError("Job timed out before processing")

    update_job_status(job_id=job_id, status=JobStatus.PROCESSING)
    out = {
        "jobId": job_id,
        "url": job.request.source_url_str(),
        "language": job.request.language,
        "model": job.request.model,
        "attempt": 1,
        "conversationHistory": [],
        "validationFeedback": None,
    }
    if job.request.text is not None:
        out["recipeText"] = job.request.text
        out["imageUrls"] = []
    return out


def extract_recipe(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Fetch recipe text/images from the source URL, or keep posted text."""
    if event.get("recipeText"):
        out = dict(event)
        out.setdefault("imageUrls", [])
        return out

    url = event.get("url") or ""
    if not url:
        raise ValueError("Recipe URL or text is required")

    try:
        result = extract_recipe_content(url, extract_images=True)
        if isinstance(result, tuple):
            recipe_text, image_urls = result
        else:
            recipe_text = result
            image_urls = []
    except URLExtractionError as e:
        logger.error("URL extraction failed", extra={"url": url, "error": str(e)})
        raise

    out = dict(event)
    out["recipeText"] = recipe_text
    out["imageUrls"] = image_urls
    return out


def prepare_bedrock_input(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Build Bedrock InvokeModel body and write input/output S3 URIs."""
    bucket = get_payload_bucket_name()
    job_id = event["jobId"]
    attempt = int(event.get("attempt") or 1)
    model = event.get("model") or "sonet"
    model_id = ModelSelection.get_api_model_name(model)

    prompt_template, system_prompt = resolve_prompt_defaults(None, None)
    prompt = build_conversion_prompt(
        recipe_text=event["recipeText"],
        url=event.get("url") or "",
        language=event["language"],
        prompt_template=prompt_template,
    )

    messages: List[dict] = [{"role": "user", "content": prompt}]
    history = event.get("conversationHistory") or []
    if history:
        messages.extend(normalize_messages_for_bedrock(history))
    feedback = event.get("validationFeedback")
    if feedback:
        messages.append({"role": "user", "content": _validation_feedback_message(str(feedback))})

    body = build_bedrock_request_body(
        messages,
        system_prompt,
        max_tokens=resolve_max_tokens(model),
        provider=ModelSelection.get_provider(model),
        model=model,
    )
    prefix = f"jobs/{job_id}/attempt-{attempt}-{uuid.uuid4().hex[:8]}"
    input_uri = _put_json(bucket, f"{prefix}/input.json", body)
    # Pre-create output key path (empty placeholder so URI is known)
    output_key = f"{prefix}/output.json"
    _s3_client().put_object(Bucket=bucket, Key=output_key, Body=b"{}")
    output_uri = f"s3://{bucket}/{output_key}"

    out = dict(event)
    out["modelId"] = model_id
    out["inputS3Uri"] = input_uri
    out["outputS3Uri"] = output_uri
    out["userPrompt"] = prompt
    out["systemPrompt"] = system_prompt
    return out


def validate_and_decide(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Parse Bedrock output, postprocess, validate; decide retry vs complete."""
    attempt = int(event.get("attempt") or 1)
    output_uri = event["outputS3Uri"]
    raw_text = _get_text_from_bedrock_output(output_uri)

    history = list(event.get("conversationHistory") or [])
    feedback = event.get("validationFeedback")
    if feedback:
        history.append({"role": "user", "content": _validation_feedback_message(str(feedback))})
    history.append({"role": "assistant", "content": raw_text})

    out = {
        "jobId": event["jobId"],
        "url": event.get("url") or "",
        "language": event["language"],
        "model": event.get("model") or "sonet",
        "recipeText": event["recipeText"],
        "imageUrls": event.get("imageUrls") or [],
        "attempt": attempt,
        "conversationHistory": history,
        "ok": False,
        "shouldRetry": False,
        "recipe": None,
        "error": None,
        "validationFeedback": None,
    }

    try:
        json_text = _extract_json_from_response(raw_text)
        recipe_data = json.loads(json_text)
    except (ValueError, json.JSONDecodeError) as e:
        errors = [
            ValidationError(
                type="JSON_SCHEMA_ERROR",
                message=f"Invalid JSON response from model: {e}",
                details={"error": str(e)},
            )
        ]
        out["validationFeedback"] = format_validation_errors_for_llm(errors)
        out["error"] = {
            "code": "VALIDATION_FAILED",
            "message": errors[0].message,
            "details": {"validation_error": errors[0].message},
        }
        out["shouldRetry"] = attempt < MAX_CONVERSION_ATTEMPTS
        out["attempt"] = attempt + 1
        return out

    pp = postprocess_llm_recipe(
        recipe_data,
        source_url=event.get("url") or None,
        image_urls=event.get("imageUrls"),
    )
    if not pp.ok:
        out["validationFeedback"] = format_validation_errors_for_llm(pp.errors)
        out["error"] = {
            "code": "VALIDATION_FAILED",
            "message": pp.errors[0].message if pp.errors else "Postprocess failed",
            "details": {"validation_error": pp.errors[0].message if pp.errors else None},
        }
        out["shouldRetry"] = attempt < MAX_CONVERSION_ATTEMPTS
        out["attempt"] = attempt + 1
        return out

    recipe_data = pp.recipe or {}
    validation_errors: List[ValidationError] = []
    schema_errors = validate_json_schema(recipe_data)
    validation_errors.extend(schema_errors)
    if not schema_errors:
        index_errors = validate_indices(recipe_data)
        validation_errors.extend(index_errors)
        if not index_errors:
            validation_errors.extend(validate_tree_structure(recipe_data))

    if validation_errors:
        out["validationFeedback"] = format_validation_errors_for_llm(validation_errors)
        out["error"] = {
            "code": "VALIDATION_FAILED",
            "message": validation_errors[0].message,
            "details": {"validation_error": validation_errors[0].message},
        }
        out["shouldRetry"] = attempt < MAX_CONVERSION_ATTEMPTS
        out["attempt"] = attempt + 1
        return out

    # Normalize images
    if "images" not in recipe_data or recipe_data["images"] is None:
        recipe_data["images"] = []
    try:
        recipe = Recipe(**recipe_data)
    except Exception as e:
        errors = [
            ValidationError(
                type="JSON_SCHEMA_ERROR",
                message=f"Failed to create recipe object: {e}",
                details={"error": str(e)},
            )
        ]
        out["validationFeedback"] = format_validation_errors_for_llm(errors)
        out["error"] = {
            "code": "VALIDATION_FAILED",
            "message": str(e),
            "details": {"validation_error": str(e)},
        }
        out["shouldRetry"] = attempt < MAX_CONVERSION_ATTEMPTS
        out["attempt"] = attempt + 1
        return out

    out["ok"] = True
    out["shouldRetry"] = False
    out["recipe"] = recipe.model_dump(mode="json")
    out["error"] = None
    out["validationFeedback"] = None
    return out


def complete_job(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Persist successful conversion result."""
    job_id = event["jobId"]
    recipe = Recipe(**event["recipe"])
    update_job_status(
        job_id=job_id,
        status=JobStatus.COMPLETED,
        result=JobResult(recipe=recipe),
    )
    return {"jobId": job_id, "status": "completed"}


def fail_job(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Persist failed conversion."""
    job_id = event.get("jobId")
    if not job_id:
        # error path from Catch may nest differently
        job_id = (event.get("error") or {}).get("jobId")
    if not job_id:
        logger.error("fail_job missing jobId", extra={"event": event})
        return {"status": "failed", "error": "missing jobId"}

    err = event.get("error")
    if isinstance(err, dict) and "Error" in err:
        # Step Functions Catch shape
        message = err.get("Cause") or err.get("Error") or "Conversion failed"
        job_error = JobError(code="INTERNAL_ERROR", message=str(message)[:1000], details=None)
    elif isinstance(err, dict) and err.get("code"):
        job_error = JobError(
            code=err.get("code", "INTERNAL_ERROR"),
            message=err.get("message", "Conversion failed"),
            details=err.get("details"),
        )
    else:
        job_error = JobError(
            code="VALIDATION_FAILED" if event.get("validationFeedback") else "INTERNAL_ERROR",
            message=(
                (event.get("error") or {}).get("message")
                if isinstance(event.get("error"), dict)
                else "Conversion failed after retries"
            ),
            details=(
                {"validationFeedback": event.get("validationFeedback")}
                if event.get("validationFeedback")
                else None
            ),
        )

    # Avoid double-fail if already failed (e.g. timeout in check)
    job = get_job(job_id)
    if job and job.status == JobStatus.FAILED:
        return {"jobId": job_id, "status": "failed"}

    update_job_status(job_id=job_id, status=JobStatus.FAILED, error=job_error)
    return {"jobId": job_id, "status": "failed"}
