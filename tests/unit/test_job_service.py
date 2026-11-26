"""Unit tests for job service."""

import json
from datetime import datetime, timezone
from unittest.mock import Mock, patch

import pytest
from botocore.exceptions import ClientError

from src.models.job import ConversionJob, JobStatus
from src.models.request import ConversionRequest
from src.services.job_service import (
    _dynamodb_item_to_job,
    _job_to_dynamodb_item,
    create_job,
    create_job_or_return_existing,
    get_job,
)


class TestJobDynamoDBConversion:
    """Test conversion between ConversionJob and DynamoDB items."""

    def test_job_to_dynamodb_item(self):
        """Test converting ConversionJob to DynamoDB item format."""
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        job = ConversionJob(
            jobId="test-job-id",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )

        item = _job_to_dynamodb_item(job)

        assert item["jobId"]["S"] == "test-job-id"
        assert item["status"]["S"] == "pending"
        assert item["url"]["S"] == "https://example.com/recipe"
        assert item["id-language"]["S"] == "https://example.com/recipe#en"
        assert "userId" not in item
        assert "ttl" in item

    def test_dynamodb_item_to_job(self):
        """Test converting DynamoDB item to ConversionJob."""
        now = datetime.now(timezone.utc)
        item = {
            "jobId": {"S": "test-job-id"},
            "status": {"S": "pending"},
            "createdAt": {"S": now.isoformat()},
            "updatedAt": {"S": now.isoformat()},
            "request": {
                "M": {
                    "url": {"S": "https://example.com/recipe"},
                    "language": {"S": "en"},
                }
            },
            "ttl": {"N": str(int(now.timestamp() + 24 * 60 * 60))},
        }

        job = _dynamodb_item_to_job(item)

        assert job.jobId == "test-job-id"
        assert job.status == JobStatus.PENDING
        assert str(job.request.url) == "https://example.com/recipe"
        assert job.request.language == "en"
        assert job.userId is None

    def test_text_job_roundtrip(self):
        now = datetime.now(timezone.utc)
        request = ConversionRequest(text="Boil pasta until al dente.", language="de", model="haiku")
        job = ConversionJob(
            jobId="text-job-id",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId="user-1",
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )

        item = _job_to_dynamodb_item(job)
        assert "url" not in item["request"]["M"]
        assert item["request"]["M"]["text"]["S"] == "Boil pasta until al dente."
        assert item["url"]["S"] == request.identity_value()
        assert item["id-language"]["S"] == f"{request.identity_value()}#de"

        restored = _dynamodb_item_to_job(item)
        assert restored.request.url is None
        assert restored.request.text == "Boil pasta until al dente."
        assert restored.request.language == "de"
        assert restored.request.model == "haiku"

    def test_job_to_dynamodb_item_includes_user_id(self):
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        job = ConversionJob(
            jobId="test-job-id",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId="user-1",
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )

        item = _job_to_dynamodb_item(job)
        assert item["userId"]["S"] == "user-1"

    def test_dynamodb_item_to_job_with_result(self):
        """Test converting DynamoDB item with result to ConversionJob."""
        now = datetime.now(timezone.utc)
        recipe_json = json.dumps(
            {
                "name": "Test Recipe",
                "description": "A test recipe",
                "preparationDuration": "PT15M",
                "cookingDuration": "PT30M",
                "sourceUrl": "https://example.com/recipe",
                "ingredients": [],
                "steps": [],
            }
        )

        item = {
            "jobId": {"S": "test-job-id"},
            "status": {"S": "completed"},
            "createdAt": {"S": now.isoformat()},
            "updatedAt": {"S": now.isoformat()},
            "completedAt": {"S": now.isoformat()},
            "request": {
                "M": {
                    "url": {"S": "https://example.com/recipe"},
                    "language": {"S": "en"},
                }
            },
            "result": {"M": {"recipe": {"S": recipe_json}}},
            "ttl": {"N": str(int(now.timestamp() + 24 * 60 * 60))},
        }

        job = _dynamodb_item_to_job(item)

        assert job.status == JobStatus.COMPLETED
        assert job.result is not None

    def test_dynamodb_item_to_job_with_error(self):
        """Test converting DynamoDB item with error to ConversionJob."""
        now = datetime.now(timezone.utc)
        item = {
            "jobId": {"S": "test-job-id"},
            "status": {"S": "failed"},
            "createdAt": {"S": now.isoformat()},
            "updatedAt": {"S": now.isoformat()},
            "completedAt": {"S": now.isoformat()},
            "request": {
                "M": {
                    "url": {"S": "https://example.com/recipe"},
                    "language": {"S": "en"},
                }
            },
            "error": {
                "M": {
                    "code": {"S": "VALIDATION_FAILED"},
                    "message": {"S": "Recipe validation failed"},
                    "details": {"S": json.dumps({"field": "name"})},
                }
            },
            "ttl": {"N": str(int(now.timestamp() + 24 * 60 * 60))},
        }

        job = _dynamodb_item_to_job(item)

        assert job.status == JobStatus.FAILED
        assert job.error is not None
        assert job.error.code == "VALIDATION_FAILED"
        assert job.error.details == {"field": "name"}


class TestCreateJob:
    """Test job creation."""

    @patch.dict("os.environ", {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.services.job_service.get_dynamodb_client")
    def test_create_job_success(self, mock_get_client):
        """Test successful job creation."""
        mock_dynamodb = Mock()
        mock_get_client.return_value = mock_dynamodb
        mock_dynamodb.put_item.return_value = {}

        request = ConversionRequest(url="https://example.com/recipe", language="en")

        job = create_job(request, "user-1")

        assert job.status == JobStatus.PENDING
        assert job.request == request
        assert job.userId == "user-1"
        assert job.jobId is not None
        assert job.ttl > 0
        mock_dynamodb.put_item.assert_called_once()
        item = mock_dynamodb.put_item.call_args.kwargs["Item"]
        assert item["userId"]["S"] == "user-1"

    @patch.dict("os.environ", {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.services.job_service.get_dynamodb_client")
    def test_create_job_resource_not_found_error(self, mock_get_client):
        """Test job creation with ResourceNotFoundException."""
        mock_dynamodb = Mock()
        mock_get_client.return_value = mock_dynamodb

        error_response = {"Error": {"Code": "ResourceNotFoundException"}}
        mock_dynamodb.put_item.side_effect = ClientError(error_response, "PutItem")

        request = ConversionRequest(url="https://example.com/recipe", language="en")

        with pytest.raises(ValueError, match="DynamoDB table not found"):
            create_job(request, "user-1")


class TestGetJob:
    """Test job retrieval."""

    @patch.dict("os.environ", {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.services.job_service.get_dynamodb_client")
    def test_get_job_success(self, mock_get_client):
        """Test successful job retrieval."""
        now = datetime.now(timezone.utc)
        mock_dynamodb = Mock()
        mock_get_client.return_value = mock_dynamodb

        item = {
            "jobId": {"S": "test-job-id"},
            "status": {"S": "pending"},
            "createdAt": {"S": now.isoformat()},
            "updatedAt": {"S": now.isoformat()},
            "request": {
                "M": {
                    "url": {"S": "https://example.com/recipe"},
                    "language": {"S": "en"},
                }
            },
            "ttl": {"N": str(int(now.timestamp() + 24 * 60 * 60))},
        }

        mock_dynamodb.get_item.return_value = {"Item": item}

        job = get_job("test-job-id")

        assert job is not None
        assert job.jobId == "test-job-id"
        mock_dynamodb.get_item.assert_called_once()

    @patch.dict("os.environ", {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.services.job_service.get_dynamodb_client")
    def test_get_job_not_found(self, mock_get_client):
        """Test job retrieval when job doesn't exist."""
        mock_dynamodb = Mock()
        mock_get_client.return_value = mock_dynamodb
        mock_dynamodb.get_item.return_value = {}

        job = get_job("non-existent-job-id")

        assert job is None


class TestCreateJobOrReturnExisting:
    """Test create_job_or_return_existing function."""

    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_returns_existing_job_if_duplicate_found(self, mock_create_job, mock_find_duplicate):
        """Test that existing job is returned if duplicate found."""
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        existing_job = ConversionJob(
            jobId="existing-job-id",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )

        mock_find_duplicate.return_value = existing_job

        result = create_job_or_return_existing(request, "user-1")

        assert result == existing_job
        assert result.jobId == "existing-job-id"
        mock_find_duplicate.assert_called_once_with(
            url="https://example.com/recipe", language="en", user_id="user-1"
        )
        mock_create_job.assert_not_called()

    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_creates_new_job_if_no_duplicate(self, mock_create_job, mock_find_duplicate):
        """Test that new job is created if no duplicate found."""
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        new_job = ConversionJob(
            jobId="new-job-id",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )

        mock_find_duplicate.return_value = None
        mock_create_job.return_value = new_job

        result = create_job_or_return_existing(request, "user-1")

        assert result == new_job
        assert result.jobId == "new-job-id"
        mock_create_job.assert_called_once_with(request, "user-1")
