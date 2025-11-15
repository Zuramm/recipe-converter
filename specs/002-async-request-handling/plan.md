# Implementation Plan: Async Request Handling

**Branch**: `002-async-request-handling` | **Date**: 2025-01-27 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/002-async-request-handling/spec.md`

**Note**: This template is filled in by the `/speckit.plan` command. See `.specify/templates/commands/plan.md` for the execution workflow.

## Summary

An asynchronous request handling system for the Recipe Converter API that allows long-running conversions (up to 60 seconds) to complete without hitting AWS Lambda's 30-second timeout limit. The system accepts conversion requests, immediately returns a job ID, processes conversions asynchronously in the background, and provides status polling endpoints for clients to check job progress and retrieve results. Job data is persisted for 24 hours after completion.

## Technical Context

**Language/Version**: Python 3.11  
**Primary Dependencies**:
- Anthropic SDK (existing, for Claude API integration)
- Pydantic (existing, for type safety and validation)
- jsonschema (existing, for JSON schema validation)
- requests + beautifulsoup4 (existing, for URL content extraction)
- boto3 (for AWS DynamoDB integration and Lambda async invocation)

**Storage**: AWS DynamoDB - NoSQL database for job status and results persistence. Chosen for:
- Built-in TTL support (automatic 24-hour cleanup)
- Serverless, fully managed
- Free tier: 25GB storage, 25 RCU/WCU (sufficient for single-user scale)
- Sub-millisecond query latency
- Simple boto3 integration

**Testing**: pytest with pytest-asyncio (existing test infrastructure)  
**Target Platform**: AWS Lambda (serverless, existing infrastructure)  
**Project Type**: single (backend API service)  
**Performance Goals**:
- Job ID response within 5 seconds for 99% of requests (per SC-001)
- Status query response within 2 seconds for 95% of queries (per SC-007)
- Process conversions that exceed 30-second timeout without errors (per SC-002)

**Constraints**:
- Serverless function timeout: 30 seconds (Lambda limit)
- Budget: <$5/month (must include storage costs)
- Single-user scale: <100 recipes/day
- Job retention: 24 hours after completion
- Job timeout: 5 minutes maximum processing time
- Rate limiting: 10 requests per minute per IP

**Scale/Scope**:
- Single user, <100 recipes/day
- Two API endpoints: POST /convert (async) and GET /status/{jobId}
- Job storage: ~100 active jobs at any time, 24-hour retention
- No authentication or multi-tenancy required

## Constitution Check

_GATE: Must pass before Phase 0 research. Re-check after Phase 1 design._

Verify compliance with Recipe Converter API Constitution principles:

-   **Simplicity First**: ✅ **PASS** - DynamoDB chosen as simplest storage option (vs S3 with indexing layer or RDS). Lambda-to-Lambda async invocation is simplest async pattern (vs SQS/EventBridge). In-memory rate limiting for single-user scale. All solutions are the simplest that work.
-   **AI-Native Development**: ✅ **PASS** - Python/Pydantic/boto3 patterns are AI-friendly. Claude can assist with all implementation aspects. Well-documented AWS services.
-   **Fail Fast**: ✅ **PASS** - Can validate quickly with existing test infrastructure. Iteration plan: implement job submission → status polling → background processing. Each component can be tested independently.
-   **Observable**: ✅ **PASS** - Existing logging infrastructure (src/utils/logging.py) will be extended for job lifecycle events. All job state transitions logged with job IDs. DynamoDB operations logged for debugging.
-   **Type Safety**: ✅ **PASS** - Using Pydantic (Python equivalent of Zod) for all job models, request/response structures. Type hints throughout codebase. Job models defined in data-model.md with validation rules.
-   **Technical Constraints**: ✅ **PASS** - DynamoDB free tier (25GB, 25 RCU/WCU) sufficient for single-user scale. Estimated cost: $0/month (within free tier). Serverless only ✅. Single-user scale sufficient ✅. Budget <$5/month met.
-   **Decision Framework**: ✅ **PASS** - All 5 criteria met:
    1. Works for single-user testing? ✅ (DynamoDB + Lambda works perfectly)
    2. Understandable/debuggable alone? ✅ (boto3 is well-documented, standard patterns)
    3. Can Claude help build/modify? ✅ (yes, Python/boto3 is AI-friendly)
    4. Cost near zero? ✅ (DynamoDB free tier, $0 for single-user scale)
    5. Deploy in <10 minutes? ✅ (serverless framework handles deployment)
-   **Non-Goals**: ✅ **PASS** - No multi-tenancy, no HA, no complex retries (simple job timeout), no WebSocket updates (polling only), no authentication. All out-of-scope features avoided.

**Violations**: None. All principles met. Design is simplest solution that works, within budget, and maintains constitution compliance.

## Project Structure

### Documentation (this feature)

```text
specs/[###-feature]/
├── plan.md              # This file (/speckit.plan command output)
├── research.md          # Phase 0 output (/speckit.plan command)
├── data-model.md        # Phase 1 output (/speckit.plan command)
├── quickstart.md        # Phase 1 output (/speckit.plan command)
├── contracts/           # Phase 1 output (/speckit.plan command)
└── tasks.md             # Phase 2 output (/speckit.tasks command - NOT created by /speckit.plan)
```

### Source Code (repository root)

```text
src/
├── models/
│   ├── recipe.py          # Existing Recipe, Step, Ingredient models
│   ├── request.py         # Existing ConversionRequest
│   ├── response.py        # Existing ConversionResponse, ErrorResponse
│   ├── job.py             # NEW: Job, JobStatus, JobResult models
│   └── validation.py      # Existing ValidationError
├── services/
│   ├── converter.py       # Existing convert_recipe function (will be adapted)
│   ├── claude_client.py   # Existing Claude API client
│   ├── url_extractor.py  # Existing URL extraction
│   ├── validator.py       # Existing validation logic
│   ├── job_service.py     # NEW: Job CRUD operations, status management
│   └── job_processor.py   # NEW: Background job processing logic
├── api/
│   └── handler.py         # Existing convert handler (will add async endpoints)
└── utils/
    ├── config.py          # Existing configuration
    ├── errors.py          # Existing error creation helpers
    ├── logging.py         # Existing logging setup
    ├── schema.py          # Existing schema loading
    └── security.py        # Existing security utilities

tests/
├── fixtures/
│   └── sample_recipes.json  # Existing test fixtures
├── integration/
│   └── test_api.py        # Existing API tests (will add async tests)
└── unit/
    ├── test_converter.py  # Existing converter tests
    ├── test_url_extractor.py  # Existing URL extractor tests
    ├── test_validator.py  # Existing validator tests
    └── test_job_service.py  # NEW: Job service unit tests
```

**Structure Decision**: Single project structure (Option 1) - matches existing codebase layout. New files will be added to existing directories:
- `src/models/job.py` for job-related models
- `src/services/job_service.py` for job persistence operations
- `src/services/job_processor.py` for async job processing
- `tests/unit/test_job_service.py` for job service tests

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation                  | Why Needed         | Simpler Alternative Rejected Because |
| -------------------------- | ------------------ | ------------------------------------ |
| [e.g., 4th project]        | [current need]     | [why 3 projects insufficient]        |
| [e.g., Repository pattern] | [specific problem] | [why direct DB access insufficient]  |
