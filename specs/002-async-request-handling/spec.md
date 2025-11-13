# Feature Specification: Async Request Handling

**Feature Branch**: `002-async-request-handling`  
**Created**: 2025-01-27  
**Status**: Draft  
**Input**: User description: "currently the http request takes up to 60s, but lambda only allow a timeout up to 30s. I don't think it's feasible to have a response consistently under 30s and we need something more sophisticated that a simple post request. What can be done here?"

## User Scenarios & Testing _(mandatory)_

### User Story 1 - Submit Recipe Conversion Request (Priority: P1)

A user or system needs to submit a recipe conversion request without waiting for the entire conversion process to complete. The system accepts the request, validates it, and immediately returns a job identifier that can be used to check the status and retrieve results later.

**Why this priority**: This is the entry point for the async workflow. Without this, users cannot initiate conversions that may exceed timeout limits.

**Independent Test**: Can be fully tested by sending a POST request with a valid recipe URL, ID, and language, and receiving a job ID response within a few seconds, regardless of how long the actual conversion takes.

**Acceptance Scenarios**:

1. **Given** a valid recipe URL, recipe ID, and target language, **When** the conversion endpoint is called, **Then** the system immediately returns a job ID and status indicating the request was accepted
2. **Given** an invalid request (missing required fields, invalid format), **When** the conversion endpoint is called, **Then** the system returns an error response immediately without creating a job
3. **Given** a valid request, **When** the conversion endpoint is called, **Then** the system validates the request and initiates background processing, returning a response within 5 seconds

---

### User Story 2 - Check Conversion Status (Priority: P1)

A user or system needs to check the status of a previously submitted conversion request to determine if it has completed, is still processing, or has failed. The system provides current status information including progress indicators when available.

**Why this priority**: Users need visibility into long-running operations. Without status checking, users cannot determine if their request is still processing or has completed.

**Independent Test**: Can be fully tested by submitting a conversion request, obtaining a job ID, and then polling the status endpoint to observe status transitions from pending to processing to completed or failed.

**Acceptance Scenarios**:

1. **Given** a valid job ID for a pending conversion, **When** the status endpoint is called, **Then** the system returns status information indicating the job is pending or processing
2. **Given** a valid job ID for a completed conversion, **When** the status endpoint is called, **Then** the system returns status indicating completion and includes the converted recipe data
3. **Given** a valid job ID for a failed conversion, **When** the status endpoint is called, **Then** the system returns status indicating failure and includes error details
4. **Given** an invalid or non-existent job ID, **When** the status endpoint is called, **Then** the system returns an error response indicating the job was not found

---

### User Story 3 - Retrieve Completed Conversion Result (Priority: P1)

A user or system needs to retrieve the final converted recipe data once a conversion job has completed successfully. The system provides the complete recipe JSON matching the schema when the job status indicates completion.

**Why this priority**: The primary value of the service is delivering converted recipes. Users must be able to retrieve results once processing completes.

**Independent Test**: Can be fully tested by submitting a conversion, waiting for completion status, and then retrieving the result to verify it contains valid recipe data matching the expected schema.

**Acceptance Scenarios**:

1. **Given** a completed conversion job, **When** the result is retrieved via status endpoint, **Then** the system returns the complete validated recipe JSON matching the schema
2. **Given** a completed conversion job, **When** the result is retrieved, **Then** the recipe data includes all required fields (name, description, ingredients, steps, durations, etc.)
3. **Given** a job that is still processing, **When** the result is requested, **Then** the system indicates the job is not yet complete and does not return recipe data

---

### User Story 4 - Handle Long-Running Conversions (Priority: P1)

The system must process recipe conversions that may take longer than the serverless function timeout limit, ensuring conversions complete successfully even when they exceed the timeout threshold. The system processes conversions asynchronously without timing out.

**Why this priority**: This addresses the core problem - conversions can take up to 60 seconds but the serverless platform has a 30-second timeout limit. The async pattern must reliably handle these long-running operations.

**Independent Test**: Can be fully tested by submitting a conversion request that takes longer than 30 seconds to complete, verifying the initial request returns quickly with a job ID, and confirming the conversion eventually completes successfully.

**Acceptance Scenarios**:

1. **Given** a conversion request that will take longer than 30 seconds to process, **When** the request is submitted, **Then** the system returns a job ID within 5 seconds and continues processing in the background
2. **Given** a long-running conversion, **When** processing exceeds the serverless function timeout, **Then** the system continues processing without interruption and updates job status appropriately
3. **Given** a conversion that takes 60 seconds to complete, **When** the user polls for status, **Then** the system eventually reports completion and provides the converted recipe

---

### Edge Cases

-   **Job status persistence**: How long should job status and results be retained after completion? What happens when a user requests status for a very old job?
-   **Concurrent requests**: How does the system handle multiple conversion requests submitted simultaneously by the same or different users?
-   **Job expiration**: Should jobs expire after a certain period? What happens to jobs that never complete (stuck in processing state)?
-   **Status polling frequency**: What is the recommended polling interval for clients? Should the system provide guidance on polling behavior?
-   **Partial results**: If a conversion fails partway through, can the system provide partial results or progress information?
-   **Job cancellation**: Should users be able to cancel in-progress conversions? What happens to resources if a job is cancelled?
-   **Duplicate requests**: What happens if the same recipe URL, ID, and language are submitted multiple times? Should the system detect and reuse existing results?
-   **Storage limits**: What happens when the system reaches storage capacity for job data? Should there be automatic cleanup of old jobs?

## Requirements _(mandatory)_

### Functional Requirements

-   **FR-001**: System MUST provide an endpoint that accepts recipe URL, recipe ID, and target language as input parameters and immediately returns a job identifier without waiting for conversion to complete
-   **FR-002**: System MUST validate request parameters (URL, ID, language) before creating a job and return an error response immediately if validation fails
-   **FR-003**: System MUST create a job record with a unique identifier when a valid conversion request is received
-   **FR-004**: System MUST process conversion jobs asynchronously in the background, allowing processing to continue beyond serverless function timeout limits
-   **FR-005**: System MUST provide a status endpoint that accepts a job ID and returns the current status of the conversion job
-   **FR-006**: System MUST support status values including: pending (job created but not started), processing (conversion in progress), completed (conversion finished successfully), and failed (conversion failed with error)
-   **FR-007**: System MUST return the converted recipe JSON when querying status for a completed job
-   **FR-008**: System MUST return error details when querying status for a failed job, including error code and message
-   **FR-009**: System MUST return an error response when querying status for a non-existent or invalid job ID
-   **FR-010**: System MUST perform the same validation checks on converted recipes as the synchronous implementation (JSON schema validation, step tree validation, index validation)
-   **FR-011**: System MUST support the same retry logic for validation failures as the synchronous implementation (up to 3 retries, 4 total attempts)
-   **FR-012**: System MUST update job status appropriately as processing progresses (pending → processing → completed/failed)
-   **FR-013**: System MUST return the initial job response (with job ID) within 5 seconds of receiving a valid request, regardless of how long the actual conversion takes
-   **FR-014**: System MUST handle job status and result data storage reliably, ensuring data is available for retrieval after processing completes

### Key Entities _(include if feature involves data)_

-   **Conversion Job**: Represents an asynchronous conversion request with a unique identifier, status, creation timestamp, and optional result or error information
-   **Job Status**: Represents the current state of a conversion job (pending, processing, completed, failed)
-   **Job Result**: Contains the converted recipe JSON when a job completes successfully, or error information when a job fails

## Success Criteria _(mandatory)_

### Measurable Outcomes

-   **SC-001**: System returns job ID for valid conversion requests within 5 seconds for 99% of requests, regardless of actual conversion duration
-   **SC-002**: System successfully processes and completes conversions that exceed the serverless function timeout limit without timeout errors
-   **SC-003**: System provides accurate status information when queried, with status updates available within 10 seconds of state changes
-   **SC-004**: System successfully completes 95% of conversion jobs that would have timed out in the synchronous implementation
-   **SC-005**: Users can reliably retrieve completed conversion results, with 99% of successful jobs providing retrievable results
-   **SC-006**: System maintains the same conversion quality and validation standards as the synchronous implementation (95% success rate for valid recipe URLs)
-   **SC-007**: System handles status queries efficiently, responding to status requests within 2 seconds for 95% of queries

## Assumptions

-   Job status and results need to be stored persistently to survive serverless function invocations and allow retrieval after processing completes
-   Clients will poll the status endpoint to check for completion rather than requiring webhook callbacks
-   Job data should be retained for a reasonable period (e.g., 24-48 hours) to allow clients time to retrieve results
-   The async implementation should maintain backward compatibility with existing conversion logic and validation rules
-   Multiple concurrent conversion jobs can be processed simultaneously
-   Job identifiers are unique and can be used to track and retrieve job status and results
-   The system will use a persistent storage mechanism that is accessible from serverless functions for job data persistence
