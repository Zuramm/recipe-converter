---
description: "Task list for Recipe Converter API implementation"
---

# Tasks: Recipe Converter API

**Input**: Design documents from `/specs/001-recipe-converter-api/`
**Prerequisites**: plan.md ✅, spec.md ✅, research.md ✅, data-model.md ✅, contracts/ ✅

**Tests**: Tests are OPTIONAL per specification. This task list focuses on implementation tasks.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

-   **[P]**: Can run in parallel (different files, no dependencies)
-   **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3)
-   Include exact file paths in descriptions

## Path Conventions

-   **Single project**: `src/`, `tests/` at repository root (per plan.md)

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and basic structure

-   [x] T001 Create project structure per implementation plan in plan.md (src/models/, src/services/, src/api/, src/utils/, tests/unit/, tests/integration/, tests/fixtures/)
-   [x] T002 Initialize Python 3.11+ project with requirements.txt (anthropic, pydantic, jsonschema, requests, beautifulsoup4, readability-lxml, pytest, pytest-asyncio)
-   [x] T003 [P] Configure Serverless Framework with serverless.yml for AWS Lambda deployment
-   [x] T004 [P] Setup Python linting and formatting tools (black, flake8, mypy)
-   [x] T005 [P] Create .env.example with ANTHROPIC_API_KEY placeholder
-   [x] T006 [P] Load recipe.schema.json from repository root for validation

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core infrastructure that MUST be complete before ANY user story can be implemented

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

-   [x] T007 Create base Pydantic models in src/models/recipe.py (Recipe, Step, Ingredient models per data-model.md)
-   [x] T008 Create request/response models in src/models/request.py (ConversionRequest) and src/models/response.py (ConversionResponse, ErrorResponse)
-   [x] T009 Create validation error model in src/models/validation.py (ValidationError per data-model.md)
-   [x] T010 [P] Setup structured logging infrastructure in src/utils/logging.py with CloudWatch-compatible JSON format
-   [x] T011 [P] Configure environment variable management for ANTHROPIC_API_KEY and language allowlist
-   [x] T012 Create error response utilities in src/utils/errors.py for structured error formatting (per FR-010)

**Checkpoint**: Foundation ready - user story implementation can now begin in parallel

---

## Phase 3: User Story 1 - Convert Recipe from URL (Priority: P1) 🎯 MVP

**Goal**: A user or system can convert a recipe from a web URL into a structured JSON format. The system accepts a recipe URL, a unique identifier, and a target language, then returns a validated recipe in the specified JSON schema format.

**Independent Test**: Can be fully tested by sending a POST request with a valid recipe URL, ID, and language, and receiving a properly structured recipe JSON response that matches the schema.

### Implementation for User Story 1

-   [x] T013 [P] [US1] Implement URL extraction service in src/services/url_extractor.py using requests + beautifulsoup4 + readability-lxml (per research.md)
-   [x] T014 [P] [US1] Implement Claude API client in src/services/claude_client.py using anthropic SDK (per research.md)
-   [x] T015 [US1] Implement language validation in src/services/converter.py (validate against allowlist before processing per FR-001)
-   [x] T016 [US1] Implement basic conversion orchestration in src/services/converter.py (URL extraction → Claude API → return response, no validation yet)
-   [X] T017 [US1] Implement Lambda handler in src/api/handler.py for POST /convert endpoint (parse request, call converter, return response)
-   [ ] T018 [US1] Add error handling for URL extraction failures in src/services/url_extractor.py (return structured error per FR-002)
-   [ ] T019 [US1] Add error handling for LLM API failures in src/services/claude_client.py (return structured error immediately per FR-003)
-   [ ] T020 [US1] Add logging for URL extraction, LLM calls, and conversion operations in src/services/converter.py

**Checkpoint**: At this point, User Story 1 should be fully functional for basic conversion (without validation). Can test independently with valid recipe URLs.

---

## Phase 4: User Story 2 - Validate Recipe Structure (Priority: P1)

**Goal**: The system ensures all converted recipes meet structural requirements before returning them to users. This includes JSON schema compliance, valid step dependency trees, and correct index references.

**Independent Test**: Can be fully tested by submitting recipes that violate different validation rules and verifying the system rejects them with appropriate error feedback to the LLM.

### Implementation for User Story 2

-   [ ] T021 [P] [US2] Implement JSON schema validation in src/services/validator.py using jsonschema library (validate against recipe.schema.json per FR-004)
-   [ ] T022 [P] [US2] Implement index validation in src/services/validator.py (validate all requires indices are within bounds per FR-006)
-   [ ] T023 [US2] Implement tree structure validation in src/services/validator.py (single root, single parents, no cycles per FR-005 and data-model.md algorithm)
-   [ ] T024 [US2] Integrate validation into converter service in src/services/converter.py (validate LLM response before returning per FR-004, FR-005, FR-006)
-   [ ] T025 [US2] Implement validation error formatting for LLM feedback in src/services/converter.py (format errors per FR-007)
-   [ ] T026 [US2] Add logging for validation operations and errors in src/services/validator.py

**Checkpoint**: At this point, User Stories 1 AND 2 should both work - conversion with validation. Invalid recipes are detected but not yet retried.

---

## Phase 5: User Story 3 - Handle Validation Retries (Priority: P2)

**Goal**: When validation fails, the system automatically retries the conversion by providing error feedback to the LLM, allowing it to correct mistakes and produce a valid recipe.

**Independent Test**: Can be fully tested by intentionally causing validation failures and verifying the system retries with error feedback, eventually producing a valid result or failing gracefully after maximum retries.

### Implementation for User Story 3

-   [ ] T027 [US3] Implement retry loop with conversation history in src/services/converter.py (up to 3 retries, 4 total attempts per FR-008)
-   [ ] T028 [US3] Implement error feedback mechanism in src/services/claude_client.py (feed validation errors to LLM as user messages per FR-007)
-   [ ] T029 [US3] Add retry attempt tracking and logging in src/services/converter.py (log reason for each retry per FR-013)
-   [ ] T030 [US3] Implement max retries exceeded error handling in src/services/converter.py (return structured error per FR-010)
-   [ ] T031 [US3] Update Lambda handler in src/api/handler.py to handle retry logic and max retries errors
-   [ ] T032 [US3] Add comprehensive error response handling for all error codes (INVALID_LANGUAGE, URL_EXTRACTION_FAILED, LLM_API_ERROR, VALIDATION_FAILED, MAX_RETRIES_EXCEEDED)

**Checkpoint**: All user stories should now be independently functional. Complete conversion flow with validation and retries is working.

---

## Phase 6: Polish & Cross-Cutting Concerns

**Purpose**: Improvements that affect multiple user stories

-   [ ] T033 [P] Add comprehensive error handling for edge cases (extremely long/short recipes, missing required fields, encoding issues)
-   [ ] T034 [P] Optimize performance to meet SC-002 (complete conversion within 30 seconds for 90% of requests)
-   [ ] T035 [P] Add request/response logging with request IDs for observability
-   [ ] T036 [P] Update API documentation to match contracts/openapi.yaml
-   [ ] T037 [P] Add integration tests in tests/integration/test_api.py with mocked Claude API
-   [ ] T038 [P] Add unit tests for validator in tests/unit/test_validator.py
-   [ ] T039 [P] Add unit tests for URL extractor in tests/unit/test_url_extractor.py
-   [ ] T040 [P] Add unit tests for converter in tests/unit/test_converter.py
-   [ ] T041 Create test fixtures in tests/fixtures/sample_recipes.json with valid and invalid recipe examples
-   [ ] T042 Run quickstart.md validation to ensure all steps work correctly
-   [ ] T043 [P] Code cleanup and refactoring for maintainability
-   [ ] T044 [P] Security hardening (input sanitization, timeout limits, rate limiting considerations)

---

## Dependencies & Execution Order

### Phase Dependencies

-   **Setup (Phase 1)**: No dependencies - can start immediately
-   **Foundational (Phase 2)**: Depends on Setup completion - BLOCKS all user stories
-   **User Stories (Phase 3+)**: All depend on Foundational phase completion
    -   User stories can then proceed in parallel (if staffed)
    -   Or sequentially in priority order (P1 → P2)
-   **Polish (Final Phase)**: Depends on all desired user stories being complete

### User Story Dependencies

-   **User Story 1 (P1)**: Can start after Foundational (Phase 2) - No dependencies on other stories. Core conversion functionality.
-   **User Story 2 (P1)**: Can start after Foundational (Phase 2) - Depends on US1 for integration (needs converter service to add validation). Should be independently testable.
-   **User Story 3 (P2)**: Can start after Foundational (Phase 2) - Depends on US1 and US2 (needs converter service with validation to add retry logic). Should be independently testable.

### Within Each User Story

-   Models before services (models created in Foundational phase)
-   Services before endpoints
-   Core implementation before integration
-   Story complete before moving to next priority

### Parallel Opportunities

-   All Setup tasks marked [P] can run in parallel (T003, T004, T005, T006)
-   All Foundational tasks marked [P] can run in parallel (T010, T011)
-   Once Foundational phase completes:
    -   US1 tasks T013 and T014 can run in parallel (different services)
    -   US2 tasks T021 and T022 can run in parallel (different validation functions)
-   Different user stories can be worked on sequentially (US1 → US2 → US3 due to dependencies)
-   All Polish tasks marked [P] can run in parallel

---

## Parallel Example: User Story 1

```bash
# Launch URL extraction and Claude client services together (different files):
Task: "Implement URL extraction service in src/services/url_extractor.py"
Task: "Implement Claude API client in src/services/claude_client.py"
```

---

## Parallel Example: User Story 2

```bash
# Launch JSON schema validation and index validation together (different validation functions):
Task: "Implement JSON schema validation in src/services/validator.py"
Task: "Implement index validation in src/services/validator.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational (CRITICAL - blocks all stories)
3. Complete Phase 3: User Story 1 (basic conversion without validation)
4. **STOP and VALIDATE**: Test User Story 1 independently with valid recipe URLs
5. Deploy/demo if ready

### Incremental Delivery

1. Complete Setup + Foundational → Foundation ready
2. Add User Story 1 → Test independently → Deploy/Demo (MVP - basic conversion)
3. Add User Story 2 → Test independently → Deploy/Demo (conversion with validation)
4. Add User Story 3 → Test independently → Deploy/Demo (complete flow with retries)
5. Each story adds value without breaking previous stories

### Sequential Strategy (Recommended)

With single developer or limited capacity:

1. Complete Setup + Foundational together
2. Once Foundational is done:
    - Implement User Story 1 (basic conversion)
    - Then User Story 2 (add validation)
    - Then User Story 3 (add retries)
3. Stories build on each other sequentially

---

## Notes

-   [P] tasks = different files, no dependencies
-   [Story] label maps task to specific user story for traceability
-   Each user story should be independently completable and testable
-   Commit after each task or logical group
-   Stop at any checkpoint to validate story independently
-   Avoid: vague tasks, same file conflicts, cross-story dependencies that break independence
-   All tasks include exact file paths per checklist format requirements
-   Tests are optional per specification - focus on implementation tasks first

---

## Task Summary

-   **Total Tasks**: 44 tasks
-   **Setup Phase**: 6 tasks
-   **Foundational Phase**: 6 tasks
-   **User Story 1 (P1)**: 8 tasks
-   **User Story 2 (P1)**: 6 tasks
-   **User Story 3 (P2)**: 6 tasks
-   **Polish Phase**: 12 tasks

### Parallel Opportunities Identified

-   Setup: 4 parallel tasks (T003, T004, T005, T006)
-   Foundational: 2 parallel tasks (T010, T011)
-   User Story 1: 2 parallel tasks (T013, T014)
-   User Story 2: 2 parallel tasks (T021, T022)
-   Polish: 8 parallel tasks (T033-T040, T043, T044)

### Independent Test Criteria

-   **User Story 1**: Send POST request with valid recipe URL, ID, and language → receive structured recipe JSON
-   **User Story 2**: Submit recipes violating validation rules → verify system rejects with appropriate errors
-   **User Story 3**: Intentionally cause validation failures → verify retries with error feedback, eventual success or graceful failure

### Suggested MVP Scope

**MVP = User Story 1 only** (Phase 1 + Phase 2 + Phase 3)

-   Provides core conversion functionality
-   Can be tested and deployed independently
-   User Story 2 and 3 can be added incrementally
