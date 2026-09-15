#!/usr/bin/env python3
"""Local HTTP server for Recipe Converter API."""

import json
import os
import sys
from pathlib import Path

# Load .env file if it exists
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from flask import Flask, request, jsonify  # noqa: E402
from src.api.handler import convert, list_models  # noqa: E402

app = Flask(__name__)


def lambda_event_from_flask_request(flask_request):
    """Convert Flask request to Lambda event format."""
    return {
        "body": json.dumps(flask_request.get_json() or {}),
        "headers": dict(flask_request.headers),
        "httpMethod": flask_request.method,
        "path": flask_request.path,
        "requestContext": {
            "requestId": "local-request-id",
            "stage": "local",
            "authorizer": {
                "jwt": {
                    "claims": {
                        "sub": "local",
                    }
                }
            },
        },
    }


@app.route("/convert", methods=["POST"])
def convert_endpoint():
    """POST /convert endpoint."""
    try:
        # Convert Flask request to Lambda event
        event = lambda_event_from_flask_request(request)
        context = None

        # Call Lambda handler
        response = convert(event, context)

        # Convert Lambda response to Flask response
        status_code = response["statusCode"]
        body = json.loads(response["body"])

        return jsonify(body), status_code

    except Exception as e:
        return jsonify({"error": {"code": "INTERNAL_ERROR", "message": str(e)}}), 500


@app.route("/models", methods=["GET"])
def models_endpoint():
    """GET /models endpoint."""
    try:
        event = {
            "httpMethod": "GET",
            "path": "/models",
            "headers": dict(request.headers),
            "requestContext": {
                "requestId": "local-request-id",
                "stage": "local",
            },
        }
        response = list_models(event, None)
        return jsonify(json.loads(response["body"])), response["statusCode"]
    except Exception as e:
        return jsonify({"error": {"code": "INTERNAL_ERROR", "message": str(e)}}), 500


@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint."""
    return jsonify({"status": "ok"}), 200


if __name__ == "__main__":
    port = int(os.getenv("PORT", 3000))
    print(f"Starting Recipe Converter API on http://localhost:{port}")
    print("Endpoints:")
    print(f"  POST http://localhost:{port}/convert")
    print(f"  GET  http://localhost:{port}/models")
    print(f"  GET  http://localhost:{port}/health")
    print("\nPress Ctrl+C to stop\n")
    app.run(host="0.0.0.0", port=port, debug=True)
