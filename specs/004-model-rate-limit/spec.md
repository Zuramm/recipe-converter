# Feature Specification: Model Selection with Weighted Rate Limiting

**Feature Branch**: `004-model-rate-limit`  
**Created**: 2025-01-27  
**Status**: Draft  
**Input**: User description: "add a parameter to specify which model should be used haiku or sonet. the rate limmiting should be weighted depending on the model."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Select Model for Recipe Conversion (Priority: P1)

Users can specify which AI model (haiku or sonet) to use for recipe conversion when submitting a conversion request. This allows users to choose between faster, cost-effective processing (haiku) or higher-quality processing (sonet) based on their needs.

**Why this priority**: This is the core functionality - enabling model selection is the primary feature request. Without this, the weighted rate limiting has no context to operate on.

**Independent Test**: Can be fully tested by submitting a conversion request with a model parameter and verifying the selected model is used for the conversion. Delivers immediate value by giving users control over processing quality and cost.

**Acceptance Scenarios**:

1. **Given** a user submits a conversion request with `model: "haiku"`, **When** the system processes the request, **Then** the haiku model is used for recipe conversion
2. **Given** a user submits a conversion request with `model: "sonet"`, **When** the system processes the request, **Then** the sonet model is used for recipe conversion
3. **Given** a user submits a conversion request without a model parameter, **When** the system processes the request, **Then** the default model (sonet) is used for backward compatibility
4. **Given** a user submits a conversion request with an invalid model value, **When** the system validates the request, **Then** an error response is returned indicating the invalid model parameter

---

### User Story 2 - Weighted Rate Limiting Based on Model (Priority: P1)

The rate limiting system applies different weights to requests based on the selected model. Requests using the haiku model consume less of the rate limit budget, while requests using the sonet model consume more, reflecting the different resource costs and processing requirements of each model.

**Why this priority**: This is equally critical as model selection - the weighted rate limiting ensures fair resource allocation and prevents abuse while allowing more haiku requests within the same time window. Both features work together to deliver complete value.

**Independent Test**: Can be fully tested by making multiple requests with different models and verifying that rate limits are enforced based on the weighted consumption. Delivers value by optimizing resource usage and allowing more efficient requests (haiku) within rate limits.

**Acceptance Scenarios**:

1. **Given** a user has made requests that consume 80% of their rate limit budget using sonet model, **When** they submit another sonet request, **Then** the request is allowed if within budget, or rejected if budget exceeded
2. **Given** a user has made requests that consume 80% of their rate limit budget using sonet model, **When** they submit a haiku request, **Then** the request is allowed if the haiku weight plus current consumption is within budget
3. **Given** a user has exhausted their rate limit budget, **When** they submit any request (haiku or sonet), **Then** the request is rejected with a rate limit exceeded error
4. **Given** a user's rate limit window resets, **When** they submit a new request, **Then** their budget is reset and the request is allowed

---

### Edge Cases

- What happens when a user submits a request with a model parameter that is not "haiku" or "sonet"?
- How does the system handle rate limiting when a user mixes haiku and sonet requests within the same time window?
- What happens if the rate limit calculation results in a fractional budget consumption?
- How does the system handle rate limiting for requests submitted without a model parameter (default model)?
- What happens when a user's rate limit is exactly at the threshold - is the request allowed or rejected?

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST accept an optional `model` parameter in conversion requests with valid values "haiku" or "sonet"
- **FR-002**: System MUST use "sonet" as the default model when no model parameter is provided (for backward compatibility)
- **FR-003**: System MUST validate the model parameter and return an error response if an invalid value is provided
- **FR-004**: System MUST apply the selected model (haiku or sonet) when calling the AI service for recipe conversion
- **FR-005**: System MUST implement weighted rate limiting where haiku requests consume less of the rate limit budget than sonet requests
- **FR-006**: System MUST track rate limit consumption per IP address using the weighted model values
- **FR-007**: System MUST reject requests that would exceed the rate limit budget based on the weighted consumption
- **FR-008**: System MUST return appropriate error responses when rate limits are exceeded, indicating the rate limit status
- **FR-009**: System MUST maintain backward compatibility - existing requests without model parameter must continue to work with default behavior

### Key Entities *(include if feature involves data)*

- **Model Selection**: Represents the user's choice of AI model (haiku or sonet) for processing a recipe conversion request. Attributes include model identifier and associated rate limit weight.
- **Rate Limit Budget**: Represents the available capacity for a user (identified by IP address) within a time window. Attributes include current consumption, total budget, and time window boundaries.
- **Weighted Consumption**: Represents the rate limit cost of a request based on the selected model. Attributes include model weight value and cumulative consumption tracking.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Users can successfully specify and use either haiku or sonet model for recipe conversions with 100% success rate when valid parameters are provided
- **SC-002**: System correctly applies weighted rate limiting such that users can make more haiku requests than sonet requests within the same time window (e.g., 2x more haiku requests if haiku weight is 0.5x sonet weight)
- **SC-003**: Rate limit enforcement accuracy is 100% - all requests exceeding the weighted budget are correctly rejected, and all requests within budget are correctly allowed
- **SC-004**: Backward compatibility is maintained - 100% of existing requests without model parameter continue to work without modification
- **SC-005**: Invalid model parameter validation has 100% accuracy - all invalid values are rejected with clear error messages
- **SC-006**: Users receive rate limit exceeded errors within 50ms of request submission when budget is exceeded

## Assumptions

- Haiku model is faster and less resource-intensive than sonet, so it should have a lower rate limit weight (e.g., haiku = 1 point, sonet = 2 points)
- The default model (sonet) maintains the current behavior for backward compatibility
- Rate limit weights are fixed configuration values, not dynamically adjustable per request
- The rate limit window remains 60 seconds as currently implemented
- Model selection affects only the AI service call, not other parts of the conversion pipeline (URL extraction, validation, etc.)
- Both haiku and sonet models are available from the AI service provider and support the same conversion task

## Dependencies

- Existing rate limiting infrastructure (`src/utils/rate_limiter.py`)
- Claude client service (`src/services/claude_client.py`) must support model selection
- Request validation system must support new model parameter
- API request model (`src/models/request.py`) must include model field

## Out of Scope

- Dynamic rate limit weight adjustment based on system load
- Per-user rate limit customization (beyond IP-based tracking)
- Model performance comparison or analytics
- Automatic model selection based on recipe complexity
- Rate limit configuration changes via API
- Support for additional models beyond haiku and sonet
