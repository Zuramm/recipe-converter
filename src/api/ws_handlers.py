"""API Gateway WebSocket handlers and DynamoDB stream notifier."""

from __future__ import annotations

import json
import os
import time
from typing import Any, Dict, List, Optional

import boto3
from botocore.exceptions import ClientError

from src.services.job_service import get_job
from src.utils.config import get_connections_table_name
from src.utils.dynamodb import get_dynamodb_client
from src.utils.logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)

CONNECTION_TTL_SECONDS = 24 * 60 * 60


def _connections_table() -> str:
    return get_connections_table_name()


def _apigw_management_client():
    endpoint = os.getenv("WEBSOCKET_MANAGEMENT_ENDPOINT") or os.getenv("WEBSOCKET_API_ENDPOINT")
    if not endpoint:
        raise ValueError("WEBSOCKET_MANAGEMENT_ENDPOINT is required")
    return boto3.client(
        "apigatewaymanagementapi",
        endpoint_url=endpoint,
        region_name=os.getenv("AWS_REGION", "eu-central-1"),
    )


def _authorizer_user_id(event: Dict[str, Any]) -> Optional[str]:
    authorizer = (event.get("requestContext") or {}).get("authorizer") or {}
    sub = authorizer.get("sub")
    if sub:
        return str(sub)
    claims = (authorizer.get("jwt") or {}).get("claims") or {}
    sub = claims.get("sub")
    return str(sub) if sub else None


def connect(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    connection_id = event["requestContext"]["connectionId"]
    user_id = _authorizer_user_id(event)
    if not user_id:
        logger.warning("WebSocket connect missing user", extra={"connection_id": connection_id})
        return {"statusCode": 401, "body": "unauthorized"}

    ttl = int(time.time()) + CONNECTION_TTL_SECONDS
    get_dynamodb_client().put_item(
        TableName=_connections_table(),
        Item={
            "connectionId": {"S": connection_id},
            "userId": {"S": user_id},
            "ttl": {"N": str(ttl)},
        },
    )
    logger.info("WebSocket connected", extra={"connection_id": connection_id, "user_id": user_id})
    return {"statusCode": 200, "body": "connected"}


def disconnect(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    connection_id = event["requestContext"]["connectionId"]
    get_dynamodb_client().delete_item(
        TableName=_connections_table(),
        Key={"connectionId": {"S": connection_id}},
    )
    logger.info("WebSocket disconnected", extra={"connection_id": connection_id})
    return {"statusCode": 200, "body": "disconnected"}


def subscribe(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    connection_id = event["requestContext"]["connectionId"]
    user_id = _authorizer_user_id(event)
    if not user_id:
        logger.warning("WebSocket subscribe missing user", extra={"connection_id": connection_id})
        return {"statusCode": 401, "body": "unauthorized"}

    try:
        body = json.loads(event.get("body") or "{}")
    except json.JSONDecodeError:
        return {"statusCode": 400, "body": "invalid json"}

    job_id = body.get("jobId")
    if not job_id:
        return {"statusCode": 400, "body": "jobId required"}

    job = get_job(job_id)
    if not job or job.userId != user_id:
        logger.warning(
            "WebSocket subscribe denied",
            extra={"connection_id": connection_id, "job_id": job_id, "user_id": user_id},
        )
        return {"statusCode": 404, "body": "job not found"}

    ttl = int(time.time()) + CONNECTION_TTL_SECONDS
    get_dynamodb_client().put_item(
        TableName=_connections_table(),
        Item={
            "connectionId": {"S": connection_id},
            "userId": {"S": user_id},
            "jobId": {"S": job_id},
            "ttl": {"N": str(ttl)},
        },
    )

    _post_to_connection(
        connection_id,
        {
            "jobId": job.jobId,
            "status": job.status.value,
            "updatedAt": job.updatedAt.isoformat(),
        },
    )

    logger.info(
        "WebSocket subscribed",
        extra={"connection_id": connection_id, "job_id": job_id, "user_id": user_id},
    )
    return {"statusCode": 200, "body": "subscribed"}


def _post_to_connection(connection_id: str, payload: dict) -> None:
    client = _apigw_management_client()
    try:
        client.post_to_connection(
            ConnectionId=connection_id,
            Data=json.dumps(payload).encode("utf-8"),
        )
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code", "")
        if code in ("GoneException", "BadRequestException"):
            get_dynamodb_client().delete_item(
                TableName=_connections_table(),
                Key={"connectionId": {"S": connection_id}},
            )
        else:
            raise


def _connections_for_job(job_id: str) -> List[str]:
    response = get_dynamodb_client().query(
        TableName=_connections_table(),
        IndexName="jobId-index",
        KeyConditionExpression="jobId = :j",
        ExpressionAttributeValues={":j": {"S": job_id}},
    )
    return [item["connectionId"]["S"] for item in response.get("Items", [])]


def notify_job_status(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """DynamoDB stream handler: push status-only events to subscribed sockets."""
    for record in event.get("Records", []):
        if record.get("eventName") not in ("MODIFY", "INSERT"):
            continue
        new_image = record.get("dynamodb", {}).get("NewImage") or {}
        old_image = record.get("dynamodb", {}).get("OldImage") or {}
        if "jobId" not in new_image or "status" not in new_image:
            continue

        job_id = new_image["jobId"]["S"]
        new_status = new_image["status"]["S"]
        old_status = old_image.get("status", {}).get("S")
        if new_status == old_status:
            continue
        if new_status not in ("processing", "completed", "failed"):
            continue

        updated_at = new_image.get("updatedAt", {}).get("S")
        payload = {
            "jobId": job_id,
            "status": new_status,
            "updatedAt": updated_at,
        }
        for connection_id in _connections_for_job(job_id):
            try:
                _post_to_connection(connection_id, payload)
            except Exception:
                logger.exception(
                    "Failed to notify connection",
                    extra={"connection_id": connection_id, "job_id": job_id},
                )

    return {"ok": True}
