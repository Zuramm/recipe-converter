# Research: Async Request Handling

**Date**: 2025-01-27  
**Feature**: Async Request Handling  
**Purpose**: Resolve NEEDS CLARIFICATION items from Technical Context

## Storage Solution

### Decision: AWS DynamoDB

**Rationale**:
- **Structured data**: Job records with status, timestamps, and results fit DynamoDB's key-value/document model perfectly
- **TTL support**: Built-in Time-To-Live feature can automatically delete jobs after 24 hours (per FR-015), eliminating need for cleanup Lambda
- **Serverless**: Fully managed, no infrastructure to maintain, scales automatically
- **Cost**: Free tier includes 25GB storage and 25 RCU/WCU (Read/Write Capacity Units) per month
- **Query patterns**: Need to query by job ID (primary key) and check for duplicate jobs by URL+ID+language (can use GSI)
- **Low latency**: Sub-millisecond response times for status queries (meets SC-007: <2s for 95% of queries)
- **Simple integration**: boto3 is well-documented and AI-friendly for code generation

**Cost Analysis** (single-user, <100 recipes/day):
- **Free tier**: 25GB storage, 25 RCU/WCU per month
- **Estimated usage**: 
  - ~100 jobs/day × 30 days = 3,000 jobs/month
  - Average job record: ~5KB (status + metadata + recipe JSON)
  - Storage: 3,000 × 5KB = 15MB/month (well within 25GB free tier)
  - Write operations: 3,000 job creations + 3,000 status updates = 6,000 writes/month
  - Read operations: ~10 polls per job × 3,000 jobs = 30,000 reads/month
  - **Total cost**: $0 (within free tier limits for single-user scale)
- **Beyond free tier**: $0.25 per million write units, $0.25 per million read units (would need 10,000+ users to exceed free tier)

**Alternatives Considered**:

1. **AWS S3**:
   - ❌ Rejected: Object storage is overkill for small JSON documents
   - ❌ Would require additional indexing layer (DynamoDB or separate index) to query by job ID
   - ❌ No built-in TTL, would need separate cleanup process
   - ❌ More complex code (upload/download objects vs. simple put/get)
   - ✅ Lower storage cost ($0.023/GB vs DynamoDB $0.25/GB), but complexity not worth it

2. **AWS RDS (PostgreSQL/MySQL)**:
   - ❌ Rejected: Overkill for single-user scale, requires VPC configuration
   - ❌ Higher cost: Minimum $15-20/month for db.t3.micro instance
   - ❌ More complex: Connection pooling, VPC setup, not truly serverless
   - ❌ Violates budget constraint (<$5/month)

3. **In-memory storage (Redis/ElastiCache)**:
   - ❌ Rejected: Not persistent, data lost on Lambda cold start
   - ❌ Requires VPC configuration, adds complexity
   - ❌ Minimum cost: ~$15/month for ElastiCache
   - ❌ Violates budget constraint

4. **File-based storage (EFS)**:
   - ❌ Rejected: Requires VPC, not suitable for serverless
   - ❌ No query capabilities, would need separate indexing
   - ❌ More complex than DynamoDB

## Async Processing Pattern

### Decision: Lambda-to-Lambda Async Invocation

**Rationale**:
- **Simplicity**: Use boto3 `lambda_client.invoke()` with `InvocationType='Event'` for fire-and-forget
- **No additional services**: No SQS, EventBridge, or other infrastructure needed
- **Automatic retries**: AWS Lambda handles retries for async invocations (up to 2 retries on failure)
- **Cost**: No additional cost beyond Lambda execution time
- **Error handling**: Failed invocations are automatically retried, and can be monitored via CloudWatch
- **Constitution compliance**: Simplest solution that works, no over-engineering

**Implementation Pattern**:
1. **Submit endpoint** (`POST /convert`): 
   - Validate request
   - Create job record in DynamoDB with status="pending"
   - Return job ID immediately (<5 seconds)
   - Asynchronously invoke processor Lambda function
   
2. **Processor Lambda** (separate function):
   - Load job from DynamoDB
   - Update status to "processing"
   - Execute existing `convert_recipe()` function
   - On success: Update job with status="completed" and recipe result
   - On failure: Update job with status="failed" and error details
   - Can run up to 15 minutes (Lambda max timeout), sufficient for 60s conversions

3. **Status endpoint** (`GET /status/{jobId}`):
   - Query DynamoDB by job ID
   - Return current status and result/error if available

**Alternatives Considered**:

1. **AWS SQS + Lambda trigger**:
   - ❌ Rejected: Adds unnecessary complexity (queue management, DLQ setup)
   - ❌ Additional service to configure and monitor
   - ❌ Overkill for single-user scale (<100 jobs/day)
   - ❌ Violates Simplicity First principle

2. **AWS EventBridge**:
   - ❌ Rejected: More complex than direct Lambda invocation
   - ❌ Additional service, adds latency
   - ❌ Not needed for simple fire-and-forget pattern

3. **Step Functions**:
   - ❌ Rejected: Over-engineered for simple async job processing
   - ❌ Additional cost and complexity
   - ❌ Not needed for linear workflow (submit → process → complete)

## Rate Limiting Implementation

### Decision: In-Memory Rate Limiting with DynamoDB Fallback

**Rationale**:
- **Primary**: Simple in-memory dictionary keyed by IP address with timestamp tracking
- **Fallback**: For distributed scenarios (multiple Lambda instances), use DynamoDB with TTL for rate limit tracking
- **Simplicity**: In-memory is sufficient for single-user scale (one Lambda instance typically handles all requests)
- **Cost**: $0 (in-memory) or minimal DynamoDB usage if needed
- **Performance**: Sub-millisecond checks for in-memory, <10ms for DynamoDB

**Implementation**:
- Track requests per IP in memory: `{ip: [timestamp1, timestamp2, ...]}`
- Clean up timestamps older than 1 minute
- If rate limit exceeded (10 requests in 1 minute), return 429 error
- For distributed rate limiting (if needed): Use DynamoDB table with IP as key, TTL of 1 minute

**Alternatives Considered**:

1. **AWS API Gateway rate limiting**:
   - ❌ Rejected: Requires API Gateway (currently using HTTP API, not REST API)
   - ❌ More complex configuration
   - ❌ Additional cost for usage plans

2. **AWS WAF**:
   - ❌ Rejected: Overkill for single-user application
   - ❌ Additional cost and complexity
   - ❌ Not needed for simple rate limiting

3. **DynamoDB-only rate limiting**:
   - ⚠️ Considered but rejected: In-memory is simpler for single-user scale
   - ✅ Will use as fallback if distributed rate limiting needed

## Job Timeout Handling

### Decision: DynamoDB TTL + Periodic Cleanup Check

**Rationale**:
- **Primary mechanism**: DynamoDB TTL automatically deletes jobs after 24 hours (per FR-015)
- **Timeout detection**: When processor Lambda starts, check job creation time
- **If job > 5 minutes old and still "processing"**: Mark as failed with timeout error (per FR-016)
- **Simple**: No additional services needed, uses existing DynamoDB TTL feature

**Implementation**:
- Set DynamoDB TTL attribute to `created_at + 24 hours` for automatic cleanup
- Processor Lambda checks `created_at` timestamp on start
- If `current_time - created_at > 5 minutes` and status is "processing": Mark as failed
- This handles stuck jobs that never complete

**Alternatives Considered**:

1. **CloudWatch Events/EventBridge scheduled rule**:
   - ❌ Rejected: Adds complexity (scheduled Lambda for cleanup)
   - ❌ Additional cost for scheduled invocations
   - ❌ DynamoDB TTL is simpler and free

2. **Separate timeout monitoring Lambda**:
   - ❌ Rejected: Over-engineered, adds complexity
   - ❌ Additional cost and monitoring overhead
   - ❌ Check on processor start is sufficient

## Duplicate Job Detection

### Decision: DynamoDB Global Secondary Index (GSI) on URL+ID+Language

**Rationale**:
- **Query pattern**: Need to find existing jobs by (url, id, language) combination
- **GSI**: Create GSI with composite key (url, id, language) as partition key, job_id as sort key
- **Efficiency**: Single query to find matching jobs, filter by status and retention period
- **Cost**: Minimal (one query per job submission), within free tier
- **Simplicity**: Standard DynamoDB pattern, well-documented

**Implementation**:
- GSI: `(url, id, language)` → `job_id`
- On job submission: Query GSI for matching (url, id, language)
- Filter results: Status in ("pending", "processing") OR (status="completed" AND completed_at > 24h ago)
- If match found: Return existing job_id
- If no match: Create new job

**Alternatives Considered**:

1. **Scan entire table**:
   - ❌ Rejected: Inefficient, expensive, doesn't scale
   - ❌ Would exceed free tier quickly

2. **Separate lookup table**:
   - ❌ Rejected: Adds complexity (two tables to maintain)
   - ❌ GSI is simpler and more efficient

## Summary

All NEEDS CLARIFICATION items resolved:

1. ✅ **Storage**: AWS DynamoDB - simplest, cost-effective, fits use case perfectly
2. ✅ **Async Pattern**: Lambda-to-Lambda async invocation - simplest approach, no additional services
3. ✅ **Rate Limiting**: In-memory with DynamoDB fallback - simple for single-user scale
4. ✅ **Job Timeout**: DynamoDB TTL + processor check - leverages built-in features
5. ✅ **Duplicate Detection**: DynamoDB GSI - standard pattern, efficient queries
6. ✅ **Cost**: All solutions within free tier for single-user scale (<$5/month budget met)

**Constitution Compliance**:
- ✅ Simplicity First: Chosen simplest solutions (DynamoDB, direct Lambda invocation)
- ✅ Budget: All solutions within free tier, $0 cost for single-user scale
- ✅ Serverless: All components are serverless (Lambda + DynamoDB)
- ✅ AI-Native: boto3 and DynamoDB patterns are well-documented and AI-friendly

