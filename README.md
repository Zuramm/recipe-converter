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

### Prerequisites

1. **AWS Account**: You need an AWS account with appropriate permissions
2. **AWS CLI**: Install and configure AWS CLI
3. **Node.js**: Required for Serverless Framework (v14+)
4. **Python 3.11**: Already installed for development

### Step 1: Install Serverless Framework

```bash
# Install Serverless Framework globally
npm install -g serverless

# Install project dependencies (including serverless-python-requirements plugin)
npm install
```

### Step 2: Configure AWS Credentials

```bash
# Configure AWS credentials (if not already done)
aws configure

# Or set environment variables
export AWS_ACCESS_KEY_ID=your_access_key
export AWS_SECRET_ACCESS_KEY=your_secret_key
export AWS_DEFAULT_REGION=us-east-1
```

**Required AWS Permissions:**

-   Lambda: Create/Update functions
-   API Gateway: Create/Update APIs
-   IAM: Create/Update roles and policies
-   CloudFormation: Create/Update stacks
-   S3: Create/Update buckets (for deployment artifacts)

### Step 3: Set Environment Variables

Set your Anthropic API key as an environment variable:

```bash
export ANTHROPIC_API_KEY=your_anthropic_api_key_here
```

Or create a `.env` file (for local deployment testing):

```bash
ANTHROPIC_API_KEY=your_anthropic_api_key_here
LOG_LEVEL=INFO
```

### Step 4: Deploy to AWS

```bash
# Deploy the service
serverless deploy

# Or deploy with verbose output
serverless deploy --verbose
```

**What happens during deployment:**

1. Serverless Framework packages your Python code and dependencies
2. Creates/updates AWS Lambda function
3. Creates/updates API Gateway HTTP API
4. Sets up IAM roles and permissions
5. Configures environment variables

### Step 5: Get Your Endpoint URL

```bash
# Get deployment information
serverless info

# Or get just the endpoint URL
serverless info --verbose | grep "POST"
```

The output will show your API endpoint URL, something like:

```
https://abc123xyz.execute-api.us-east-1.amazonaws.com/convert
```

### Step 6: Test the Deployed Endpoint

```bash
# Replace with your actual endpoint URL
curl -X POST https://your-endpoint-url/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://www.spicebar.de/rezepte/kuerbis-risotto-a-la-spicebar-289",
    "id": "recipe-123",
    "language": "en"
  }'
```

### Step 7: View Logs

```bash
# View real-time logs
serverless logs -f convert --tail

# View recent logs
serverless logs -f convert
```

### Additional Commands

```bash
# Remove the entire stack
serverless remove

# Deploy only the function (faster, for code changes)
serverless deploy function -f convert

# Check deployment status
serverless info
```

### Environment Variables in Production

The `serverless.yml` file is configured to use environment variables:

-   `ANTHROPIC_API_KEY`: Your Anthropic API key (required)
-   `LOG_LEVEL`: Logging level (default: INFO)

You can override these during deployment:

```bash
ANTHROPIC_API_KEY=your_key LOG_LEVEL=DEBUG serverless deploy
```

Or set them in AWS Lambda console after deployment.

### Troubleshooting

**Issue: "serverless: command not found"**

```bash
npm install -g serverless
```

**Issue: "Access Denied" errors**

-   Check AWS credentials: `aws sts get-caller-identity`
-   Verify IAM permissions for Lambda, API Gateway, CloudFormation

**Issue: "Module not found" errors**

-   Ensure all dependencies are in `requirements.txt`
-   Check that `serverless-python-requirements` plugin is installed

**Issue: Timeout errors**

-   Increase timeout in `serverless.yml` (currently 30 seconds)
-   Check CloudWatch logs for detailed error messages

### Cost Estimation

For the free tier and low usage:

-   **Lambda**: 1M free requests/month, 400,000 GB-seconds free
-   **API Gateway**: 1M free requests/month (HTTP API)
-   **CloudWatch Logs**: 5GB free/month

Estimated cost for <100 recipes/day: **$0-2/month**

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
