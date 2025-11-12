# Recipe Converter API

A serverless Python API that converts recipe URLs into structured JSON format using the Claude API.

## Setup

1. **Create virtual environment and install dependencies:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

2. **Set up environment variables:**

**Option A: Using .env file (recommended for local testing):**

```bash
# Copy example file
cp .env.example .env

# Edit .env and add your Anthropic API key
# The test script will automatically load from .env file
```

**Option B: Set environment variable directly:**

```bash
export ANTHROPIC_API_KEY=your_api_key_here
```

## Running Locally

### Option 1: Run as HTTP Server (Recommended)

Start a local HTTP server that mimics the Lambda/API Gateway setup:

```bash
# Activate virtual environment
source .venv/bin/activate

# Install Flask (if not already installed)
pip install flask

# Set API key (or use .env file)
export ANTHROPIC_API_KEY=your_api_key_here

# Start the server
python run_local.py
```

The server will start on `http://localhost:3000` (or set `PORT` env var to change).

**Test with curl:**

```bash
curl -X POST http://localhost:3000/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/recipe",
    "id": "recipe-123",
    "language": "en"
  }'
```

**Test with Python requests:**

```python
import requests

response = requests.post(
    "http://localhost:3000/convert",
    json={
        "url": "https://example.com/recipe",
        "id": "recipe-123",
        "language": "en"
    }
)
print(response.json())
```

## Testing Locally

### Option 1: Using the test script

```bash
# Activate virtual environment
source .venv/bin/activate

# Set API key
export ANTHROPIC_API_KEY=your_api_key_here

# Run test with default request
python test_local.py

# Or run with custom request file
python test_local.py test_request.json
```

### Option 2: Test with custom request

Create a JSON file with your request:

```json
{
    "url": "https://example.com/recipe",
    "id": "recipe-123",
    "language": "en"
}
```

Then run:

```bash
python test_local.py your_request.json
```

### Option 3: Test the handler directly in Python

```python
from src.api.handler import convert

event = {
    "body": json.dumps({
        "url": "https://example.com/recipe",
        "id": "recipe-123",
        "language": "en"
    })
}

response = convert(event, None)
print(response)
```

## Deployment

### Using Serverless Framework

1. **Install Serverless Framework:**

```bash
npm install -g serverless
npm install serverless-python-requirements
```

2. **Configure AWS credentials:**

```bash
aws configure
```

3. **Deploy:**

```bash
serverless deploy
```

4. **Get the endpoint URL:**

```bash
serverless info
```

### Test deployed endpoint

```bash
curl -X POST https://your-endpoint-url/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/recipe",
    "id": "recipe-123",
    "language": "en"
  }'
```

## Supported Languages

Default supported languages: `en, de, fr, es, it, pt, nl, pl, ru, ja, ko, zh`

You can customize this by setting the `SUPPORTED_LANGUAGES` environment variable.

## Project Structure

```
src/
├── api/
│   └── handler.py          # Lambda handler
├── models/                 # Pydantic models
│   ├── recipe.py
│   ├── request.py
│   ├── response.py
│   └── validation.py
├── services/               # Business logic
│   ├── converter.py        # Main orchestration
│   ├── claude_client.py    # Claude API client
│   ├── url_extractor.py    # URL content extraction
│   └── validator.py        # Recipe validation
└── utils/                  # Utilities
    ├── config.py           # Environment config
    ├── errors.py            # Error response utilities
    ├── logging.py           # Structured logging
    └── schema.py            # Schema loading
```

## Development

### Format code:

```bash
black .
```

### Lint code:

```bash
flake8 .
```

### Type check:

```bash
mypy .
```

## API Endpoints

### POST /convert

Convert a recipe URL to structured JSON.

**Request:**

```json
{
    "url": "https://example.com/recipe",
    "id": "recipe-123",
    "language": "en"
}
```

**Success Response (200):**

```json
{
  "recipe": {
    "id": "recipe-123",
    "name": "Recipe Name",
    "description": "Recipe description",
    "preparationDuration": "PT15M",
    "cookingDuration": "PT30M",
    "sourceUrl": "https://example.com/recipe",
    "ingredients": [...],
    "steps": [...]
  }
}
```

**Error Response (400/422/500):**

```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Error message",
    "details": {...}
  }
}
```

## Error Codes

-   `INVALID_LANGUAGE`: Language not supported
-   `INVALID_REQUEST`: Invalid request format
-   `URL_EXTRACTION_FAILED`: Failed to extract content from URL
-   `LLM_API_ERROR`: Claude API error
-   `VALIDATION_FAILED`: Recipe validation failed
-   `MAX_RETRIES_EXCEEDED`: Validation failed after 3 retries
