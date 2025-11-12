# Feature Specification: Recipe Converter API

**Feature Branch**: `001-recipe-converter-api`  
**Created**: 2025-01-27  
**Status**: Draft  
**Input**: User description: "A backend sevice to convert recipes to a custom json format. Use the claude api. the endpoint should take in an url, id and language and return a json with the structured recipe. everytime the llm outputs a recipe it will be validated before returning. the validations are: it needs to be valid json according to the scema, the recipe steps should be a tree (single root and single parents, no circles), indices in requires should be a valid index of the steps array. any validation errors should be fed back to the llm."

## Clarifications

### Session 2025-01-27

-   Q: What is the maximum retry limit for validation failures? → A: 3 retries (4 total attempts including initial attempt). The system must log the reason for each retry.
-   Q: What format should error responses use? → A: Structured JSON with error code, message, and details (e.g., `{"error": {"code": "...", "message": "...", "details": {...}}}`)
-   Q: How should the system handle URL extraction failures? → A: Return structured error with specific error code indicating URL extraction failure
-   Q: How should the system handle invalid or unsupported target languages? → A: Validate language parameter and return error before processing if invalid/unsupported
-   Q: How should the system handle LLM API failures (unavailable or errors)? → A: Return structured error immediately, no retries (treat as unrecoverable)

## User Scenarios & Testing _(mandatory)_

### User Story 1 - Convert Recipe from URL (Priority: P1)

A user or system needs to convert a recipe from a web URL into a structured JSON format. The system accepts a recipe URL, a unique identifier, and a target language, then returns a validated recipe in the specified JSON schema format.

**Why this priority**: This is the core functionality - without this, the service provides no value. It must work reliably to enable recipe conversion workflows.

**Independent Test**: Can be fully tested by sending a POST request with a valid recipe URL, ID, and language, and receiving a properly structured recipe JSON response that matches the schema.

**Acceptance Scenarios**:

1. **Given** a valid recipe URL, recipe ID, and target language, **When** the conversion endpoint is called, **Then** the system returns a valid recipe JSON matching the schema
2. **Given** a recipe URL that contains a complete recipe with ingredients and steps, **When** the conversion is performed, **Then** all recipe information is accurately extracted and structured
3. **Given** a recipe URL and a target language different from the recipe's original language, **When** the conversion is performed, **Then** step titles and notes are translated to the target language while maintaining accuracy

---

### User Story 2 - Validate Recipe Structure (Priority: P1)

The system must ensure all converted recipes meet structural requirements before returning them to users. This includes JSON schema compliance, valid step dependency trees, and correct index references.

**Why this priority**: Data quality is critical - invalid recipes would break downstream systems and user workflows. Validation must happen on every conversion.

**Independent Test**: Can be fully tested by submitting recipes that violate different validation rules and verifying the system rejects them with appropriate error feedback to the LLM.

**Acceptance Scenarios**:

1. **Given** an LLM response that violates the JSON schema, **When** validation runs, **Then** the system detects the error and feeds it back to the LLM for correction
2. **Given** an LLM response where step dependencies form a cycle, **When** validation runs, **Then** the system detects the circular dependency and requests correction
3. **Given** an LLM response where a step references an invalid index in the requires array, **When** validation runs, **Then** the system detects the invalid index and requests correction
4. **Given** an LLM response where steps have multiple roots or shared parents, **When** validation runs, **Then** the system detects the invalid tree structure and requests correction

---

### User Story 3 - Handle Validation Retries (Priority: P2)

When validation fails, the system automatically retries the conversion by providing error feedback to the LLM, allowing it to correct mistakes and produce a valid recipe.

**Why this priority**: LLMs can make errors, and automatic retry with feedback improves success rates without manual intervention. This enhances reliability and user experience.

**Independent Test**: Can be fully tested by intentionally causing validation failures and verifying the system retries with error feedback, eventually producing a valid result or failing gracefully after maximum retries.

**Acceptance Scenarios**:

1. **Given** a validation error is detected, **When** retries are available, **Then** the system sends the error details to the LLM and requests a corrected response
2. **Given** multiple validation errors in a single response, **When** retry occurs, **Then** all errors are communicated to the LLM in a single feedback message
3. **Given** validation fails after maximum retry attempts, **When** no valid recipe can be produced, **Then** the system returns an error response indicating conversion failure

---

### Edge Cases

-   **URL extraction failures**: When the recipe URL is inaccessible, returns an error, doesn't contain a recipe (wrong content type), or requires authentication, the system returns a structured error response with a specific error code indicating URL extraction failure
-   What happens when the recipe text is extremely long or extremely short?
-   How does the system handle recipes with missing required information (e.g., no cooking time)?
-   **Invalid or unsupported language**: When the target language parameter is invalid or unsupported, the system validates and returns an error before processing (no URL extraction or LLM API calls are made)
-   How does the system handle recipe URLs that require authentication or have rate limits?
-   **LLM API failures**: When the LLM API is unavailable or returns an error, the system returns a structured error response immediately without retries (treats as unrecoverable)
-   How does the system handle recipes with ambiguous or unclear step dependencies?
-   What happens when a recipe has no steps or no ingredients?
-   How does the system handle special characters or encoding issues in recipe text?

## Requirements _(mandatory)_

### Functional Requirements

-   **FR-001**: System MUST provide an endpoint that accepts recipe URL, recipe ID, and target language as input parameters. The system MUST validate the target language parameter and return an error before processing if the language is invalid or unsupported
-   **FR-002**: System MUST extract recipe text content from the provided URL. If URL extraction fails (inaccessible URL, non-recipe content, authentication required, etc.), the system MUST return a structured error response with a specific error code indicating URL extraction failure
-   **FR-003**: System MUST send recipe text, ID, URL, and target language to the Claude API for conversion. If the LLM API is unavailable or returns an error, the system MUST return a structured error response immediately without retries (treat as unrecoverable)
-   **FR-004**: System MUST validate that the LLM response is valid JSON according to the recipe schema
-   **FR-005**: System MUST validate that recipe steps form a valid tree structure (single root, single parents, no cycles)
-   **FR-006**: System MUST validate that all indices in step `requires` arrays are valid (within bounds of the steps array)
-   **FR-007**: System MUST feed validation errors back to the LLM when validation fails
-   **FR-008**: System MUST retry conversion with error feedback when validation fails, up to a maximum of 3 retries (4 total attempts including initial attempt)
-   **FR-013**: System MUST log the reason for each validation retry attempt, including the specific validation error(s) that triggered the retry
-   **FR-009**: System MUST return the validated recipe JSON when all validations pass
-   **FR-010**: System MUST return an error response when conversion fails after maximum retries or due to unrecoverable errors. Error responses MUST be structured JSON containing error code, message, and details (e.g., `{"error": {"code": "...", "message": "...", "details": {...}}}`)
-   **FR-011**: System MUST ensure all step titles and notes are in the target language as specified
-   **FR-012**: System MUST preserve recipe metadata (name, description, durations, source information) in the output

### Key Entities _(include if feature involves data)_

-   **Recipe**: Represents a cooking recipe with structured information including name, description, preparation/cooking durations, source information, ingredients list, and ordered steps with dependencies
-   **Recipe Step**: Represents a single cooking operation with a title, note, required ingredients, utensils, and dependencies on other steps
-   **Ingredient**: Represents a recipe ingredient with a name and amount (value and unit, or null for "to taste")
-   **Validation Error**: Represents a detected issue with the recipe structure that prevents it from being accepted

## Success Criteria _(mandatory)_

### Measurable Outcomes

-   **SC-001**: System successfully converts valid recipe URLs to structured JSON format in 95% of attempts
-   **SC-002**: System completes recipe conversion (including validation and retries) within 30 seconds for 90% of requests
-   **SC-003**: System produces recipes that pass all validation checks on first attempt in at least 80% of conversions
-   **SC-004**: System handles recipe conversion errors gracefully, providing clear error messages when conversion cannot be completed
-   **SC-005**: System correctly translates step titles and notes to the target language in 98% of cases where translation is required
-   **SC-006**: System maintains data accuracy, preserving all critical recipe information (ingredients, steps, timing) during conversion

## Assumptions

-   Recipe text content can be extracted from web URLs using standard web scraping or content extraction methods
-   The Claude API service is available and accessible for recipe conversion requests
-   Maximum retry limit for validation failures is 3 retries (4 total attempts including initial attempt)
-   Recipe URLs point to publicly accessible content that contains recipe information in a readable format
-   The recipe schema is stable and will not change during the implementation of this feature
