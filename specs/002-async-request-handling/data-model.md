# Data Model: Async Request Handling

**Date**: 2025-01-27  
**Feature**: Async Request Handling

## Overview

The async request handling system introduces persistent job storage to track conversion requests that may exceed Lambda's 30-second timeout. Jobs are stored in AWS DynamoDB with automatic TTL-based cleanup after 24 hours. The system maintains job state, results, and metadata to support status polling and result retrieval.

## Entities

### ConversionJob

Represents an asynchronous conversion request with status tracking and result storage.

**Fields**:
- `jobId` (string, required, primary key): Unique identifier for the job (UUID v4)
- `status` (enum, required): Current status of the job - one of: "pending", "processing", "completed", "failed"
- `createdAt` (ISO 8601 timestamp, required): When the job was created
- `updatedAt` (ISO 8601 timestamp, required): Last time the job was updated
- `completedAt` (ISO 8601 timestamp, optional): When the job completed (success or failure)
- `request` (object, required): Original conversion request parameters
  - `url` (string, required): Recipe URL to convert
  - `id` (string, required): Recipe identifier
  - `language` (string, required): Target language code
- `result` (object, optional): Conversion result (only present when status="completed")
  - `recipe` (Recipe object, required): Converted recipe JSON matching recipe schema
- `error` (object, optional): Error information (only present when status="failed")
  - `code` (string, required): Error code (e.g., "VALIDATION_FAILED", "TIMEOUT", "LLM_API_ERROR")
  - `message` (string, required): Human-readable error message
  - `details` (object, optional): Additional error details
- `ttl` (number, required): DynamoDB TTL attribute - Unix timestamp for automatic deletion (createdAt + 24 hours)

**Validation Rules**:
- `jobId` must be a valid UUID v4
- `status` must be one of the allowed values
- `createdAt` must be a valid ISO 8601 timestamp
- `updatedAt` must be >= `createdAt`
- `completedAt` must be >= `createdAt` (if present)
- `request.url` must be a valid URL
- `request.id` must match recipe ID validation rules (alphanumeric, max 200 chars)
- `request.language` must be a supported language code
- `result.recipe` must match Recipe schema (if status="completed")
- `error.code` must be a valid error code (if status="failed")
- `ttl` must be a Unix timestamp (seconds since epoch)

**State Transitions**:
1. **pending** → **processing**: When processor Lambda starts executing conversion
2. **processing** → **completed**: When conversion succeeds and recipe is validated
3. **processing** → **failed**: When conversion fails (validation error, API error, timeout)
4. **pending** → **failed**: If job is stuck in pending for >5 minutes (timeout)

**DynamoDB Schema**:
- **Table Name**: `recipe-converter-jobs`
- **Primary Key**: `jobId` (String, Partition Key)
- **Global Secondary Index (GSI)**: `url-id-language-index`
  - Partition Key: `url` (String)
  - Sort Key: `id-language` (String, composite of `request.id` and `request.language`)
  - Projection: ALL (includes all attributes)
- **TTL Attribute**: `ttl` (Number, Unix timestamp)

**Index Usage**:
- Primary key (`jobId`): Status queries by job ID (GET /status/{jobId})
- GSI (`url-id-language-index`): Duplicate detection on job submission (query by url, id, language)

---

### JobStatus

Enumeration of possible job states.

**Values**:
- `pending`: Job created but not yet started processing
- `processing`: Conversion is currently in progress
- `completed`: Conversion finished successfully, result available
- `failed`: Conversion failed, error information available

**Validation Rules**:
- Status must be one of the four allowed values
- Status transitions must follow the state machine defined above

---

### JobResult

Contains the successful conversion result when a job completes.

**Fields**:
- `recipe` (Recipe object, required): Complete recipe JSON matching the recipe schema

**Validation Rules**:
- `recipe` must pass all Recipe schema validation
- `recipe` must pass step tree structure validation
- `recipe` must pass index validation

**Relationships**:
- Belongs to ConversionJob (when status="completed")

---

### JobError

Contains error information when a job fails.

**Fields**:
- `code` (string, required): Error code identifying the failure type
  - `VALIDATION_FAILED`: Recipe validation failed after max retries
  - `TIMEOUT`: Job exceeded 5-minute processing timeout
  - `LLM_API_ERROR`: Claude API call failed
  - `URL_EXTRACTION_FAILED`: Failed to extract recipe content from URL
  - `INVALID_REQUEST`: Request validation failed
  - `INTERNAL_ERROR`: Unexpected system error
- `message` (string, required): Human-readable error message
- `details` (object, optional): Additional error context
  - `validation_errors` (array, optional): List of validation errors (if code="VALIDATION_FAILED")
  - `attempts` (number, optional): Number of conversion attempts made
  - `original_error` (string, optional): Original error message from underlying service

**Validation Rules**:
- `code` must be one of the defined error codes
- `message` must not be empty
- `details` structure depends on error code

**Relationships**:
- Belongs to ConversionJob (when status="failed")

---

## Relationships

```
ConversionJob
├── has one JobStatus (enum)
├── has one JobResult (optional, when completed)
├── has one JobError (optional, when failed)
└── contains one ConversionRequest (embedded)
```

## Data Persistence

### DynamoDB Table: `recipe-converter-jobs`

**Configuration**:
- **Billing Mode**: On-demand (pay-per-use, no capacity planning needed)
- **TTL**: Enabled on `ttl` attribute (automatic cleanup after 24 hours)
- **Encryption**: At-rest encryption enabled (AWS managed keys)

**Access Patterns**:
1. **Get by jobId**: Query primary key (`jobId`)
2. **Find duplicates**: Query GSI by (`url`, `id-language`) composite key
3. **Automatic cleanup**: DynamoDB TTL deletes records when `ttl` timestamp passes

**Estimated Storage** (single-user, <100 recipes/day):
- Average job record: ~5KB (including recipe JSON)
- 3,000 jobs/month × 5KB = 15MB/month
- Well within DynamoDB free tier (25GB)

## State Management

### Job Lifecycle

```
1. CREATE: POST /convert
   → Create job with status="pending", ttl=createdAt+24h
   → Return jobId immediately
   → Invoke processor Lambda asynchronously

2. START: Processor Lambda begins
   → Update status="processing", updatedAt=now
   → Execute convert_recipe() function

3. SUCCESS: Conversion completes
   → Update status="completed", completedAt=now
   → Store result.recipe
   → updatedAt=now

4. FAILURE: Conversion fails
   → Update status="failed", completedAt=now
   → Store error.code, error.message, error.details
   → updatedAt=now

5. TIMEOUT: Job stuck >5 minutes
   → Processor checks createdAt on start
   → If timeout detected: Update status="failed"
   → Store error.code="TIMEOUT", error.message

6. CLEANUP: After 24 hours
   → DynamoDB TTL automatically deletes job
   → Status queries return "not found"
```

### Duplicate Detection

When a new conversion request is submitted:
1. Query GSI `url-id-language-index` with (`url`, `id-language`)
2. Filter results:
   - Status in ("pending", "processing"): Return existing jobId
   - Status="completed" AND completedAt > 24h ago: Return existing jobId
   - Status="completed" AND completedAt <= 24h ago: Create new job (old job expired)
   - Status="failed": Create new job (allow retry)
3. If no match: Create new job with unique jobId

## Validation Rules Summary

### Job Creation
- Request URL must be valid and accessible
- Request ID must match recipe ID format (alphanumeric, max 200 chars)
- Request language must be supported
- JobId must be unique (UUID v4)

### Job Updates
- Status transitions must follow state machine
- updatedAt must always increase
- completedAt must be >= createdAt
- Result must be valid Recipe when status="completed"
- Error must be present when status="failed"

### Job Queries
- JobId must be valid UUID format
- Expired jobs (ttl < now) are automatically deleted by DynamoDB
- Non-existent jobs return "not found" error

