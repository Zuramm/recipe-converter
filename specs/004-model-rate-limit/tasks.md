# Tasks: Model Selection with Weighted Rate Limiting

**Input**: Design documents from `/specs/004-model-rate-limit/`
**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: Tests are included to ensure feature correctness and maintainability.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2)
- Include exact file paths in descriptions

## Path Conventions

- **Single project**: `src/`, `tests/` at repository root
- Paths shown below assume single project structure per plan.md

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Project initialization and configuration

- [x] T001 [P] Define model identifier mapping constants in src/utils/config.py
- [x] T002 [P] Define rate limit weight constants in src/utils/rate_limiter.py

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Core infrastructure that MUST be complete before ANY user story can be implemented

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [x] T003 Create ModelSelection utility class in src/utils/model_selection.py for mapping user-friendly names to API identifiers
- [x] T004 [P] Add model weight lookup function in src/utils/rate_limiter.py

**Checkpoint**: Foundation ready - user story implementation can now begin

---

## Phase 3: User Story 1 - Select Model for Recipe Conversion (Priority: P1) 🎯 MVP

**Goal**: Users can specify which AI model (haiku or sonet) to use for recipe conversion when submitting a conversion request. This allows users to choose between faster, cost-effective processing (haiku) or higher-quality processing (sonet) based on their needs.

**Independent Test**: Submit a conversion request with a model parameter and verify the selected model is used for the conversion. Test with haiku, sonet, and default (no parameter) cases.

### Tests for User Story 1

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [x] T005 [P] [US1] Unit test for model parameter validation in tests/unit/test_request.py
- [x] T006 [P] [US1] Unit test for model mapping in tests/unit/test_model_selection.py
- [x] T007 [P] [US1] Unit test for Claude client model selection in tests/unit/test_claude_client.py
- [x] T008 [P] [US1] Integration test for model parameter in conversion request in tests/integration/test_api.py

### Implementation for User Story 1

- [x] T009 [US1] Add optional model field to ConversionRequest in src/models/request.py with Pydantic enum validation ("haiku" or "sonet")
- [x] T010 [US1] Implement model defaulting logic (default to "sonet" when not provided) in src/models/request.py
- [x] T011 [US1] Add model parameter validation error handling in src/api/handler.py
- [x] T012 [US1] Update ClaudeClient to accept and use model parameter in src/services/claude_client.py
- [x] T013 [US1] Map user-friendly model names to Anthropic API identifiers in src/services/claude_client.py
- [x] T014 [US1] Pass model parameter from handler through to Claude client in src/api/handler.py
- [x] T015 [US1] Add logging for model selection in src/api/handler.py and src/services/claude_client.py
- [x] T016 [US1] Store model selection in job record for tracking in src/services/job_service.py

**Checkpoint**: At this point, User Story 1 should be fully functional and testable independently. Users can select haiku or sonet models, and the system uses the selected model for conversion.

---

## Phase 4: User Story 2 - Weighted Rate Limiting Based on Model (Priority: P1)

**Goal**: The rate limiting system applies different weights to requests based on the selected model. Requests using the haiku model consume less of the rate limit budget, while requests using the sonet model consume more, reflecting the different resource costs and processing requirements of each model.

**Independent Test**: Make multiple requests with different models and verify that rate limits are enforced based on the weighted consumption. Test scenarios: 10 haiku requests (should all succeed), 5 sonet requests (should all succeed), mixed requests, and budget exhaustion.

### Tests for User Story 2

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [x] T017 [P] [US2] Unit test for weighted consumption calculation in tests/unit/test_rate_limiter.py
- [x] T018 [P] [US2] Unit test for model weight lookup in tests/unit/test_rate_limiter.py
- [x] T019 [P] [US2] Unit test for rate limit budget enforcement with weights in tests/unit/test_rate_limiter.py
- [x] T020 [P] [US2] Integration test for weighted rate limiting with haiku requests in tests/integration/test_api.py
- [x] T021 [P] [US2] Integration test for weighted rate limiting with sonet requests in tests/integration/test_api.py
- [x] T022 [P] [US2] Integration test for weighted rate limiting with mixed requests in tests/integration/test_api.py

### Implementation for User Story 2

- [x] T023 [US2] Extend RateLimiter.is_allowed() to accept model parameter in src/utils/rate_limiter.py
- [x] T024 [US2] Modify rate limiter to track weighted consumption (floating-point) instead of simple count in src/utils/rate_limiter.py
- [x] T025 [US2] Update request history storage to include weight values in src/utils/rate_limiter.py
- [x] T026 [US2] Implement weighted consumption calculation (sum of weights within window) in src/utils/rate_limiter.py
- [x] T027 [US2] Update rate limit check logic to use weighted budget (10.0 points) in src/utils/rate_limiter.py
- [x] T028 [US2] Pass model parameter from handler to rate limiter in src/api/handler.py
- [x] T029 [US2] Update rate limit error response to include weighted consumption details in src/api/handler.py
- [x] T030 [US2] Add rate limit headers (X-RateLimit-Limit, X-RateLimit-Remaining) to responses in src/api/handler.py
- [x] T031 [US2] Add logging for weighted consumption tracking in src/utils/rate_limiter.py
- [x] T032 [US2] Ensure default model (sonet) uses sonet weight for backward compatibility in src/utils/rate_limiter.py

**Checkpoint**: At this point, User Stories 1 AND 2 should both work independently. The system applies weighted rate limiting based on model selection, allowing more haiku requests than sonet within the same time window.

---

## Phase 5: Polish & Cross-Cutting Concerns

**Purpose**: Improvements that affect multiple user stories

- [x] T033 [P] Update API documentation with model parameter examples in README.md
- [x] T034 [P] Add model selection examples to quickstart guide in specs/004-model-rate-limit/quickstart.md
- [x] T035 [P] Add integration tests for backward compatibility (requests without model parameter) in tests/integration/test_api.py
- [x] T036 [P] Add edge case tests (invalid model values, boundary conditions) in tests/unit/test_request.py
- [ ] T037 Code cleanup and refactoring across modified files
- [ ] T038 [P] Verify all acceptance scenarios from spec.md are covered by tests
- [ ] T039 Run quickstart.md validation scenarios
- [x] T040 [P] Update job status response to include model used (if available) in src/services/job_service.py

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies - can start immediately
- **Foundational (Phase 2)**: Depends on Setup completion - BLOCKS all user stories
- **User Stories (Phase 3+)**: All depend on Foundational phase completion
  - User Story 1 (Phase 3): Can start after Foundational - No dependencies on other stories
  - User Story 2 (Phase 4): Depends on User Story 1 completion (needs model parameter to exist)
- **Polish (Phase 5)**: Depends on all desired user stories being complete

### User Story Dependencies

- **User Story 1 (P1)**: Can start after Foundational (Phase 2) - No dependencies on other stories
- **User Story 2 (P1)**: Depends on User Story 1 completion - Needs model parameter to exist before applying weights

**Note**: While both stories are P1 priority, US2 logically depends on US1 because it needs the model parameter to exist. However, US1 can be tested independently without US2.

### Within Each User Story

- Tests (if included) MUST be written and FAIL before implementation
- Models/utilities before services
- Services before endpoints/handlers
- Core implementation before integration
- Story complete before moving to next priority

### Parallel Opportunities

- All Setup tasks marked [P] can run in parallel
- All Foundational tasks marked [P] can run in parallel (within Phase 2)
- All tests for a user story marked [P] can run in parallel
- Different utility functions within a story marked [P] can run in parallel
- Polish phase tasks marked [P] can run in parallel

---

## Parallel Example: User Story 1

```bash
# Launch all tests for User Story 1 together:
Task: "Unit test for model parameter validation in tests/unit/test_request.py"
Task: "Unit test for model mapping in tests/unit/test_model_selection.py"
Task: "Unit test for Claude client model selection in tests/unit/test_claude_client.py"
Task: "Integration test for model parameter in conversion request in tests/integration/test_api.py"

# After tests are written, implementation tasks can proceed:
Task: "Add optional model field to ConversionRequest in src/models/request.py"
Task: "Update ClaudeClient to accept and use model parameter in src/services/claude_client.py"
```

---

## Parallel Example: User Story 2

```bash
# Launch all tests for User Story 2 together:
Task: "Unit test for weighted consumption calculation in tests/unit/test_rate_limiter.py"
Task: "Unit test for model weight lookup in tests/unit/test_rate_limiter.py"
Task: "Unit test for rate limit budget enforcement with weights in tests/unit/test_rate_limiter.py"
Task: "Integration test for weighted rate limiting with haiku requests in tests/integration/test_api.py"
Task: "Integration test for weighted rate limiting with sonet requests in tests/integration/test_api.py"
Task: "Integration test for weighted rate limiting with mixed requests in tests/integration/test_api.py"
```

---

## Implementation Strategy

### MVP First (User Story 1 Only)

1. Complete Phase 1: Setup (model mapping constants, weight constants)
2. Complete Phase 2: Foundational (ModelSelection utility, weight lookup)
3. Complete Phase 3: User Story 1 (Model Selection)
4. **STOP and VALIDATE**: Test User Story 1 independently
   - Submit requests with haiku model
   - Submit requests with sonet model
   - Submit requests without model parameter (defaults to sonet)
   - Verify selected model is used in Claude API calls
5. Deploy/demo if ready

### Incremental Delivery

1. Complete Setup + Foundational → Foundation ready
2. Add User Story 1 → Test independently → Deploy/Demo (MVP with model selection!)
3. Add User Story 2 → Test independently → Deploy/Demo (Complete feature with weighted rate limiting)
4. Add Polish → Final validation → Deploy

### Parallel Team Strategy

With multiple developers:

1. Team completes Setup + Foundational together
2. Once Foundational is done:
   - Developer A: User Story 1 (Model Selection)
   - Developer B: Can start User Story 2 tests (but implementation waits for US1)
3. After US1 completes:
   - Developer A: User Story 2 (Weighted Rate Limiting)
   - Developer B: Polish tasks
4. Stories complete and integrate

---

## Task Summary

**Total Tasks**: 40

**Breakdown by Phase**:
- Phase 1 (Setup): 2 tasks
- Phase 2 (Foundational): 2 tasks
- Phase 3 (User Story 1): 12 tasks (4 tests + 8 implementation)
- Phase 4 (User Story 2): 10 tasks (6 tests + 10 implementation)
- Phase 5 (Polish): 8 tasks

**Breakdown by User Story**:
- User Story 1: 12 tasks
- User Story 2: 10 tasks

**Parallel Opportunities**: 
- 2 tasks in Setup phase
- 1 task in Foundational phase
- 4 test tasks in US1
- 6 test tasks in US2
- 5 tasks in Polish phase

**Independent Test Criteria**:
- **US1**: Submit conversion request with model parameter, verify selected model is used
- **US2**: Make multiple requests with different models, verify weighted rate limiting enforced

**Suggested MVP Scope**: User Story 1 (Model Selection) - delivers core functionality, can be tested and deployed independently

---

## Notes

- [P] tasks = different files, no dependencies
- [Story] label maps task to specific user story for traceability
- Each user story should be independently completable and testable
- Verify tests fail before implementing
- Commit after each task or logical group
- Stop at any checkpoint to validate story independently
- User Story 2 depends on User Story 1 (needs model parameter), but both are P1 priority
- All tasks include exact file paths for clarity
- Backward compatibility must be maintained throughout (default to sonet when model not provided)

