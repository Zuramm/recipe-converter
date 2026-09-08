"""Unit tests for API key authorizer."""

from unittest.mock import patch

from src.api import authorizer


def test_http_api_authorized():
    with patch.object(authorizer, "_load_expected_key", return_value="secret-key"):
        result = authorizer.authorize(
            {
                "version": "2.0",
                "type": "REQUEST",
                "headers": {"x-api-key": "secret-key"},
            },
            None,
        )
    assert result == {"isAuthorized": True}


def test_http_api_unauthorized():
    with patch.object(authorizer, "_load_expected_key", return_value="secret-key"):
        result = authorizer.authorize(
            {
                "version": "2.0",
                "type": "REQUEST",
                "headers": {"x-api-key": "wrong"},
            },
            None,
        )
    assert result == {"isAuthorized": False}


def test_websocket_authorized_via_query():
    with patch.object(authorizer, "_load_expected_key", return_value="secret-key"):
        result = authorizer.authorize(
            {
                "type": "REQUEST",
                "methodArn": "arn:aws:execute-api:eu-central-1:123:api/$connect",
                "queryStringParameters": {"apiKey": "secret-key"},
            },
            None,
        )
    assert result["policyDocument"]["Statement"][0]["Effect"] == "Allow"


def test_bearer_header():
    with patch.object(authorizer, "_load_expected_key", return_value="secret-key"):
        result = authorizer.authorize(
            {
                "version": "2.0",
                "type": "REQUEST",
                "headers": {"authorization": "Bearer secret-key"},
            },
            None,
        )
    assert result == {"isAuthorized": True}
