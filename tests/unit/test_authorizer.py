"""Unit tests for Cognito JWT WebSocket authorizer."""

from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock, patch

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa

from src.api import authorizer

POOL_ID = "eu-central-1_testpool"
CLIENT_ID = "test-client-id"
REGION = "eu-central-1"
ISSUER = f"https://cognito-idp.{REGION}.amazonaws.com/{POOL_ID}"
_PRIVATE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_PUBLIC_KEY = _PRIVATE_KEY.public_key()


class _FakeSigningKey:
    def __init__(self, key):
        self.key = key


def _token(**overrides) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": "user-1",
        "iss": ISSUER,
        "aud": CLIENT_ID,
        "exp": now + timedelta(hours=1),
        "iat": now,
        "token_use": "id",
    }
    payload.update(overrides)
    return jwt.encode(payload, _PRIVATE_KEY, algorithm="RS256")


def _jwks_patch():
    client = MagicMock()
    client.get_signing_key_from_jwt.return_value = _FakeSigningKey(_PUBLIC_KEY)
    return patch.object(authorizer, "_get_jwks_client", return_value=client)


def _env():
    return patch.dict(
        "os.environ",
        {
            "COGNITO_USER_POOL_ID": POOL_ID,
            "COGNITO_CLIENT_ID": CLIENT_ID,
            "AWS_REGION": REGION,
        },
        clear=False,
    )


def test_websocket_authorized_via_query_token():
    with _env(), _jwks_patch():
        result = authorizer.authorize(
            {
                "type": "REQUEST",
                "methodArn": "arn:aws:execute-api:eu-central-1:123:api/$connect",
                "queryStringParameters": {"token": _token()},
            },
            None,
        )
    assert result["policyDocument"]["Statement"][0]["Effect"] == "Allow"
    assert result["principalId"] == "user-1"
    assert result["context"]["sub"] == "user-1"


def test_websocket_authorized_via_bearer_header():
    with _env(), _jwks_patch():
        result = authorizer.authorize(
            {
                "type": "REQUEST",
                "methodArn": "arn:aws:execute-api:eu-central-1:123:api/$connect",
                "headers": {"authorization": f"Bearer {_token()}"},
            },
            None,
        )
    assert result["policyDocument"]["Statement"][0]["Effect"] == "Allow"
    assert result["context"]["sub"] == "user-1"


def test_missing_token_denied():
    with _env():
        result = authorizer.authorize(
            {
                "type": "REQUEST",
                "methodArn": "arn:aws:execute-api:eu-central-1:123:api/$connect",
                "queryStringParameters": {},
            },
            None,
        )
    assert result["policyDocument"]["Statement"][0]["Effect"] == "Deny"


def test_invalid_token_denied():
    with _env(), _jwks_patch():
        result = authorizer.authorize(
            {
                "type": "REQUEST",
                "methodArn": "arn:aws:execute-api:eu-central-1:123:api/$connect",
                "queryStringParameters": {"token": "not-a-jwt"},
            },
            None,
        )
    assert result["policyDocument"]["Statement"][0]["Effect"] == "Deny"


def test_access_token_denied():
    with _env(), _jwks_patch():
        result = authorizer.authorize(
            {
                "type": "REQUEST",
                "methodArn": "arn:aws:execute-api:eu-central-1:123:api/$connect",
                "queryStringParameters": {"token": _token(token_use="access")},
            },
            None,
        )
    assert result["policyDocument"]["Statement"][0]["Effect"] == "Deny"


def test_wrong_audience_denied():
    with _env(), _jwks_patch():
        result = authorizer.authorize(
            {
                "type": "REQUEST",
                "methodArn": "arn:aws:execute-api:eu-central-1:123:api/$connect",
                "queryStringParameters": {"token": _token(aud="other-client")},
            },
            None,
        )
    assert result["policyDocument"]["Statement"][0]["Effect"] == "Deny"
