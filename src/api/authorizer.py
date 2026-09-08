"""API Gateway Lambda authorizer — shared API key for HTTP + WebSocket."""

from __future__ import annotations

import os
import secrets
import time
from typing import Any, Dict, Optional

import boto3
from botocore.exceptions import ClientError

from src.utils.logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)

_cached_key: Optional[str] = None
_cached_at: float = 0.0
_CACHE_TTL_SECONDS = 300


def _load_expected_key() -> str:
    """Load API key from env override or Secrets Manager (cached)."""
    global _cached_key, _cached_at

    env_key = os.getenv("API_KEY")
    if env_key:
        return env_key

    now = time.time()
    if _cached_key is not None and (now - _cached_at) < _CACHE_TTL_SECONDS:
        return _cached_key

    secret_arn = os.getenv("API_KEY_SECRET_ARN")
    if not secret_arn:
        raise RuntimeError("API_KEY_SECRET_ARN or API_KEY must be set")

    client = boto3.client("secretsmanager", region_name=os.getenv("AWS_REGION", "eu-central-1"))
    try:
        resp = client.get_secret_value(SecretId=secret_arn)
    except ClientError:
        logger.exception("Failed to read API key secret")
        raise

    key = resp.get("SecretString") or ""
    if not key:
        raise RuntimeError("API key secret is empty")

    _cached_key = key
    _cached_at = now
    return key


def _extract_provided_key(event: Dict[str, Any]) -> Optional[str]:
    headers = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
    if headers.get("x-api-key"):
        return headers["x-api-key"]

    auth = headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()

    qs = event.get("queryStringParameters") or {}
    return qs.get("apiKey") or qs.get("api_key")


def _is_http_api_simple(event: Dict[str, Any]) -> bool:
    """HTTP API payload format 2.0 with simple responses."""
    return event.get("version") == "2.0" and event.get("type") == "REQUEST"


def _policy(effect: str, resource: str) -> Dict[str, Any]:
    return {
        "principalId": "apikey",
        "policyDocument": {
            "Version": "2012-10-17",
            "Statement": [
                {
                    "Action": "execute-api:Invoke",
                    "Effect": effect,
                    "Resource": resource,
                }
            ],
        },
    }


def authorize(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Authorize requests that present the shared API key."""
    provided = _extract_provided_key(event)
    try:
        expected = _load_expected_key()
    except Exception:
        logger.error("Authorizer misconfigured")
        if _is_http_api_simple(event):
            return {"isAuthorized": False}
        return _policy("Deny", event.get("methodArn") or event.get("routeArn") or "*")

    authorized = bool(provided) and secrets.compare_digest(provided, expected)
    if not authorized:
        logger.warning("Unauthorized request")

    if _is_http_api_simple(event):
        return {"isAuthorized": authorized}

    # WebSocket / IAM-policy authorizer response
    resource = event.get("methodArn") or event.get("routeArn") or "*"
    return _policy("Allow" if authorized else "Deny", resource)
