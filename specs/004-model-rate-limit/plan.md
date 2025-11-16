# Implementation Plan: Model Selection with Weighted Rate Limiting

**Branch**: `004-model-rate-limit` | **Date**: 2025-01-27 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/004-model-rate-limit/spec.md`

**Note**: This template is filled in by the `/speckit.plan` command. See `.specify/templates/commands/plan.md` for the execution workflow.

## Summary

Add optional `model` parameter to conversion requests allowing users to select between "haiku" and "sonet" AI models. Implement weighted rate limiting where haiku requests consume less of the rate limit budget than sonet requests, enabling more efficient resource allocation. Default to "sonet" for backward compatibility. Extend existing rate limiter to track weighted consumption per IP address based on model selection.

## Technical Context

**Language/Version**: Python 3.11  
**Primary Dependencies**: Pydantic 2.0+, Anthropic SDK, boto3, pytest  
**Storage**: AWS DynamoDB (for job tracking), in-memory rate limiting  
**Testing**: pytest with unit and integration tests  
**Target Platform**: AWS Lambda (Python 3.11 runtime)  
**Project Type**: single (serverless API)  
**Performance Goals**: Rate limit check <50ms, maintain existing 30s Lambda timeout  
**Constraints**: Serverless-only, single-user scale (<100 recipes/day), budget <$5/month  
**Scale/Scope**: Single user, <100 recipes/day, in-memory rate limiting sufficient

## Constitution Check

_GATE: Must pass before Phase 0 research. Re-check after Phase 1 design._

Verify compliance with Recipe Converter API Constitution principles:

-   **Simplicity First**: ✅ Extends existing rate limiter with weighted tracking. No new infrastructure. Simple weight-based consumption calculation. Complexity justified by fair resource allocation.
-   **AI-Native Development**: ✅ Standard Python patterns, Pydantic models, straightforward logic. Claude can assist with implementation and testing.
-   **Fail Fast**: ✅ Can validate with unit tests for rate limiting logic and integration tests for API parameter handling. Quick iteration possible.
-   **Observable**: ✅ Rate limit checks already logged. Will add model parameter to logs. Weighted consumption tracked and logged.
-   **Type Safety**: ✅ Pydantic models for request validation. Type hints for rate limiter methods. No TypeScript/Zod (Python project uses Pydantic).
-   **Commit Often**: ✅ Implementation can be split into logical commits: model parameter addition, rate limiter extension, integration, tests.
-   **Technical Constraints**: ✅ No additional infrastructure cost. Serverless-only. Single-user scale. In-memory rate limiting sufficient.
-   **Decision Framework**: ✅ Works for single-user testing, debuggable, AI-assistable, zero additional cost, deployable quickly.
-   **Non-Goals**: ✅ No multi-tenancy, HA, or complex retries. Simple weighted tracking only.

**Violations**: None. All principles satisfied.

**Post-Phase 1 Re-check**: ✅ All principles still satisfied after design phase. Design maintains simplicity, uses existing infrastructure, and follows established patterns.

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
│   └── request.py          # Add model field to ConversionRequest
├── services/
│   └── claude_client.py    # Add model parameter support
├── api/
│   └── handler.py          # Pass model parameter through
└── utils/
    └── rate_limiter.py     # Extend with weighted rate limiting

tests/
├── unit/
│   ├── test_rate_limiter.py    # Test weighted rate limiting
│   └── test_converter.py       # Test model parameter handling
└── integration/
    └── test_api.py             # Test end-to-end with model parameter
```

**Structure Decision**: Single project structure. Changes are localized to existing modules:
- `src/models/request.py`: Add optional `model` field to `ConversionRequest`
- `src/utils/rate_limiter.py`: Extend `RateLimiter` class with weighted consumption tracking
- `src/services/claude_client.py`: Add model parameter to API calls
- `src/api/handler.py`: Extract and pass model parameter through request flow

## Phase 0: Research Complete

**Status**: ✅ Complete

**Research Document**: [research.md](./research.md)

**Key Decisions**:
1. **Model Identifiers**: Use full Anthropic API identifiers internally, accept user-friendly "haiku"/"sonet" in API
2. **Weighted Rate Limiting**: Extend existing sliding window with floating-point weight tracking
3. **Weight Values**: Haiku=1.0, Sonet=2.0, Budget=10.0 points/minute
4. **Configuration**: Fixed constants in code (no external config needed for single-user scale)

**All NEEDS CLARIFICATION markers resolved**: ✅

## Phase 1: Design Complete

**Status**: ✅ Complete

**Design Artifacts Generated**:
- ✅ [data-model.md](./data-model.md) - Entity definitions and rate limiting logic
- ✅ [contracts/openapi.yaml](./contracts/openapi.yaml) - API contract with model parameter
- ✅ [quickstart.md](./quickstart.md) - Usage guide and examples
- ✅ Agent context updated - Cursor IDE context file updated

**Design Decisions**:
1. **Request Model**: Add optional `model` field to `ConversionRequest` (Pydantic enum validation)
2. **Rate Limiter Extension**: Modify `is_allowed()` to accept model parameter, track weighted consumption
3. **Model Mapping**: Internal mapping from "haiku"/"sonet" to full API identifiers
4. **Backward Compatibility**: Default to "sonet" when model not provided

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation                  | Why Needed         | Simpler Alternative Rejected Because |
| -------------------------- | ------------------ | ------------------------------------ |
| N/A                        | N/A                | N/A                                  |
