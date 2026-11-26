# Recipe Converter API

A serverless Python API (AWS SAM) that converts recipe URLs or pasted recipe text into structured JSON using **Amazon Bedrock** (Claude via EU inference profiles), orchestrated with **Step Functions**. Clients get status over **WebSocket** and fetch the full result with `GET /status/{jobId}`.

## Setup

1. **Create virtual environment and install dependencies:**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

2. **AWS credentials** (Bedrock + local eval collection):

```bash
cp .env.example .env
# Configure AWS_PROFILE / credentials for eu-central-1
# Enable Claude model access in Amazon Bedrock (EU inference profiles)
```

## Deploy (SAM)

```bash
# Local build uses the same Python as Lambda (3.14 on PATH — your .venv is fine):
sam build

# Or build in Docker:
# sam build --use-container

sam deploy --guided   # first time; afterward: sam deploy
```

Stack outputs include `HttpApiUrl`, `WebSocketUrl`, `UserPoolId`, `UserPoolClientId`, and `CognitoRegion`.

### Authentication (Cognito — no API key)

The app embeds **public** identifiers only: region, user pool ID, and app client ID (no client secret). Users sign up / sign in with email and password. Amplify Auth or the Cognito SDK stores tokens in the OS keychain and refreshes them. Send the **ID token** (not the access token):

- HTTP: `Authorization: Bearer <idToken>`
- WebSocket `$connect`: `wss://.../dev?token=<idToken>`

Self-signup with email verification. After deploy, delete the leftover Secrets Manager secret `recipe-converter-api-key-dev` and its KMS key if they still exist (orphaned by the auth cutover).

### Client flow

```bash
# After the user exists and is confirmed:
AUTH=$(aws cognito-idp initiate-auth \
  --auth-flow USER_PASSWORD_AUTH \
  --client-id YOUR_USER_POOL_CLIENT_ID \
  --auth-parameters USERNAME=you@example.com,PASSWORD='your-password' \
  --query 'AuthenticationResult.IdToken' --output text)
BASE=https://YOUR_HTTP_API.execute-api.eu-central-1.amazonaws.com

curl -X POST "$BASE/convert" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $AUTH" \
  -d '{"url":"https://example.com/recipe","language":"en","model":"haiku"}'

# Or post recipe text directly (skips URL fetching):
curl -X POST "$BASE/convert" \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $AUTH" \
  -d '{"text":"Boil 200g pasta in salted water until al dente. Drain and serve.","language":"en","model":"haiku"}'
```

1. `POST /convert` with `Authorization: Bearer <idToken>` → `{ jobId, status, websocketUrl }`
2. Connect to `wss://.../dev?token=<idToken>`, send `{"action":"subscribe","jobId":"..."}`
3. Receive status events: `{ jobId, status, updatedAt }`
4. On `completed`/`failed`, `GET /status/{jobId}` with the same Bearer token for the full body
5. Polling `GET /status/{jobId}` remains a fallback
6. Jobs are private to the signed-in account

## Running Locally

### Option 1: Run as HTTP Server (API smoke tests)

Uses the in-process converter (Bedrock via your AWS credentials). Step Functions / WebSocket need a deployed stack. Local HTTP is unauthenticated (a synthetic user is injected).

```bash
source .venv/bin/activate
export AWS_REGION=eu-central-1
python run_local.py
```

**Test with curl:**

```bash
curl -X POST http://localhost:3000/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/recipe",
    "language": "en",
    "model": "haiku"
  }'
```

Post recipe text instead of a URL:

```bash
curl -X POST http://localhost:3000/convert \
  -H "Content-Type: application/json" \
  -d '{
    "text": "Boil 200g pasta in salted water until al dente. Drain and serve.",
    "language": "en",
    "model": "haiku"
  }'
```

**Test with Python requests:**

```python
import requests

# Default (sonet model)
response = requests.post(
    "http://localhost:3000/convert",
    json={
        "url": "https://example.com/recipe",
        "id": "recipe-123",
        "language": "en"
    }
)

# With pasted recipe text
response = requests.post(
    "http://localhost:3000/convert",
    json={
        "text": "Boil 200g pasta in salted water until al dente. Drain and serve.",
        "language": "en",
        "model": "haiku",
    },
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

## AWS Setup Guide

This guide will walk you through setting up AWS correctly for deploying the Recipe Converter API.

### Step 1: Create an AWS Account

1. **Sign up for AWS:**

    - Go to [https://aws.amazon.com/](https://aws.amazon.com/)
    - Click "Create an AWS Account"
    - Follow the registration process
    - You'll need a credit card (AWS Free Tier includes 1M Lambda requests/month)

2. **Verify your account:**
    - Check your email for verification
    - Complete phone verification if required

### Step 2: Install AWS CLI

**On macOS (using Homebrew):**

```bash
# Install AWS CLI
brew install awscli

# Verify installation
aws --version
```

**On Linux:**

```bash
# Download and install AWS CLI
curl "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o "awscliv2.zip"
unzip awscliv2.zip
sudo ./aws/install

# Verify installation
aws --version
```

**On Windows:**

```bash
# Using PowerShell
msiexec.exe /i https://awscli.amazonaws.com/AWSCLIV2.msi

# Or using Chocolatey
choco install awscli

# Verify installation
aws --version
```

### Step 3: Create an IAM User

For security best practices, create a dedicated IAM user instead of using your root account:

1. **Log in to AWS Console:**

    - Go to [https://console.aws.amazon.com/](https://console.aws.amazon.com/)
    - Sign in with your root account

2. **Navigate to IAM:**

    - Search for "IAM" in the services search bar
    - Click on "IAM" service

3. **Create a new user:**

    - Click "Users" in the left sidebar
    - Click "Create user"
    - Enter a username (e.g., `recipe-converter-deploy`)
    - Click "Next"

4. **Set permissions:**

    - Select "Attach policies directly"
    - Search for and attach these managed policies:
        - `AWSLambda_FullAccess`
        - `AmazonAPIGatewayAdministrator`
        - `IAMFullAccess`
        - `CloudFormationFullAccess`
        - `AmazonS3FullAccess`
        - `CloudWatchLogsFullAccess` (required for Lambda log groups)
    - Click "Next"

5. **Review and create:**

    - Review the user details
    - Click "Create user"

6. **Create access keys:**
    - Click on the newly created user
    - Go to the "Security credentials" tab
    - Click "Create access key"
    - Select "Command Line Interface (CLI)" as the use case
    - Check the confirmation box and click "Next"
    - Optionally add a description tag
    - Click "Create access key"
    - **IMPORTANT:** Copy both the Access Key ID and Secret Access Key immediately
    - Click "Download .csv file" to save them securely
    - Store these credentials securely (you won't be able to see the secret key again)

### Step 4: Configure AWS Credentials

**Option A: Using `aws configure` (Recommended):**

```bash
# Run the configure command
aws configure

# You'll be prompted for:
# AWS Access Key ID: [paste your Access Key ID]
# AWS Secret Access Key: [paste your Secret Access Key]
# Default region name: us-east-1
# Default output format: json
```

This stores credentials in `~/.aws/credentials` and config in `~/.aws/config`.

**Option B: Using Environment Variables:**

```bash
# Set environment variables (add to your ~/.zshrc or ~/.bashrc for persistence)
export AWS_ACCESS_KEY_ID=your_access_key_id_here
export AWS_SECRET_ACCESS_KEY=your_secret_access_key_here
export AWS_DEFAULT_REGION=us-east-1
```

**Option C: Using Named Profiles (for multiple AWS accounts):**

```bash
# Configure a named profile
aws configure --profile recipe-converter

# Use the profile when deploying
AWS_PROFILE=recipe-converter sam deploy
```

### Step 5: Verify AWS Setup

Test that your AWS credentials are configured correctly:

```bash
# Verify your identity
aws sts get-caller-identity

# Expected output:
# {
#     "UserId": "AIDA...",
#     "Account": "123456789012",
#     "Arn": "arn:aws:iam::123456789012:user/recipe-converter-deploy"
# }

# Test S3 access (list buckets)
aws s3 ls

# Test Lambda access (list functions - may be empty initially)
aws lambda list-functions --region us-east-1
```

If you see errors, check:

-   Credentials are correct
-   IAM user has the required permissions
-   Region is set correctly

### Step 6: Install AWS SAM CLI

Deploy uses **AWS SAM** (Python only — no Node.js / npm).

```bash
# macOS (Homebrew)
brew install aws-sam-cli

# Verify
sam --version

# Python deps for local work
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt
```

See [Deploy](#deploy) above for `sam build` / `sam deploy`.

### Step 7: Verify Required Permissions

Your IAM user should have permissions for:

-   **Lambda**: Create/Update/Delete functions, invoke functions
-   **API Gateway**: Create/Update/Delete APIs, stages, routes
-   **IAM**: Create/Update roles and policies (for Lambda execution role)
-   **CloudFormation**: Create/Update/Delete stacks (Serverless uses CloudFormation)
-   **S3**: Create/Update buckets (for deployment artifacts)
-   **CloudWatch Logs**: Create log groups and streams (required for Lambda logging)

**Important:** Make sure `CloudWatchLogsFullAccess` is attached to your IAM user (see Step 3). Without it, deployment will fail with a "logs:CreateLogGroup" permission error.

### Step 8: Set Environment Variables for Deployment

Set your Anthropic API key before deploying:

```bash
# Set the API key as an environment variable
export ANTHROPIC_API_KEY=your_anthropic_api_key_here

# Optional: Set log level
export LOG_LEVEL=INFO
```

Or create a `.env` file (for local deployment testing):

```bash
ANTHROPIC_API_KEY=your_anthropic_api_key_here
LOG_LEVEL=INFO
```

### AWS Setup Troubleshooting

**Issue: "Unable to locate credentials"**

```bash
# Check if credentials are configured
aws configure list

# If empty, run:
aws configure

# Or verify credentials file exists
cat ~/.aws/credentials
```

**Issue: "Access Denied" when running AWS commands**

-   Verify your IAM user has the required policies attached
-   Check that access keys are active (not disabled)
-   Ensure you're using the correct access key ID and secret

**Issue: "aws: command not found"**

-   Verify AWS CLI is installed: `aws --version`
-   If not installed, follow Step 2 installation instructions
-   On macOS, ensure Homebrew is up to date: `brew update`

**Issue: "InvalidClientTokenId" or "SignatureDoesNotMatch"**

-   Your access key ID or secret access key is incorrect
-   Regenerate access keys in IAM console
-   Reconfigure: `aws configure`

**Issue: "Region not specified"**

```bash
# Set default region
aws configure set region us-east-1

# Or set as environment variable
export AWS_DEFAULT_REGION=us-east-1
```

**Issue: Permission errors during deployment**

-   Verify all required IAM policies are attached (see Step 3 and Step 7)
-   **Common error: "logs:CreateLogGroup"** - Add `CloudWatchLogsFullAccess` policy to your IAM user
-   Check CloudWatch Logs permissions if logs fail
-   Ensure IAM user has permission to create IAM roles (for Lambda execution role)

**Quick Verification Commands:**

```bash
# Check current AWS identity
aws sts get-caller-identity

# List S3 buckets (tests S3 permissions)
aws s3 ls

# List Lambda functions (tests Lambda permissions)
aws lambda list-functions --region us-east-1

# List API Gateways (tests API Gateway permissions)
aws apigatewayv2 get-apis --region us-east-1
```

## Deployment

Now that AWS is set up correctly, you can proceed with deployment.

### Step 1: Activate Virtual Environment

**Important:** If you're using a Python virtual environment, activate it before deploying:

```bash
# Activate your virtual environment
source .venv/bin/activate

# Verify Python is from venv
which python3
# Should show: /path/to/project/.venv/bin/python3

# Verify pip is from venv
which pip
# Should show: /path/to/project/.venv/bin/pip
```

### Step 2: Deploy to AWS

```bash
# Make sure venv is activated and ANTHROPIC_API_KEY is set
export ANTHROPIC_API_KEY=your_anthropic_api_key_here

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

### Step 3: Get Your Endpoint URL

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

### Step 4: Test the Deployed Endpoint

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

### Step 5: View Logs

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

**Issue: "logs:CreateLogGroup" permission error**

This error occurs when your IAM user doesn't have CloudWatch Logs permissions:

```
User: arn:aws:iam::... is not authorized to perform: logs:CreateLogGroup
```

**Solution:** Add the `CloudWatchLogsFullAccess` policy to your IAM user:

1. Go to AWS Console → IAM → Users
2. Select your IAM user (e.g., `recipe-converter-deploy`)
3. Click "Add permissions" → "Attach policies directly"
4. Search for and attach `CloudWatchLogsFullAccess`
5. Click "Next" → "Add permissions"
6. Try deploying again: `serverless deploy`

**Issue: "Stack is in UPDATE_ROLLBACK_COMPLETE_CLEANUP_IN_PROGRESS state"**

This error occurs when a previous deployment failed and CloudFormation is cleaning up the stack. The stack cannot be updated while in this state.

**Solution 1: Wait for cleanup to complete (recommended)**

```bash
# Wait a few minutes, then check stack status
aws cloudformation describe-stacks \
  --stack-name recipe-converter-api-dev \
  --region eu-central-1 \
  --query 'Stacks[0].StackStatus'

# Once status is UPDATE_ROLLBACK_COMPLETE, you can deploy again
serverless deploy
```

**Solution 2: Remove and redeploy (if cleanup is stuck)**

If the cleanup takes too long or gets stuck, remove the stack and redeploy:

```bash
# Remove the entire stack
serverless remove

# Wait for removal to complete (check AWS Console if needed)
# Then deploy fresh
source .venv/bin/activate
export ANTHROPIC_API_KEY=your_key_here
serverless deploy
```

**Solution 3: Delete stack via AWS Console**

1. Go to AWS Console → CloudFormation
2. Select the stack `recipe-converter-api-dev`
3. Click "Delete"
4. Wait for deletion to complete
5. Deploy again: `serverless deploy`

**Issue: "Module not found" errors**

-   Ensure all dependencies are in `requirements.txt`
-   Check that `serverless-python-requirements` plugin is installed

**Issue: "Error: spawn ENOTDIR" when using virtual environment**

This error occurs when `serverless-python-requirements` can't find the correct Python/pip executables. Solutions:

1. **Activate your virtual environment before deploying:**

    ```bash
    source .venv/bin/activate
    which python3  # Verify it points to .venv/bin/python3
    serverless deploy
    ```

2. **Verify Python and pip are accessible:**

    ```bash
    # After activating venv
    python3 --version
    pip --version
    ```

3. **If the error persists, explicitly set the Python path in `serverless.yml`:**

    ```yaml
    custom:
        pythonRequirements:
            pythonBin: .venv/bin/python3
    ```

4. **Alternative: Use system Python (not recommended for production):**
    ```bash
    # Deactivate venv
    deactivate
    # Install dependencies globally (not recommended)
    pip3 install -r requirements.txt
    serverless deploy
    ```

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

## Eval harness

Local tooling to collect conversion traces, score them against golden recipes, grade results in HTML, and compare runs. This is not part of the production API.

```bash
source .venv/bin/activate
python -m src.eval collect --model sonet
python -m src.eval collect --model sonet --prompt evals/prompts/v2.txt
python -m src.eval collect --model sonet --prompt evals/prompts/anthropic-recomendation.txt
python -m src.eval dump-prompt -o evals/prompts/v2.txt
python -m src.eval report <runId>
python -m src.eval review <runId>
python -m src.eval compare <runA> <runB>
```

Golden cases live in `evals/cases/`. Override the conversion prompt with `--prompt` or `promptFile` in `evals/config.json` (`--prompt` wins). Full operator workflow: [specs/006-eval-harness/quickstart.md](specs/006-eval-harness/quickstart.md).

## Step Functions inspector

Local HTML tool that lists recent production conversion executions (date, source URL, success/failure) and opens the Bedrock chat for one run. Recipe JSON in the chat is drawn as a Mermaid step graph. Uses your AWS credentials; Bedrock payloads in S3 expire after 1 day, so full chats are only available for recent runs.

```bash
source .venv/bin/activate
python -m src.inspect
# http://127.0.0.1:8766/
```

Optional `--port` and `--stage`. If `STATE_MACHINE_ARN` / `PAYLOAD_BUCKET_NAME` are unset, they are derived from `STAGE` (default `dev`) and the current AWS account. See `.env.example`.

## Project Structure

```
src/
├── api/
│   └── handler.py          # Lambda handler
├── inspect/                # Local Step Functions run inspector
├── models/                 # Pydantic models
│   ├── recipe.py
│   ├── request.py
│   ├── response.py
│   └── validation.py
├── services/               # Business logic
│   ├── converter.py        # Main orchestration
│   ├── bedrock_client.py   # Bedrock API client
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

### GET /models

List conversion models the API will accept in `POST /convert`. No authentication required.

```bash
curl "$BASE/models"
```

**Success Response (200 OK):**

```json
{
  "default": "sonet",
  "models": [
    {
      "id": "haiku",
      "name": "Claude Haiku 4.5",
      "provider": "anthropic",
      "tier": "fast",
      "comparableTo": "haiku",
      "rateLimitWeight": 1.0,
      "description": "Fast, low-cost Claude. Best for straightforward recipes.",
      "default": false
    }
  ]
}
```

Use `id` as the `model` field on convert requests. `comparableTo` groups models by capability:

| Class (`comparableTo`) | Models | Typical use |
| --- | --- | --- |
| `haiku` | `haiku` (Claude Haiku 4.5), `nova-lite` (Amazon Nova 2 Lite) | Fast and cheap |
| `sonet` | `sonet` (Claude Sonnet 4.6), `nova-pro` (Amazon Nova Pro) | Balanced quality |
| `opus` | `opus` (Claude Opus 4.6) | Highest quality |

### POST /convert

Submit a recipe conversion request. Returns a job ID immediately and processes the conversion asynchronously. Send either `url` or `text`, not both.

**Request (URL):**

```json
{
    "url": "https://example.com/recipe",
    "language": "en",
    "model": "haiku"
}
```

**Request (pasted text):**

```json
{
    "text": "Boil 200g pasta in salted water until al dente. Drain and serve.",
    "language": "en",
    "model": "haiku"
}
```

**Model Parameter (Optional):**
- `"model"`: AI model to use for conversion. Call `GET /models` for the live list.
  - Haiku-class (`rateLimitWeight` 1.0): `"haiku"`, `"nova-lite"`
  - Sonnet-class (`rateLimitWeight` 2.0): `"sonet"`, `"nova-pro"`
  - Opus-class (`rateLimitWeight` 4.0): `"opus"`
  - Default: `"sonet"` (if not specified, maintains backward compatibility)

**Success Response (202 Accepted):**

```json
{
    "jobId": "550e8400-e29b-41d4-a716-446655440000",
    "status": "pending"
}
```

**Error Response (400/429/500):**

```json
{
  "error": {
    "code": "ERROR_CODE",
    "message": "Error message",
    "details": {...}
  }
}
```

**Rate Limiting (Weighted):**

-   Budget: 10.0 points per IP address per minute
-   Haiku-class requests (`haiku`, `nova-lite`): 1.0 point each
-   Sonnet-class requests (`sonet`, `nova-pro`): 2.0 points each
-   Opus requests: 4.0 points each
-   Mixed requests: Consume budget proportionally (e.g., 4 haiku + 3 sonet = 10.0 points)
-   Returns `429 Too Many Requests` if budget exceeded
-   Response headers include `X-RateLimit-Limit` and `X-RateLimit-Remaining`

### GET /status/{jobId}

Check the status of a conversion job and retrieve the result when completed.

**Path Parameters:**

-   `jobId` (required): UUID of the job

**Success Response (200 OK):**

**Pending/Processing Status:**

```json
{
    "jobId": "550e8400-e29b-41d4-a716-446655440000",
    "status": "processing",
    "createdAt": "2024-01-15T10:30:00Z",
    "updatedAt": "2024-01-15T10:30:05Z",
    "completedAt": null
}
```

**Completed Status:**

```json
{
  "jobId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "createdAt": "2024-01-15T10:30:00Z",
  "updatedAt": "2024-01-15T10:32:15Z",
  "completedAt": "2024-01-15T10:32:15Z",
  "result": {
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
}
```

**Failed Status:**

```json
{
  "jobId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "failed",
  "createdAt": "2024-01-15T10:30:00Z",
  "updatedAt": "2024-01-15T10:30:10Z",
  "completedAt": "2024-01-15T10:30:10Z",
  "error": {
    "code": "ERROR_CODE",
    "message": "Error message",
    "details": {...}
  }
}
```

**Error Response (404 Not Found):**

```json
{
    "error": {
        "code": "JOB_NOT_FOUND",
        "message": "Job not found or expired",
        "details": null
    }
}
```

**Response Headers:**

-   `X-Poll-Interval`: Recommended polling interval in seconds (default: 3) for pending/processing jobs

## Async API Usage Examples

### Python Example with Polling

```python
import requests
import time
import uuid

# Submit conversion request
response = requests.post(
    "https://your-api-endpoint/convert",
    json={
        "url": "https://example.com/recipe",
        "id": "recipe-123",
        "language": "en"
    }
)

if response.status_code == 202:
    job_data = response.json()
    job_id = job_data["jobId"]
    print(f"Job submitted: {job_id}")

    # Poll for status
    poll_interval = int(response.headers.get("X-Poll-Interval", 3))

    while True:
        status_response = requests.get(
            f"https://your-api-endpoint/status/{job_id}"
        )

        if status_response.status_code == 200:
            job_status = status_response.json()
            status = job_status["status"]

            if status == "completed":
                recipe = job_status["result"]["recipe"]
                print("Conversion completed!")
                print(f"Recipe: {recipe['name']}")
                break
            elif status == "failed":
                error = job_status["error"]
                print(f"Conversion failed: {error['message']}")
                break
            else:
                print(f"Status: {status}, waiting {poll_interval}s...")
                time.sleep(poll_interval)
        elif status_response.status_code == 404:
            print("Job not found or expired")
            break
        else:
            print(f"Error checking status: {status_response.status_code}")
            break
else:
    print(f"Request failed: {response.status_code}")
    print(response.json())
```

### cURL Example

```bash
# Submit conversion request
JOB_ID=$(curl -X POST https://your-api-endpoint/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/recipe",
    "id": "recipe-123",
    "language": "en"
  }' | jq -r '.jobId')

echo "Job ID: $JOB_ID"

# Poll for status
while true; do
  STATUS=$(curl -s https://your-api-endpoint/status/$JOB_ID | jq -r '.status')

  if [ "$STATUS" = "completed" ]; then
    echo "Conversion completed!"
    curl -s https://your-api-endpoint/status/$JOB_ID | jq '.result.recipe'
    break
  elif [ "$STATUS" = "failed" ]; then
    echo "Conversion failed!"
    curl -s https://your-api-endpoint/status/$JOB_ID | jq '.error'
    break
  else
    echo "Status: $STATUS, polling again in 3s..."
    sleep 3
  fi
done
```

### Polling Best Practices

1. **Use the `X-Poll-Interval` header**: The API returns a recommended polling interval in the response headers. Use this value to avoid unnecessary requests.

2. **Exponential backoff**: For production applications, consider implementing exponential backoff:

    ```python
    poll_interval = 3
    max_interval = 30

    while True:
        # Check status
        if status == "pending" or status == "processing":
            time.sleep(poll_interval)
            poll_interval = min(poll_interval * 1.5, max_interval)
    ```

3. **Timeout handling**: Set a maximum polling duration (e.g., 5 minutes) to avoid infinite loops:

    ```python
    start_time = time.time()
    max_wait_time = 300  # 5 minutes

    while time.time() - start_time < max_wait_time:
        # Poll for status
    ```

4. **Job expiration**: Jobs expire after 24 hours. If a job is not found (404), it may have expired.

5. **Duplicate detection**: Submitting the same URL, ID, and language within 24 hours returns the existing job ID instead of creating a new job.

## Monitoring and Alerting

### Job Processing Failures

The API includes structured logging for all job lifecycle events. For production deployments, consider setting up CloudWatch alarms for:

1. **High failure rate**: Alert when job failure rate exceeds a threshold (e.g., >10% of jobs failing)

    - Metric: `JobStatus = "failed"` count
    - Threshold: Alert if failure rate > 10% over 5 minutes

2. **Processing timeouts**: Alert when jobs exceed expected processing time

    - Metric: Time between `createdAt` and `completedAt` for failed jobs
    - Threshold: Alert if average processing time > 4 minutes

3. **DynamoDB errors**: Alert on DynamoDB operation failures

    - Metric: DynamoDB `ClientError` exceptions
    - Threshold: Alert if error count > 5 in 1 minute

4. **Lambda errors**: Alert on processor Lambda function errors
    - Metric: Lambda function errors from CloudWatch Logs
    - Threshold: Alert if error count > 10 in 5 minutes

### CloudWatch Metrics

The following custom metrics can be extracted from CloudWatch Logs:

-   **Job creation rate**: Count of `Job created successfully` log entries
-   **Job completion rate**: Count of `Job marked as completed` log entries
-   **Job failure rate**: Count of `Job marked as failed` log entries
-   **Average processing time**: Time difference between `createdAt` and `completedAt`

### Log Queries

Example CloudWatch Insights queries:

**Failed jobs in the last hour:**

```
fields @timestamp, job_id, status, error
| filter status = "failed"
| stats count() by error.code
```

**Jobs taking longer than 2 minutes:**

```
fields @timestamp, job_id, createdAt, completedAt
| filter status = "completed"
| filter (completedAt - createdAt) > 120000
```

**DynamoDB errors:**

```
fields @timestamp, error_code, table_name
| filter error_code = "ResourceNotFoundException" or error_code = "ProvisionedThroughputExceededException"
```

### Job Cleanup

Jobs are automatically deleted after 24 hours via DynamoDB TTL (Time To Live). The TTL is set to 24 hours from job creation time. No manual cleanup is required.

## Error Codes

-   `INVALID_LANGUAGE`: Language not supported
-   `INVALID_REQUEST`: Invalid request format (including invalid model parameter)
-   `RATE_LIMIT_EXCEEDED`: Weighted rate limit budget exceeded
-   `URL_EXTRACTION_FAILED`: Failed to extract content from URL
-   `LLM_API_ERROR`: Claude API error
-   `VALIDATION_FAILED`: Recipe validation failed
-   `MAX_RETRIES_EXCEEDED`: Validation failed after 3 retries
