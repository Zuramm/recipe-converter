# Quickstart: Async Request Handling

**Feature**: Async Request Handling  
**Date**: 2025-01-27

## Overview

The async request handling system allows recipe conversions to complete even when they exceed AWS Lambda's 30-second timeout limit. Instead of waiting for the conversion to finish, clients submit a job and poll for status.

## Key Concepts

1. **Job Submission**: POST `/convert` returns a job ID immediately (<5 seconds)
2. **Status Polling**: GET `/status/{jobId}` checks job progress and retrieves results
3. **Background Processing**: Conversions run asynchronously, can take up to 60 seconds
4. **Automatic Cleanup**: Jobs are deleted 24 hours after completion

## API Endpoints

### 1. Submit Conversion Job

**Endpoint**: `POST /convert`

**Request**:
```json
{
  "url": "https://example.com/recipes/chocolate-cake",
  "id": "recipe-123",
  "language": "en"
}
```

**Response** (200 OK):
```json
{
  "jobId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "message": "Job submitted successfully. Poll /status/{jobId} to check progress."
}
```

**Response Headers**:
- `X-Poll-Interval: 3` (recommended polling interval in seconds)

**Error Responses**:
- `400`: Invalid request (missing fields, invalid format)
- `429`: Rate limit exceeded (more than 10 requests per minute per IP)
- `500`: Internal server error

### 2. Check Job Status

**Endpoint**: `GET /status/{jobId}`

**Response - Pending** (200 OK):
```json
{
  "jobId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "pending",
  "createdAt": "2025-01-27T10:00:00Z",
  "updatedAt": "2025-01-27T10:00:00Z"
}
```

**Response - Processing** (200 OK):
```json
{
  "jobId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "processing",
  "createdAt": "2025-01-27T10:00:00Z",
  "updatedAt": "2025-01-27T10:00:05Z"
}
```

**Response - Completed** (200 OK):
```json
{
  "jobId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "completed",
  "createdAt": "2025-01-27T10:00:00Z",
  "updatedAt": "2025-01-27T10:01:30Z",
  "completedAt": "2025-01-27T10:01:30Z",
  "result": {
    "recipe": {
      "id": "recipe-123",
      "name": "Chocolate Cake",
      "description": "A delicious chocolate cake recipe",
      "preparationDuration": "PT15M",
      "cookingDuration": "PT45M",
      "sourceUrl": "https://example.com/recipes/chocolate-cake",
      "ingredients": [
        {
          "name": "flour",
          "amount": {
            "value": 200,
            "unit": "Gram"
          }
        }
      ],
      "steps": [
        {
          "title": "Mix",
          "note": "until smooth",
          "ingredients": [
            {
              "name": "flour",
              "amount": {
                "value": 200,
                "unit": "Gram"
              }
            }
          ],
          "utensils": ["bowl", "whisk"],
          "requires": []
        }
      ]
    }
  }
}
```

**Response - Failed** (200 OK):
```json
{
  "jobId": "550e8400-e29b-41d4-a716-446655440000",
  "status": "failed",
  "createdAt": "2025-01-27T10:00:00Z",
  "updatedAt": "2025-01-27T10:01:30Z",
  "completedAt": "2025-01-27T10:01:30Z",
  "error": {
    "code": "VALIDATION_FAILED",
    "message": "Recipe validation failed after 3 retry attempts",
    "details": {
      "attempts": 4,
      "validation_errors": [
        {
          "type": "CYCLE_DETECTED",
          "message": "Dependency graph contains a cycle"
        }
      ]
    }
  }
}
```

**Error Responses**:
- `400`: Invalid job ID format
- `404`: Job not found (expired or invalid job ID)
- `500`: Internal server error

## Usage Examples

### Python Example

```python
import requests
import time
import uuid

# Base URL
BASE_URL = "https://api.example.com"

# Submit conversion job
def submit_conversion(url, recipe_id, language):
    response = requests.post(
        f"{BASE_URL}/convert",
        json={
            "url": url,
            "id": recipe_id,
            "language": language
        }
    )
    response.raise_for_status()
    return response.json()

# Poll for job status
def poll_job_status(job_id, max_wait=120, poll_interval=3):
    start_time = time.time()
    
    while time.time() - start_time < max_wait:
        response = requests.get(f"{BASE_URL}/status/{job_id}")
        response.raise_for_status()
        
        data = response.json()
        status = data["status"]
        
        if status == "completed":
            return data["result"]["recipe"]
        elif status == "failed":
            raise Exception(f"Job failed: {data['error']['message']}")
        elif status in ["pending", "processing"]:
            # Use recommended poll interval from header, or default
            interval = int(response.headers.get("X-Poll-Interval", poll_interval))
            time.sleep(interval)
        else:
            raise Exception(f"Unknown status: {status}")
    
    raise TimeoutError(f"Job {job_id} did not complete within {max_wait} seconds")

# Complete workflow
def convert_recipe_async(url, recipe_id, language):
    # Submit job
    job_response = submit_conversion(url, recipe_id, language)
    job_id = job_response["jobId"]
    
    print(f"Job submitted: {job_id}")
    print(f"Status: {job_response['status']}")
    
    # Poll for completion
    recipe = poll_job_status(job_id)
    print(f"Conversion completed!")
    return recipe

# Example usage
recipe = convert_recipe_async(
    url="https://example.com/recipes/chocolate-cake",
    recipe_id="recipe-123",
    language="en"
)
print(recipe)
```

### cURL Examples

**Submit job**:
```bash
curl -X POST https://api.example.com/convert \
  -H "Content-Type: application/json" \
  -d '{
    "url": "https://example.com/recipes/chocolate-cake",
    "id": "recipe-123",
    "language": "en"
  }'
```

**Check status**:
```bash
curl https://api.example.com/status/550e8400-e29b-41d4-a716-446655440000
```

**Poll until complete** (bash script):
```bash
#!/bin/bash
JOB_ID="550e8400-e29b-41d4-a716-446655440000"
BASE_URL="https://api.example.com"

while true; do
  RESPONSE=$(curl -s "$BASE_URL/status/$JOB_ID")
  STATUS=$(echo $RESPONSE | jq -r '.status')
  
  if [ "$STATUS" == "completed" ]; then
    echo "Job completed!"
    echo $RESPONSE | jq '.result.recipe'
    break
  elif [ "$STATUS" == "failed" ]; then
    echo "Job failed!"
    echo $RESPONSE | jq '.error'
    exit 1
  else
    echo "Status: $STATUS, waiting..."
    sleep 3
  fi
done
```

## Job Status Values

- **pending**: Job created but not yet started processing
- **processing**: Conversion is currently in progress
- **completed**: Conversion finished successfully, result available
- **failed**: Conversion failed, error information available

## Error Codes

- `INVALID_LANGUAGE`: Unsupported language code
- `INVALID_REQUEST`: Invalid request format or missing required fields
- `URL_EXTRACTION_FAILED`: Failed to extract recipe content from URL
- `VALIDATION_FAILED`: Recipe validation failed after max retries
- `TIMEOUT`: Job exceeded 5-minute processing timeout
- `LLM_API_ERROR`: Claude API call failed
- `RATE_LIMIT_EXCEEDED`: Too many requests (more than 10 per minute per IP)
- `JOB_NOT_FOUND`: Job ID not found or expired (deleted after 24 hours)
- `INTERNAL_ERROR`: Unexpected system error

## Best Practices

1. **Polling Interval**: Use the `X-Poll-Interval` header value (typically 2-5 seconds) to avoid over-polling
2. **Timeout Handling**: Set a maximum wait time (e.g., 120 seconds) for job completion
3. **Error Handling**: Always check the `status` field and handle `failed` status appropriately
4. **Duplicate Jobs**: If you submit the same URL+ID+language combination, you'll receive the existing job ID (no duplicate processing)
5. **Job Expiration**: Jobs are automatically deleted 24 hours after completion. Store results if needed for longer retention.

## Rate Limiting

- **Limit**: 10 requests per minute per IP address
- **Response**: `429 Too Many Requests` with error details
- **Retry**: Wait for the `retryAfter` period (in seconds) before retrying

## Timeouts

- **Job Submission**: Must return job ID within 5 seconds (per SC-001)
- **Status Queries**: Must respond within 2 seconds for 95% of queries (per SC-007)
- **Job Processing**: Maximum 5 minutes processing time before automatic failure (per FR-016)
- **Job Retention**: 24 hours after completion, then automatic deletion (per FR-015)

## Migration from Synchronous API

If you're migrating from the synchronous `/convert` endpoint:

1. **Change endpoint**: Use `POST /convert` (same endpoint, but now returns job ID)
2. **Add polling**: Implement status polling with `GET /status/{jobId}`
3. **Handle async**: Your code now needs to handle async responses instead of waiting for completion
4. **Error handling**: Check job status for failures instead of HTTP error codes

The conversion logic and validation remain the same - only the request/response pattern changes.

