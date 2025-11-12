# Implementation Plan: Recipe Converter API

**Branch**: `001-recipe-converter-api` | **Date**: 2025-01-27 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/001-recipe-converter-api/spec.md`

**Note**: This template is filled in by the `/speckit.plan` command. See `.specify/templates/commands/plan.md` for the execution workflow.

## Summary

A serverless Python backend service that converts recipe URLs into structured JSON format using the Claude API. The service extracts recipe content from URLs, sends it to Claude for conversion, validates the response against a JSON schema and custom business rules (step tree structure, index validation), and retries with error feedback up to 3 times if validation fails.

## Technical Context

**Language/Version**: Python 3.11+  
**Primary Dependencies**:

-   FastAPI or Flask (for API framework if using serverless framework that supports it, or AWS Lambda handler directly)
-   Anthropic SDK (for Claude API integration)
-   jsonschema (for JSON schema validation)
-   requests + beautifulsoup4 or similar (for URL content extraction)
-   pydantic (for type safety and validation, Python equivalent of Zod)

**Storage**: N/A (stateless service, no persistent storage required)  
**Testing**: pytest with pytest-asyncio (if async) or pytest with mocking  
**Target Platform**: AWS Lambda (serverless) or Vercel Serverless Functions (if Python support available)  
**Project Type**: single (backend API service)  
**Performance Goals**: Complete conversion within 30 seconds for 90% of requests (per SC-002)  
**Constraints**:

-   Serverless function timeout (typically 30 seconds max)
-   Single-user scale (<100 recipes/day)
-   Budget <$5/month
-   Must handle validation retries (up to 3 retries, 4 total attempts)

**Scale/Scope**:

-   Single user, <100 recipes/day
-   Single API endpoint (POST /convert)
-   No authentication or multi-tenancy required

## Constitution Check

_GATE: Must pass before Phase 0 research. Re-check after Phase 1 design._

Verify compliance with Recipe Converter API Constitution principles:

-   **Simplicity First**: ✅ Yes - Single serverless function, stateless, minimal dependencies. No database, queues, or complex infrastructure.
-   **AI-Native Development**: ✅ Yes - Python is well-supported by Claude for code generation. Standard patterns (FastAPI/Lambda handlers) are AI-friendly.
-   **Fail Fast**: ✅ Yes - Validation happens immediately, errors returned quickly. Can iterate on validation logic based on real failures.
-   **Observable**: ✅ Yes - All operations (URL extraction, LLM calls, validation, retries) will be logged with structured logging. Serverless platform logs (CloudWatch/Vercel) accessible.
-   **Type Safety**: ⚠️ **VIOLATION** - Constitution specifies TypeScript/Zod, but user requirement is Python. Using Python with pydantic provides equivalent type safety and runtime validation. See Complexity Tracking.
-   **Technical Constraints**: ✅ Yes - Serverless only (AWS Lambda or Vercel), budget <$5/month (free tiers sufficient), single-user scale (<100 recipes/day).
-   **Decision Framework**: ✅ Yes -

1. Works for single-user testing ✅
2. Understandable/debuggable alone ✅
3. Claude can help build it ✅
4. Cost near zero (free tiers) ✅
5. Deployable in <10 minutes (serverless) ✅

-   **Non-Goals**: ✅ Yes - No multi-tenancy, no HA, simple retry mechanism (3 retries is acceptable per spec), no WebSockets, no image processing, no recommendation engine.

**Violations**: See Complexity Tracking table below.

### Post-Phase 1 Re-check

After completing Phase 1 design (data model, contracts, quickstart), all principles remain compliant:

-   **Simplicity First**: ✅ Confirmed - Direct Lambda handler, simple service structure, no unnecessary abstractions
-   **AI-Native Development**: ✅ Confirmed - Python patterns are well-documented and AI-friendly. Pydantic models, standard libraries, clear structure
-   **Fail Fast**: ✅ Confirmed - Validation happens immediately, clear error messages, retry logic is simple loop
-   **Observable**: ✅ Confirmed - Structured logging planned, CloudWatch integration automatic, all operations logged
-   **Type Safety**: ⚠️ **VIOLATION** (justified) - Python + Pydantic provides equivalent type safety to TypeScript/Zod
-   **Technical Constraints**: ✅ Confirmed - AWS Lambda free tier sufficient, serverless-only, single-user scale
-   **Decision Framework**: ✅ Confirmed - All 5 criteria met
-   **Non-Goals**: ✅ Confirmed - No out-of-scope features included

**Status**: ✅ Ready for Phase 2 (task breakdown)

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
├── models/              # Pydantic models for Recipe, Step, Ingredient
├── services/
│   ├── url_extractor.py    # Extract recipe content from URLs
│   ├── claude_client.py    # Claude API integration
│   ├── validator.py        # JSON schema and business rule validation
│   └── converter.py        # Main conversion orchestration logic
├── api/
│   └── handler.py          # Serverless function handler (Lambda/Vercel)
└── utils/
    └── logging.py          # Structured logging setup

tests/
├── unit/
│   ├── test_validator.py
│   ├── test_url_extractor.py
│   └── test_converter.py
├── integration/
│   └── test_api.py         # Integration tests with mocked Claude API
└── fixtures/
    └── sample_recipes.json

# Serverless configuration
serverless.yml              # If using Serverless Framework
# OR
vercel.json                 # If using Vercel
# OR
template.yaml               # If using AWS SAM

requirements.txt            # Python dependencies
```

**Structure Decision**: Single project structure (Option 1) - backend API service only. Simple flat structure with clear separation: models, services, API handler, and tests. Serverless configuration at root level.

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation                    | Why Needed                                                                                                                                               | Simpler Alternative Rejected Because                                                                                                                                                       |
| ---------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| Python instead of TypeScript | User requirement explicitly specifies Python. Python with pydantic provides equivalent type safety (runtime validation, IDE support, schema generation). | TypeScript/Zod would require rewriting existing Python ecosystem knowledge and doesn't meet user's stated technology preference. Python is equally AI-friendly for Claude code generation. |
