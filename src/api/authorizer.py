"""API Gateway Lambda authorizer — Cognito ID tokens for WebSocket $connect."""

from __future__ import annotations

import os
from typing import Any, Dict, Optional, Tuple

import jwt
from jwt import PyJWKClient

from src.utils.logging import get_logger, setup_logging

setup_logging()
logger = get_logger(__name__)

_jwks_clients: Dict[Tuple[str, str], PyJWKClient] = {}


def _cognito_config() -> Tuple[str, str, str, str]:
    pool_id = os.getenv("COGNITO_USER_POOL_ID")
    client_id = os.getenv("COGNITO_CLIENT_ID")
    region = os.getenv("AWS_REGION", "eu-central-1")
    if not pool_id or not client_id:
        raise RuntimeError("COGNITO_USER_POOL_ID and COGNITO_CLIENT_ID must be set")
    issuer = f"https://cognito-idp.{region}.amazonaws.com/{pool_id}"
    return pool_id, client_id, region, issuer


def _get_jwks_client(region: str, pool_id: str) -> PyJWKClient:
    key = (region, pool_id)
    client = _jwks_clients.get(key)
    if client is None:
        url = f"https://cognito-idp.{region}.amazonaws.com/{pool_id}/.well-known/jwks.json"
        client = PyJWKClient(url, cache_jwk_set=True)
        _jwks_clients[key] = client
    return client


def _extract_token(event: Dict[str, Any]) -> Optional[str]:
    headers = {str(k).lower(): v for k, v in (event.get("headers") or {}).items()}
    auth = headers.get("authorization") or ""
    if auth.lower().startswith("bearer "):
        return auth[7:].strip() or None

    qs = event.get("queryStringParameters") or {}
    return qs.get("token") or qs.get("idToken")


def _decode_id_token(token: str) -> Dict[str, Any]:
    pool_id, client_id, region, issuer = _cognito_config()
    signing_key = _get_jwks_client(region, pool_id).get_signing_key_from_jwt(token)
    payload = jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256"],
        audience=client_id,
        issuer=issuer,
        options={"require": ["exp", "iss", "aud", "sub"]},
    )
    if payload.get("token_use") != "id":
        raise jwt.InvalidTokenError("token_use must be id")
    return payload


def _policy(
    effect: str,
    resource: str,
    principal_id: str = "unauthorized",
    sub: str = "",
) -> Dict[str, Any]:
    return {
        "principalId": principal_id,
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
        "context": {"sub": sub},
    }


def authorize(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """Authorize WebSocket $connect requests that present a Cognito ID token."""
    resource = event.get("methodArn") or event.get("routeArn") or "*"
    token = _extract_token(event)
    if not token:
        logger.warning("Unauthorized request: missing token")
        return _policy("Deny", resource)

    try:
        payload = _decode_id_token(token)
    except Exception:
        logger.warning("Unauthorized request: invalid token")
        return _policy("Deny", resource)

    sub = str(payload.get("sub") or "")
    if not sub:
        logger.warning("Unauthorized request: token missing sub")
        return _policy("Deny", resource)

    return _policy("Allow", resource, principal_id=sub, sub=sub)
