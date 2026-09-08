"""Unit tests for WebSocket handlers."""

import json
from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

from src.api import ws_handlers
from src.models.job import ConversionJob, JobStatus
from src.models.request import ConversionRequest

JOB_ID = "11111111-1111-1111-1111-111111111111"
USER_ID = "user-1"


def _job(user_id: str = USER_ID) -> ConversionJob:
    now = datetime.now(timezone.utc)
    return ConversionJob(
        jobId=JOB_ID,
        status=JobStatus.PROCESSING,
        createdAt=now,
        updatedAt=now,
        request=ConversionRequest(url="https://example.com/r", language="en"),
        userId=user_id,
        ttl=int(now.timestamp()) + 3600,
    )


@patch("src.api.ws_handlers.get_dynamodb_client")
def test_connect_stores_connection_and_user(mock_ddb):
    client = MagicMock()
    mock_ddb.return_value = client
    result = ws_handlers.connect(
        {"requestContext": {"connectionId": "abc", "authorizer": {"sub": USER_ID}}},
        None,
    )
    assert result["statusCode"] == 200
    client.put_item.assert_called_once()
    item = client.put_item.call_args.kwargs["Item"]
    assert item["connectionId"]["S"] == "abc"
    assert item["userId"]["S"] == USER_ID


@patch("src.api.ws_handlers.get_dynamodb_client")
def test_connect_unauthorized_without_user(mock_ddb):
    result = ws_handlers.connect(
        {"requestContext": {"connectionId": "abc"}},
        None,
    )
    assert result["statusCode"] == 401
    mock_ddb.return_value.put_item.assert_not_called()


@patch("src.api.ws_handlers._post_to_connection")
@patch("src.api.ws_handlers.get_job")
@patch("src.api.ws_handlers.get_dynamodb_client")
def test_subscribe_stores_job_and_notifies(mock_ddb, mock_get_job, mock_post):
    client = MagicMock()
    mock_ddb.return_value = client
    mock_get_job.return_value = _job()
    result = ws_handlers.subscribe(
        {
            "requestContext": {
                "connectionId": "conn-1",
                "authorizer": {"sub": USER_ID},
            },
            "body": json.dumps({"action": "subscribe", "jobId": JOB_ID}),
        },
        None,
    )
    assert result["statusCode"] == 200
    item = client.put_item.call_args.kwargs["Item"]
    assert item["jobId"]["S"] == JOB_ID
    assert item["userId"]["S"] == USER_ID
    mock_post.assert_called_once()
    assert mock_post.call_args.args[1]["status"] == "processing"


@patch("src.api.ws_handlers._post_to_connection")
@patch("src.api.ws_handlers.get_job")
@patch("src.api.ws_handlers.get_dynamodb_client")
def test_subscribe_rejects_other_users_job(mock_ddb, mock_get_job, mock_post):
    mock_get_job.return_value = _job(user_id="other-user")
    result = ws_handlers.subscribe(
        {
            "requestContext": {
                "connectionId": "conn-1",
                "authorizer": {"sub": USER_ID},
            },
            "body": json.dumps({"action": "subscribe", "jobId": JOB_ID}),
        },
        None,
    )
    assert result["statusCode"] == 404
    mock_ddb.return_value.put_item.assert_not_called()
    mock_post.assert_not_called()


@patch("src.api.ws_handlers.get_job")
@patch("src.api.ws_handlers.get_dynamodb_client")
def test_subscribe_unauthorized_without_user(mock_ddb, mock_get_job):
    result = ws_handlers.subscribe(
        {
            "requestContext": {"connectionId": "conn-1"},
            "body": json.dumps({"action": "subscribe", "jobId": JOB_ID}),
        },
        None,
    )
    assert result["statusCode"] == 401
    mock_get_job.assert_not_called()


@patch("src.api.ws_handlers._connections_for_job")
@patch("src.api.ws_handlers._post_to_connection")
def test_notify_job_status_on_change(mock_post, mock_connections):
    mock_connections.return_value = ["c1"]
    event = {
        "Records": [
            {
                "eventName": "MODIFY",
                "dynamodb": {
                    "OldImage": {
                        "jobId": {"S": "j1"},
                        "status": {"S": "pending"},
                    },
                    "NewImage": {
                        "jobId": {"S": "j1"},
                        "status": {"S": "completed"},
                        "updatedAt": {"S": "2026-01-01T00:00:00+00:00"},
                    },
                },
            }
        ]
    }
    ws_handlers.notify_job_status(event, None)
    mock_post.assert_called_once()
    payload = mock_post.call_args.args[1]
    assert payload["status"] == "completed"
    assert payload["jobId"] == "j1"
    assert "result" not in payload
