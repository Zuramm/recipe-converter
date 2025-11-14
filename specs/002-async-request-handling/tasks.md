# Tasks: Async Request Handling

**Feature**: Async Request Handling  
**Branch**: `002-async-request-handling`  
**Date**: 2025-01-27  
**Spec**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md)

## Overview

This document contains actionable, dependency-ordered tasks for implementing asynchronous request handling in the Recipe Converter API. Tasks are organized by phase, with each user story (P1) getting its own phase to enable independent implementation and testing.

**Total Tasks**: 52  
**User Stories**: 4 (all P1)  
**MVP Scope**: Phase 1 + Phase 2 + Phase 3 (24 tasks) - Submit Conversion Request with job creation

## Implementation Strategy

**MVP First**: Start with User Story 1 (Submit Conversion Request) to establish the async job submission pattern. This enables immediate testing of the core async workflow.

**Incremental Delivery**: Each user story phase is independently testable:

-   Phase 3 (US1): Job submission with immediate job ID return
-   Phase 4 (US2): Status polling endpoint
-   Phase 5 (US3): Result retrieval (extends US2)
-   Phase 6 (US4): Background processing to complete the async workflow

**Parallel Opportunities**: Tasks marked with `[P]` can be executed in parallel within the same phase, as they work on different files with no dependencies.

## Dependencies

### User Story Completion Order

All user stories are P1 priority and can be implemented in sequence:

1. **User Story 1** (Submit Conversion Request) → **BLOCKS** → User Story 2, 3, 4
2. **User Story 2** (Check Status) → **BLOCKS** → User Story 3
3. **User Story 3** (Retrieve Results) → **DEPENDS ON** → User Story 2
4. **User Story 4** (Long-Running Conversions) → **DEPENDS ON** → User Story 1

**Recommended Order**: US1 → US2 → US3 → US4 (sequential implementation recommended for MVP)

### Parallel Execution Examples

**Within Phase 3 (US1)**:

-   T015 [P] [US1] (JobSubmissionResponse model) + T016 [P] [US1] (create_job_or_return_existing function) + T018 [P] [US1] (Rate limit error handling) can run in parallel (different files, no dependencies)

## Phase 1: Setup

**Goal**: Initialize project dependencies and infrastructure for async job handling.

### Tasks

-   [x] T001 Install boto3 dependency in requirements.txt
-   [x] T002 Create DynamoDB table configuration in serverless.yml for recipe-converter-jobs table
-   [x] T003 Add DynamoDB table name to environment variables in serverless.yml
-   [x] T004 Update serverless.yml to include IAM permissions for DynamoDB operations (GetItem, PutItem, UpdateItem, Query)
-   [x] T005 Create src/utils/dynamodb.py with DynamoDB client initialization helper

## Phase 2: Foundational

**Goal**: Implement core job models and data persistence layer that all user stories depend on.

### Tasks

-   [x] T006 Create src/models/job.py with JobStatus enum (pending, processing, completed, failed)
-   [x] T007 Create src/models/job.py with JobError model (code, message, details fields)
-   [x] T008 Create src/models/job.py with JobResult model (recipe field)
-   [x] T009 Create src/models/job.py with ConversionJob model (jobId, status, createdAt, updatedAt, completedAt, request, result, error, ttl fields)
-   [x] T010 Create src/services/job_service.py with create_job function to persist job to DynamoDB
-   [x] T011 Create src/services/job_service.py with get_job function to retrieve job by jobId from DynamoDB
-   [x] T012 Create src/services/job_service.py with update_job_status function to update job status and timestamps
-   [x] T013 Create src/services/job_service.py with find_duplicate_job function to query GSI by url+id+language
-   [x] T014 Create src/utils/rate_limiter.py with in-memory rate limiting implementation (10 requests per minute per IP)

## Phase 3: User Story 1 - Submit Recipe Conversion Request

**Goal**: Implement POST /convert endpoint that accepts conversion requests and immediately returns a job ID without waiting for conversion to complete. Supports duplicate detection and rate limiting.

**Independent Test**: Send POST request with valid recipe URL, ID, and language. Receive job ID response within 5 seconds, regardless of actual conversion duration. Verify duplicate requests return existing job ID.

### Tasks

-   [ ] T015 [P] [US1] Create JobSubmissionResponse model in src/models/response.py
-   [ ] T016 [P] [US1] Implement create_job_or_return_existing function in src/services/job_service.py with duplicate detection logic
-   [ ] T017 [US1] Integrate rate limiter into src/api/handler.py convert function to check rate limits before processing
-   [ ] T018 [P] [US1] Add rate limit error response handling in src/api/handler.py (429 status code with RATE_LIMIT_EXCEEDED error)
-   [ ] T019 [US1] Modify src/api/handler.py convert function to create job with status="pending" instead of calling convert_recipe directly
-   [ ] T020 [US1] Update src/api/handler.py convert function to return JobSubmissionResponse with jobId, status, and message
-   [ ] T021 [US1] Add X-Poll-Interval header (value: 3) to job submission response in src/api/handler.py
-   [ ] T022 [US1] Add async Lambda invocation logic in src/api/handler.py to invoke processor Lambda after job creation
-   [ ] T023 [US1] Update error handling in src/api/handler.py to return appropriate status codes (400 for invalid request, 429 for rate limit, 500 for internal errors)
-   [ ] T024 [US1] Add logging for job creation events in src/api/handler.py with jobId, status, and request details

## Phase 4: User Story 2 - Check Conversion Status

**Goal**: Implement GET /status/{jobId} endpoint that returns current job status (pending, processing, completed, failed) with appropriate data based on status.

**Independent Test**: Submit conversion request, obtain job ID, then poll status endpoint to observe status transitions from pending → processing → completed/failed.

### Tasks

-   [ ] T025 [US2] Create JobStatusResponse model in src/models/response.py with jobId, status, createdAt, updatedAt, completedAt, result, error fields
-   [ ] T026 [US2] Create new Lambda handler function get_job_status in src/api/handler.py for GET /status/{jobId} endpoint
-   [ ] T027 [US2] Implement jobId validation (UUID format) in src/api/handler.py get_job_status function
-   [ ] T028 [US2] Implement job retrieval by jobId in src/api/handler.py get_job_status function using job_service.get_job
-   [ ] T029 [US2] Add job not found error handling (404 status) in src/api/handler.py get_job_status function for expired or invalid job IDs
-   [ ] T030 [US2] Format JobStatusResponse with appropriate fields based on job status in src/api/handler.py get_job_status function
-   [ ] T031 [US2] Add X-Poll-Interval header (value: 3) to status response for pending/processing status in src/api/handler.py
-   [ ] T032 [US2] Add logging for status query events in src/api/handler.py with jobId and status
-   [ ] T033 [US2] Update serverless.yml to add GET /status/{jobId} route for get_job_status handler

## Phase 5: User Story 3 - Retrieve Completed Conversion Result

**Goal**: Ensure completed conversion results are properly returned when querying status for completed jobs. Results must include complete validated recipe JSON matching the schema.

**Independent Test**: Submit conversion, wait for completion status, then retrieve result to verify it contains valid recipe data matching expected schema.

### Tasks

-   [ ] T034 [US3] Verify JobStatusResponse.result.recipe is populated when status="completed" in src/api/handler.py get_job_status function
-   [ ] T035 [US3] Add validation that result.recipe matches Recipe schema when status="completed" in src/services/job_service.py
-   [ ] T036 [US3] Add test case in tests/integration/test_api.py to verify completed job returns recipe in result field

## Phase 6: User Story 4 - Handle Long-Running Conversions

**Goal**: Implement background processor Lambda that executes conversions asynchronously, updating job status as processing progresses. Handles conversions that exceed 30-second timeout without errors.

**Independent Test**: Submit conversion request that takes longer than 30 seconds. Verify initial request returns job ID within 5 seconds, and conversion eventually completes successfully when polling status.

### Tasks

-   [ ] T037 [US4] Create src/services/job_processor.py with process_job function that loads job, updates status to processing, calls convert_recipe, and updates job with result or error
-   [ ] T038 [US4] Create new Lambda handler function process_job_handler in src/api/handler.py for processor Lambda
-   [ ] T039 [US4] Implement timeout detection in src/services/job_processor.py process_job function (check if job created >5 minutes ago, mark as failed if so)
-   [ ] T040 [US4] Add error handling in src/services/job_processor.py to catch conversion errors and update job status to failed with error details
-   [ ] T041 [US4] Update job status transitions (pending → processing → completed/failed) in src/services/job_processor.py with proper timestamp updates
-   [ ] T042 [US4] Add logging for job processing lifecycle events in src/services/job_processor.py (start, progress, completion, failure)
-   [ ] T043 [US4] Update serverless.yml to add processor Lambda function with 15-minute timeout (sufficient for 60s conversions)
-   [ ] T044 [US4] Configure processor Lambda IAM permissions in serverless.yml for DynamoDB GetItem, UpdateItem operations

## Phase 7: Polish & Cross-Cutting Concerns

**Goal**: Add error handling, logging improvements, documentation, and ensure all edge cases are covered.

### Tasks

-   [ ] T045 Add comprehensive error handling for DynamoDB operations in src/services/job_service.py (handle ConditionalCheckFailedException, ResourceNotFoundException, etc.)
-   [ ] T046 Add structured logging for all job lifecycle events with jobId, status, timestamps in src/services/job_service.py and src/services/job_processor.py
-   [ ] T047 Update README.md with async API usage examples and polling guidance
-   [ ] T048 Add integration tests in tests/integration/test_api.py for complete async workflow (submit → poll → retrieve result)
-   [ ] T049 Add unit tests in tests/unit/test_job_service.py for job CRUD operations and duplicate detection
-   [ ] T050 Add unit tests in tests/unit/test_rate_limiter.py for rate limiting logic
-   [ ] T051 Verify DynamoDB TTL is properly configured for automatic 24-hour job cleanup
-   [ ] T052 Add monitoring/alerting considerations documentation for job processing failures

## Task Summary

### By Phase

-   **Phase 1 (Setup)**: 5 tasks
-   **Phase 2 (Foundational)**: 9 tasks
-   **Phase 3 (US1 - Submit Request)**: 10 tasks
-   **Phase 4 (US2 - Check Status)**: 9 tasks
-   **Phase 5 (US3 - Retrieve Result)**: 3 tasks
-   **Phase 6 (US4 - Long-Running)**: 8 tasks
-   **Phase 7 (Polish)**: 8 tasks

**Total**: 52 tasks

### By User Story

-   **User Story 1**: 10 tasks (T015-T024)
-   **User Story 2**: 9 tasks (T025-T033)
-   **User Story 3**: 3 tasks (T034-T036)
-   **User Story 4**: 8 tasks (T037-T044)

### Parallel Opportunities

-   **Phase 3**: T015, T016, T018 can run in parallel
-   **Phase 6**: T037, T038 can run in parallel

### MVP Scope

**Minimum Viable Product**: Phase 1 + Phase 2 + Phase 3 (24 tasks)

-   Enables job submission with immediate job ID return
-   Supports duplicate detection and rate limiting
-   Can be tested independently without background processing

**Full Feature**: All phases (52 tasks)

-   Complete async workflow with status polling and background processing
-   Handles long-running conversions beyond timeout limits

## Notes

-   All tasks include explicit file paths for clarity
-   Tasks marked with `[P]` are parallelizable within their phase
-   Tasks marked with `[US1]`, `[US2]`, etc. belong to specific user story phases
-   Each user story phase is independently testable
-   DynamoDB table creation should be done via serverless.yml for infrastructure-as-code
-   Rate limiting uses in-memory implementation for single-user scale (can be extended to DynamoDB if needed)
-   Background processor Lambda requires separate function definition in serverless.yml with extended timeout
