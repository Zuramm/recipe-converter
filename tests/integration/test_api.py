"""Integration tests for Recipe Converter API with mocked Claude API."""

import json
import os
from unittest.mock import patch

from src.api.handler import convert, get_job_status, list_models
from src.models.job import ConversionJob, JobStatus, JobResult
from src.models.recipe import Recipe
from src.models.request import ConversionRequest
from src.utils.rate_limiter import get_rate_limiter

TEST_USER_ID = "test-user-sub"


def _jwt_authorizer(user_id: str = TEST_USER_ID) -> dict:
    return {"jwt": {"claims": {"sub": user_id}}}


def create_lambda_event(body: dict, path: str = "/convert", method: str = "POST") -> dict:
    """Create a mock Lambda event for testing."""
    return {
        "httpMethod": method,
        "path": path,
        "headers": {"Content-Type": "application/json"},
        "body": json.dumps(body) if body else None,
        "requestContext": {
            "http": {
                "sourceIp": "127.0.0.1",
            },
            "authorizer": _jwt_authorizer(),
        },
    }


def create_lambda_event_with_path_params(path_params: dict, path: str = "/status/{jobId}") -> dict:
    """Create a mock Lambda event with path parameters."""
    return {
        "httpMethod": "GET",
        "path": path,
        "pathParameters": path_params,
        "headers": {"Content-Type": "application/json"},
        "requestContext": {
            "http": {
                "sourceIp": "127.0.0.1",
            },
            "authorizer": _jwt_authorizer(),
        },
    }


class TestConvertEndpoint:
    """Integration tests for POST /convert endpoint (async job submission)."""

    def setup_method(self):
        """Reset rate limiter before each test."""
        get_rate_limiter().reset()

    def test_convert_unauthorized_without_user(self):
        event = create_lambda_event({"url": "https://example.com/recipe", "language": "en"})
        event["requestContext"]["authorizer"] = {}
        response = convert(event, None)
        assert response["statusCode"] == 401
        body = json.loads(response["body"])
        assert body["error"]["code"] == "UNAUTHORIZED"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_successful_job_submission(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test successful job submission returns job ID."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        # Create request
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
            }
        )

        # Call handler
        response = convert(event, None)

        # Assertions - should return job ID
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert "jobId" in body
        assert body["jobId"] == "550e8400-e29b-41d4-a716-446655440000"
        assert body["status"] == "pending"
        assert "message" in body
        assert "X-Request-ID" in response["headers"]
        assert "X-Poll-Interval" in response["headers"]
        assert response["headers"]["X-Poll-Interval"] == "3"
        # Verify processor Lambda was invoked
        mock_invoke.assert_called_once_with("550e8400-e29b-41d4-a716-446655440000")

    def test_invalid_language_error(self):
        """Test error response for invalid language."""
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "xyz",  # Invalid language (fails Pydantic pattern validation)
            }
        )

        response = convert(event, None)

        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert "error" in body
        # Pydantic validates at creation time, so handler returns INVALID_REQUEST
        assert body["error"]["code"] == "INVALID_REQUEST"
        assert "X-Request-ID" in response["headers"]

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_url_extraction_error(self, mock_create_job, mock_find_duplicate, mock_dynamodb):
        """Test that job is created even if URL extraction will fail later (async)."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation (URL extraction happens in processor, not here)
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
            }
        )

        response = convert(event, None)

        # Job should be created successfully (errors happen in processor)
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert "jobId" in body
        assert "X-Request-ID" in response["headers"]

    def test_invalid_request_format(self):
        """Test error response for invalid request format."""
        event = create_lambda_event(
            {
                "url": "not-a-url",  # Invalid URL
                "language": "en",
            }
        )

        response = convert(event, None)

        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert "error" in body
        assert body["error"]["code"] in ["INVALID_REQUEST", "INVALID_LANGUAGE"]
        assert "X-Request-ID" in response["headers"]

    def test_missing_url_and_text(self):
        event = create_lambda_event({"language": "en"})
        response = convert(event, None)
        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert body["error"]["code"] == "INVALID_REQUEST"

    def test_url_and_text_rejected(self):
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "text": "Boil pasta until al dente.",
                "language": "en",
            }
        )
        response = convert(event, None)
        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert body["error"]["code"] == "INVALID_REQUEST"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_successful_job_submission_with_text(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        from datetime import datetime, timezone

        mock_find_duplicate.return_value = None
        now = datetime.now(timezone.utc)
        request = ConversionRequest(
            text="Boil pasta until al dente in salted water.", language="en"
        )
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        event = create_lambda_event(
            {
                "text": "Boil pasta until al dente in salted water.",
                "language": "en",
            }
        )
        response = convert(event, None)

        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert body["jobId"] == "550e8400-e29b-41d4-a716-446655440000"
        assert body["status"] == "pending"
        mock_create_job.assert_called_once()
        submitted = mock_create_job.call_args[0][0]
        assert submitted.text == "Boil pasta until al dente in salted water."
        assert submitted.url is None
        mock_invoke.assert_called_once_with("550e8400-e29b-41d4-a716-446655440000")

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_validation_retry_flow(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test that job is created (validation retries happen in processor)."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
            }
        )

        response = convert(event, None)

        # Job should be created (validation happens in processor)
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert "jobId" in body

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_claude_api_error(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test that job is created (Claude API errors happen in processor)."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
            }
        )

        response = convert(event, None)

        # Job should be created (API errors happen in processor)
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert "jobId" in body
        assert "X-Request-ID" in response["headers"]

    def test_missing_request_body(self):
        """Test error response for missing request body."""
        event = {
            "httpMethod": "POST",
            "path": "/convert",
            "headers": {"Content-Type": "application/json"},
            "body": None,
            "requestContext": {"authorizer": _jwt_authorizer()},
        }

        response = convert(event, None)

        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert "error" in body
        assert body["error"]["code"] == "INVALID_REQUEST"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_request_id_in_response(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test that request ID is included in response headers."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
            }
        )

        response = convert(event, None)

        assert "X-Request-ID" in response["headers"]
        request_id = response["headers"]["X-Request-ID"]
        assert len(request_id) > 0
        # Should be a valid UUID format
        assert len(request_id.split("-")) == 5

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_job_submission_with_haiku_model(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test job submission with haiku model parameter."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en", model="haiku")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        # Create request with haiku model
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
                "model": "haiku",
            }
        )

        # Call handler
        response = convert(event, None)

        # Assertions
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert "jobId" in body
        # Verify job was created with haiku model
        assert mock_create_job.called
        call_args = mock_create_job.call_args
        # The first argument to create_job is the ConversionRequest
        created_request = call_args[0][0] if call_args[0] else None
        if created_request:
            assert created_request.model == "haiku"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_job_submission_with_sonet_model(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test job submission with sonet model parameter."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en", model="sonet")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        # Create request with sonet model
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
                "model": "sonet",
            }
        )

        # Call handler
        response = convert(event, None)

        # Assertions
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert "jobId" in body

    def test_invalid_model_parameter(self):
        """Test error response for invalid model parameter."""
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
                "model": "invalid-model",
            }
        )

        response = convert(event, None)

        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert "error" in body
        assert body["error"]["code"] == "INVALID_REQUEST"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_job_submission_without_model_defaults_to_sonet(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test that job submission without model parameter defaults to sonet."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        # Create request without model parameter
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
            }
        )

        # Call handler
        response = convert(event, None)

        # Assertions
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert "jobId" in body
        # Verify job was created with default model (sonet)
        assert mock_create_job.called
        call_args = mock_create_job.call_args
        # The first argument to create_job is the ConversionRequest
        created_request = call_args[0][0] if call_args[0] else None
        if created_request:
            assert created_request.model == "sonet"


class TestWeightedRateLimiting:
    """Integration tests for weighted rate limiting based on model selection."""

    def setup_method(self):
        """Reset rate limiter before each test."""
        get_rate_limiter().reset()

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_weighted_rate_limiting_haiku_requests(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test that 10 haiku requests (10.0 points) are allowed within budget."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en", model="haiku")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        # Make 10 haiku requests (should all succeed - 10.0 points total)
        for i in range(10):
            event = create_lambda_event(
                {
                    "url": f"https://example.com/recipe{i}",
                    "language": "en",
                    "model": "haiku",
                }
            )
            response = convert(event, None)
            assert response["statusCode"] == 200

        # 11th request should fail (over budget)
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe11",
                "language": "en",
                "model": "haiku",
            }
        )
        response = convert(event, None)
        assert response["statusCode"] == 429

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_weighted_rate_limiting_sonet_requests(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test that 5 sonet requests (10.0 points) are allowed within budget."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en", model="sonet")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        # Make 5 sonet requests (should all succeed - 10.0 points total)
        for i in range(5):
            event = create_lambda_event(
                {
                    "url": f"https://example.com/recipe{i}",
                    "language": "en",
                    "model": "sonet",
                }
            )
            response = convert(event, None)
            assert response["statusCode"] == 200

        # 6th request should fail (over budget)
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe5",
                "language": "en",
                "model": "sonet",
            }
        )
        response = convert(event, None)
        assert response["statusCode"] == 429

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_weighted_rate_limiting_mixed_requests(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test that mixed requests consume budget correctly."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request_haiku = ConversionRequest(
            url="https://example.com/recipe", language="en", model="haiku"
        )
        request_sonet = ConversionRequest(
            url="https://example.com/recipe", language="en", model="sonet"
        )
        mock_job_haiku = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request_haiku,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_job_sonet = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440001",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request_sonet,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )

        def mock_create_job_side_effect(req, user_id=None):
            if req.model == "haiku":
                return mock_job_haiku
            return mock_job_sonet

        mock_create_job.side_effect = mock_create_job_side_effect

        # Make 4 haiku requests (4.0 points) + 3 sonet requests (6.0 points) = 10.0 points
        for i in range(4):
            event = create_lambda_event(
                {
                    "url": f"https://example.com/haiku{i}",
                    "language": "en",
                    "model": "haiku",
                }
            )
            response = convert(event, None)
            assert response["statusCode"] == 200

        for i in range(3):
            event = create_lambda_event(
                {
                    "url": f"https://example.com/sonet{i}",
                    "language": "en",
                    "model": "sonet",
                }
            )
            response = convert(event, None)
            assert response["statusCode"] == 200

        # Next request should fail (over budget)
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
                "model": "haiku",
            }
        )
        response = convert(event, None)
        assert response["statusCode"] == 429


class TestBackwardCompatibility:
    """Integration tests for backward compatibility (requests without model parameter)."""

    def setup_method(self):
        """Reset rate limiter before each test."""
        get_rate_limiter().reset()

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_request_without_model_defaults_to_sonet(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test that requests without model parameter default to sonet and use sonet weight."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        # Create request without model parameter
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
            }
        )

        # Call handler
        response = convert(event, None)

        # Assertions
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert "jobId" in body
        # Verify job was created with default model (sonet)
        assert mock_create_job.called
        call_args = mock_create_job.call_args
        created_request = call_args[0][0] if call_args[0] else None
        if created_request:
            assert created_request.model == "sonet"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_rate_limiting_without_model_uses_sonet_weight(
        self, mock_create_job, mock_find_duplicate, mock_dynamodb, mock_invoke
    ):
        """Test that rate limiting without model parameter uses sonet weight (2.0)."""
        from datetime import datetime, timezone

        # Mock no duplicate job found
        mock_find_duplicate.return_value = None

        # Mock job creation
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = mock_job

        # Make 5 requests without model (should all succeed - 10.0 points total with sonet weight)
        for i in range(5):
            event = create_lambda_event(
                {
                    "url": f"https://example.com/recipe{i}",
                    "language": "en",
                }
            )
            response = convert(event, None)
            assert response["statusCode"] == 200

        # 6th request should fail (over budget with sonet weight)
        event = create_lambda_event(
            {
                "url": "https://example.com/recipe5",
                "language": "en",
            }
        )
        response = convert(event, None)
        assert response["statusCode"] == 429


class TestJobStatusEndpoint:
    """Integration tests for GET /status/{jobId} endpoint."""

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler.get_job")
    def test_get_job_status_pending(self, mock_get_job):
        """Test getting status for pending job."""
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_get_job.return_value = mock_job

        event = create_lambda_event_with_path_params(
            {"jobId": "550e8400-e29b-41d4-a716-446655440000"}
        )

        response = get_job_status(event, None)

        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert body["jobId"] == "550e8400-e29b-41d4-a716-446655440000"
        assert body["status"] == "pending"
        assert "X-Poll-Interval" in response["headers"]
        assert response["headers"]["X-Poll-Interval"] == "3"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler.get_job")
    def test_get_job_status_completed_with_recipe(self, mock_get_job):
        """Test getting status for completed job returns recipe in result field (T036)."""
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        recipe = Recipe(
            name="Simple Pasta",
            description="A simple pasta recipe",
            preparationDuration="PT10M",
            cookingDuration="PT20M",
            sourceUrl="https://example.com/recipe",
            ingredients=[
                {"name": "pasta", "amount": {"value": 200, "unit": "Gram"}},
                {"name": "salt", "amount": None},
            ],
            steps=[
                {
                    "title": "Boil water",
                    "note": "until boiling",
                    "ingredients": [{"name": "water", "amount": None}],
                    "utensils": ["pot"],
                    "requires": [],
                },
                {
                    "title": "Cook pasta",
                    "note": "until al dente",
                    "ingredients": [
                        {"name": "pasta", "amount": {"value": 200, "unit": "Gram"}},
                        {"name": "salt", "amount": None},
                    ],
                    "utensils": ["pot"],
                    "requires": [0],
                },
            ],
        )
        result = JobResult(recipe=recipe)
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.COMPLETED,
            createdAt=now,
            updatedAt=now,
            completedAt=now,
            request=request,
            result=result,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_get_job.return_value = mock_job

        event = create_lambda_event_with_path_params(
            {"jobId": "550e8400-e29b-41d4-a716-446655440000"}
        )

        response = get_job_status(event, None)

        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert body["jobId"] == "550e8400-e29b-41d4-a716-446655440000"
        assert body["status"] == "completed"
        assert "result" in body
        assert "recipe" in body["result"]
        assert body["result"]["recipe"]["name"] == "Simple Pasta"
        assert "X-Poll-Interval" not in response["headers"]  # No poll interval for completed

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler.get_job")
    def test_get_job_status_completed_with_images(self, mock_get_job):
        """Test getting status for completed job with images property included."""
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        recipe = Recipe(
            name="Chocolate Cake",
            description="A delicious chocolate cake recipe",
            preparationDuration="PT15M",
            cookingDuration="PT45M",
            sourceUrl="https://example.com/recipe",
            images=[
                "https://example.com/images/cake-finished.jpg",
                "https://example.com/images/cake-ingredients.jpg",
            ],
            ingredients=[
                {"name": "flour", "amount": {"value": 200, "unit": "Gram"}},
            ],
            steps=[
                {
                    "title": "Mix",
                    "note": "until smooth",
                    "ingredients": [{"name": "flour", "amount": {"value": 200, "unit": "Gram"}}],
                    "utensils": ["bowl"],
                    "requires": [],
                },
            ],
        )
        result = JobResult(recipe=recipe)
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.COMPLETED,
            createdAt=now,
            updatedAt=now,
            completedAt=now,
            request=request,
            result=result,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_get_job.return_value = mock_job

        event = create_lambda_event_with_path_params(
            {"jobId": "550e8400-e29b-41d4-a716-446655440000"}
        )

        response = get_job_status(event, None)

        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert body["status"] == "completed"
        assert "result" in body
        assert "recipe" in body["result"]
        assert "images" in body["result"]["recipe"]
        assert isinstance(body["result"]["recipe"]["images"], list)
        assert len(body["result"]["recipe"]["images"]) == 2
        assert "https://example.com/images/cake-finished.jpg" in body["result"]["recipe"]["images"]
        assert (
            "https://example.com/images/cake-ingredients.jpg" in body["result"]["recipe"]["images"]
        )

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler.get_job")
    def test_get_job_status_completed_without_images(self, mock_get_job):
        """Test getting status for completed job without images (backward compatibility)."""
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        recipe = Recipe(
            name="Simple Salad",
            description="Basic green salad",
            preparationDuration="PT5M",
            cookingDuration="PT0M",
            sourceUrl="https://example.com/recipe",
            ingredients=[
                {"name": "lettuce", "amount": {"value": 200, "unit": "Gram"}},
            ],
            steps=[
                {
                    "title": "Wash",
                    "note": "thoroughly",
                    "ingredients": [{"name": "lettuce", "amount": {"value": 200, "unit": "Gram"}}],
                    "utensils": ["colander"],
                    "requires": [],
                },
            ],
        )
        result = JobResult(recipe=recipe)
        mock_job = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.COMPLETED,
            createdAt=now,
            updatedAt=now,
            completedAt=now,
            request=request,
            result=result,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_get_job.return_value = mock_job

        event = create_lambda_event_with_path_params(
            {"jobId": "550e8400-e29b-41d4-a716-446655440000"}
        )

        response = get_job_status(event, None)

        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert body["status"] == "completed"
        assert "result" in body
        assert "recipe" in body["result"]
        # Images should be present (defaults to empty list) or omitted
        if "images" in body["result"]["recipe"]:
            assert isinstance(body["result"]["recipe"]["images"], list)
            assert len(body["result"]["recipe"]["images"]) == 0

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler.get_job")
    def test_get_job_status_not_found(self, mock_get_job):
        """Test getting status for non-existent job returns 404."""
        mock_get_job.return_value = None

        event = create_lambda_event_with_path_params(
            {"jobId": "550e8400-e29b-41d4-a716-446655440001"}
        )

        response = get_job_status(event, None)

        assert response["statusCode"] == 404
        body = json.loads(response["body"])
        assert "error" in body
        assert body["error"]["code"] == "JOB_NOT_FOUND"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    def test_get_job_status_invalid_uuid(self):
        """Test getting status with invalid UUID format returns 400."""
        event = create_lambda_event_with_path_params({"jobId": "not-a-uuid"})

        response = get_job_status(event, None)

        assert response["statusCode"] == 400
        body = json.loads(response["body"])
        assert "error" in body
        assert body["error"]["code"] == "INVALID_REQUEST"

    def test_get_job_status_unauthorized_without_user(self):
        event = create_lambda_event_with_path_params(
            {"jobId": "550e8400-e29b-41d4-a716-446655440000"}
        )
        event["requestContext"]["authorizer"] = {}
        response = get_job_status(event, None)
        assert response["statusCode"] == 401
        body = json.loads(response["body"])
        assert body["error"]["code"] == "UNAUTHORIZED"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler.get_job")
    def test_get_job_status_hidden_from_other_user(self, mock_get_job):
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_get_job.return_value = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId="someone-else",
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        event = create_lambda_event_with_path_params(
            {"jobId": "550e8400-e29b-41d4-a716-446655440000"}
        )
        response = get_job_status(event, None)
        assert response["statusCode"] == 404
        body = json.loads(response["body"])
        assert body["error"]["code"] == "JOB_NOT_FOUND"

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler.get_job")
    def test_get_job_status_hidden_when_job_has_no_owner(self, mock_get_job):
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        mock_get_job.return_value = ConversionJob(
            jobId="550e8400-e29b-41d4-a716-446655440000",
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=None,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        event = create_lambda_event_with_path_params(
            {"jobId": "550e8400-e29b-41d4-a716-446655440000"}
        )
        response = get_job_status(event, None)
        assert response["statusCode"] == 404


class TestCompleteAsyncWorkflow:
    """Integration tests for complete async workflow: submit → poll → retrieve result."""

    def setup_method(self):
        """Reset rate limiter before each test."""
        get_rate_limiter().reset()

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.api.handler.get_job")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_complete_async_workflow_success(
        self,
        mock_create_job,
        mock_find_duplicate,
        mock_dynamodb,
        mock_get_job,
        mock_invoke,
    ):
        """Test complete async workflow: submit job → poll pending → poll processing → retrieve completed result."""
        from datetime import datetime, timezone

        # Step 1: Submit conversion request
        mock_find_duplicate.return_value = None
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        job_id = "550e8400-e29b-41d4-a716-446655440000"

        # Mock job creation (pending status)
        pending_job = ConversionJob(
            jobId=job_id,
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = pending_job

        # Submit job
        submit_event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
            }
        )
        submit_response = convert(submit_event, None)

        # Verify job submission
        assert submit_response["statusCode"] == 200
        submit_body = json.loads(submit_response["body"])
        assert submit_body["jobId"] == job_id
        assert submit_body["status"] == "pending"
        mock_invoke.assert_called_once_with(job_id)

        # Step 2: Poll for status (pending)
        mock_get_job.return_value = pending_job
        status_event = create_lambda_event_with_path_params({"jobId": job_id})
        status_response = get_job_status(status_event, None)

        assert status_response["statusCode"] == 200
        status_body = json.loads(status_response["body"])
        assert status_body["jobId"] == job_id
        assert status_body["status"] == "pending"
        assert "X-Poll-Interval" in status_response["headers"]
        assert status_response["headers"]["X-Poll-Interval"] == "3"

        # Step 3: Poll for status (processing)
        processing_job = ConversionJob(
            jobId=job_id,
            status=JobStatus.PROCESSING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_get_job.return_value = processing_job
        status_response = get_job_status(status_event, None)

        assert status_response["statusCode"] == 200
        status_body = json.loads(status_response["body"])
        assert status_body["status"] == "processing"
        assert "X-Poll-Interval" in status_response["headers"]

        # Step 4: Poll for status (completed with result)
        from src.models.recipe import Recipe

        completed_at = datetime.now(timezone.utc)
        recipe = Recipe(
            name="Test Recipe",
            description="A test recipe",
            preparationDuration="PT15M",
            cookingDuration="PT30M",
            sourceUrl="https://example.com/recipe",
            ingredients=[],
            steps=[],
        )
        completed_job = ConversionJob(
            jobId=job_id,
            status=JobStatus.COMPLETED,
            createdAt=now,
            updatedAt=completed_at,
            completedAt=completed_at,
            request=request,
            result=JobResult(recipe=recipe),
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_get_job.return_value = completed_job
        status_response = get_job_status(status_event, None)

        # Verify completed status with result
        assert status_response["statusCode"] == 200
        status_body = json.loads(status_response["body"])
        assert status_body["jobId"] == job_id
        assert status_body["status"] == "completed"
        assert "result" in status_body
        assert "recipe" in status_body["result"]
        assert status_body["result"]["recipe"]["name"] == "Test Recipe"
        assert status_body["completedAt"] is not None
        assert "X-Poll-Interval" not in status_response["headers"]  # No poll interval for completed

    @patch.dict(os.environ, {"JOBS_TABLE_NAME": "test-jobs-table"})
    @patch("src.api.handler._start_conversion_execution")
    @patch("src.api.handler.get_job")
    @patch("src.services.job_service.get_dynamodb_client")
    @patch("src.services.job_service.find_duplicate_job")
    @patch("src.services.job_service.create_job")
    def test_complete_async_workflow_failure(
        self,
        mock_create_job,
        mock_find_duplicate,
        mock_dynamodb,
        mock_get_job,
        mock_invoke,
    ):
        """Test complete async workflow with failure: submit job → poll → retrieve failed result."""
        from datetime import datetime, timezone

        # Step 1: Submit conversion request
        mock_find_duplicate.return_value = None
        now = datetime.now(timezone.utc)
        request = ConversionRequest(url="https://example.com/recipe", language="en")
        job_id = "550e8400-e29b-41d4-a716-446655440000"

        pending_job = ConversionJob(
            jobId=job_id,
            status=JobStatus.PENDING,
            createdAt=now,
            updatedAt=now,
            completedAt=None,
            request=request,
            result=None,
            error=None,
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_create_job.return_value = pending_job

        submit_event = create_lambda_event(
            {
                "url": "https://example.com/recipe",
                "language": "en",
            }
        )
        submit_response = convert(submit_event, None)
        assert submit_response["statusCode"] == 200

        # Step 2: Poll for status (failed)
        from src.models.job import JobError

        failed_at = datetime.now(timezone.utc)
        failed_job = ConversionJob(
            jobId=job_id,
            status=JobStatus.FAILED,
            createdAt=now,
            updatedAt=failed_at,
            completedAt=failed_at,
            request=request,
            result=None,
            error=JobError(
                code="VALIDATION_FAILED",
                message="Recipe validation failed",
                details={"field": "name"},
            ),
            userId=TEST_USER_ID,
            ttl=int(now.timestamp() + 24 * 60 * 60),
        )
        mock_get_job.return_value = failed_job

        status_event = create_lambda_event_with_path_params({"jobId": job_id})
        status_response = get_job_status(status_event, None)

        # Verify failed status with error
        assert status_response["statusCode"] == 200
        status_body = json.loads(status_response["body"])
        assert status_body["jobId"] == job_id
        assert status_body["status"] == "failed"
        assert "error" in status_body
        assert status_body["error"]["code"] == "VALIDATION_FAILED"
        assert status_body["error"]["message"] == "Recipe validation failed"
        assert status_body["completedAt"] is not None
        # Note: handler may include result=None in response, which is fine
        if "result" in status_body:
            assert status_body["result"] is None
        assert "X-Poll-Interval" not in status_response["headers"]  # No poll interval for failed


class TestListModelsEndpoint:
    """GET /models catalog."""

    def test_list_models_returns_catalog(self):
        response = list_models({}, None)
        assert response["statusCode"] == 200
        body = json.loads(response["body"])
        assert body["default"] == "sonet"
        ids = [m["id"] for m in body["models"]]
        assert "haiku" in ids
        assert "sonet" in ids
        assert "nova-lite" in ids
        assert "nova-pro" in ids
        assert "opus" in ids
        haiku_peers = [m["id"] for m in body["models"] if m["comparableTo"] == "haiku"]
        sonet_peers = [m["id"] for m in body["models"] if m["comparableTo"] == "sonet"]
        assert haiku_peers == ["haiku", "nova-lite"]
        assert sonet_peers == ["sonet", "nova-pro"]
        assert "X-Request-ID" in response["headers"]
