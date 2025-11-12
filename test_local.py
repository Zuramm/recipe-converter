#!/usr/bin/env python3
"""Local testing script for Recipe Converter API."""

import json
import os
import sys
from pathlib import Path

# Load .env file if it exists
try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    # python-dotenv not installed, skip .env loading
    pass

# Add src to path
sys.path.insert(0, str(Path(__file__).parent))

from src.api.handler import convert  # noqa: E402


def create_lambda_event(body: dict) -> dict:
    """Create a mock Lambda event from request body."""
    return {
        "body": json.dumps(body),
        "headers": {"Content-Type": "application/json"},
        "httpMethod": "POST",
        "path": "/convert",
        "requestContext": {
            "requestId": "test-request-id",
            "stage": "test",
        },
    }


def main():
    """Test the convert endpoint locally."""
    # Check for API key
    if not os.getenv("ANTHROPIC_API_KEY"):
        print("ERROR: ANTHROPIC_API_KEY environment variable is required")
        print("Set it with: export ANTHROPIC_API_KEY=your_key_here")
        sys.exit(1)

    # Example request
    if len(sys.argv) > 1:
        # Read request from file
        with open(sys.argv[1], "r") as f:
            request_body = json.load(f)
    else:
        # Default test request
        request_body = {
            "url": "https://www.allrecipes.com/recipe/213742/cheesy-ham-and-hash-brown-casserole/",
            "id": "test-recipe-1",
            "language": "en",
        }

    print("Testing Recipe Converter API...")
    print(f"Request: {json.dumps(request_body, indent=2)}")
    print("\n" + "=" * 50 + "\n")

    # Create mock Lambda event
    event = create_lambda_event(request_body)
    context = None  # Context not needed for testing

    # Call handler
    try:
        response = convert(event, context)

        # Print response
        print(f"Status Code: {response['statusCode']}")
        print("Response Body:")
        response_body = json.loads(response["body"])
        print(json.dumps(response_body, indent=2))

        if response["statusCode"] == 200:
            print("\n✅ Success! Recipe converted successfully.")
        else:
            print(f"\n❌ Error: {response_body.get('error', {}).get('message', 'Unknown error')}")

    except Exception as e:
        print(f"\n❌ Exception occurred: {str(e)}")
        import traceback

        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
