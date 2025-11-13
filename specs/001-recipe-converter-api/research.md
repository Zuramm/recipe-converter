# Research: Recipe Converter API

**Date**: 2025-01-27  
**Feature**: Recipe Converter API  
**Purpose**: Resolve technical unknowns and establish best practices for Python serverless implementation

## Research Areas

### 1. Serverless Platform Selection

**Decision**: AWS Lambda with Serverless Framework

**Rationale**:

-   AWS Lambda has native Python 3.11+ support with excellent free tier (1M requests/month free)
-   Serverless Framework provides simple deployment, local testing, and multi-cloud flexibility
-   Constitution requires serverless-only, budget <$5/month (Lambda free tier sufficient)
-   Well-documented, AI-friendly patterns for Claude code generation
-   CloudWatch logging built-in (meets Observable principle)
-   30-second timeout sufficient for recipe conversion (per SC-002)

**Alternatives Considered**:

-   **Vercel**: Limited Python support, primarily Node.js focused
-   **AWS Chalice**: More opinionated, less flexible for custom handlers
-   **Zappa**: Good for existing Flask/Django apps, but overkill for single endpoint
-   **Direct Lambda deployment**: More manual configuration, Serverless Framework simplifies this

**Implementation Notes**:

-   Use `serverless.yml` for configuration
-   Python 3.11 runtime
-   API Gateway integration for HTTP endpoints
-   CloudWatch for structured logging

---

### 2. URL Content Extraction

**Decision**: `requests` + `beautifulsoup4` + `readability-lxml` (or `trafilatura`)

**Rationale**:

-   `requests`: Standard HTTP library, simple and reliable
-   `beautifulsoup4`: Robust HTML parsing, handles malformed HTML
-   `readability-lxml` or `trafilatura`: Extracts main content, removes ads/navigation (better than manual parsing)
-   Lightweight dependencies suitable for Lambda
-   Well-supported, AI-friendly patterns

**Alternatives Considered**:

-   **Manual BeautifulSoup parsing**: More code, less reliable for diverse recipe sites
-   **Selenium/Playwright**: Overkill, too heavy for Lambda, requires headless browser
-   **Specialized recipe extraction APIs**: Adds external dependency, cost, complexity

**Implementation Notes**:

-   Handle timeouts (5-10 seconds max for URL fetch)
-   Handle encoding issues (UTF-8 with fallbacks)
-   Validate URL accessibility before processing
-   Extract text content, preserve structure if possible
-   Handle authentication-required URLs (return error per FR-002)

---

### 3. Tree Structure Validation

**Decision**: Graph-based validation using depth-first search (DFS) for cycle detection and parent counting

**Rationale**:

-   Efficient O(V+E) algorithm for cycle detection
-   Simple to implement and understand
-   Validates all requirements: single root, single parents, no cycles
-   Can be implemented in pure Python, no external dependencies

**Algorithm Approach**:

1. **Index Validation**: Check all `requires` indices are within bounds (0 to len(steps)-1)
2. **Cycle Detection**: Use DFS to detect cycles in dependency graph
3. **Root Validation**: Count nodes with no incoming edges (must be exactly 1)
4. **Parent Validation**: Count incoming edges per node (must be ≤ 1 for each node)

**Alternatives Considered**:

-   **NetworkX library**: Overkill for simple validation, adds dependency
-   **Topological sort**: Validates DAG but doesn't check single root/parent constraints
-   **Manual iteration**: Less efficient, more error-prone

**Implementation Notes**:

-   Build adjacency list from `requires` arrays
-   Use DFS with visited/recursion stack for cycle detection
-   Track in-degree for each node to validate single parent
-   Return detailed error messages for each validation failure type

---

### 4. Claude API Integration

**Decision**: Official `anthropic` Python SDK

**Rationale**:

-   Official SDK maintained by Anthropic
-   Handles authentication, retries, error handling
-   Type hints and good documentation
-   Supports streaming if needed in future
-   Well-integrated with Python async/await patterns

**Alternatives Considered**:

-   **Direct HTTP requests**: More code, manual error handling, less maintainable
-   **Other LLM SDKs**: Not applicable, spec requires Claude API

**Implementation Notes**:

-   Use `Anthropic` client with API key from environment variable
-   Handle rate limits and API errors (return immediately, no retries per FR-003)
-   Use existing prompt from `prompt.sh` as template
-   Support conversation history for retry feedback (per FR-007)
-   Set appropriate `max_tokens` (20000 per existing prompt)
-   Use structured output or JSON mode if available

---

### 5. JSON Schema Validation

**Decision**: `jsonschema` library

**Rationale**:

-   Standard library for JSON Schema validation
-   Supports draft-07 schema (matches recipe.schema.json)
-   Provides detailed error messages for validation failures
-   Lightweight, well-maintained
-   Can be used alongside pydantic for type safety

**Alternatives Considered**:

-   **Pydantic only**: Doesn't support full JSON Schema features, would need custom validation
-   **JSON Schema validators in other languages**: Not applicable for Python

**Implementation Notes**:

-   Load schema from `recipe.schema.json` file
-   Validate LLM response before business rule validation
-   Extract detailed error messages to feed back to LLM
-   Combine with pydantic models for type safety

---

### 6. Type Safety and Validation

**Decision**: Pydantic v2 for models and validation

**Rationale**:

-   Python equivalent of Zod (meets type safety principle)
-   Runtime validation with detailed error messages
-   JSON schema generation support
-   Excellent IDE support and type hints
-   Fast validation performance
-   Well-documented, AI-friendly

**Alternatives Considered**:

-   **dataclasses**: No validation, would need manual validation code
-   **attrs**: Less popular, smaller ecosystem
-   **marshmallow**: More complex, overkill for this use case

**Implementation Notes**:

-   Define Pydantic models for Recipe, Step, Ingredient
-   Use validators for custom business rules (tree structure, index validation)
-   Generate JSON schema from models for documentation
-   Use in API request/response validation

---

### 7. API Framework

**Decision**: Direct Lambda handler (no framework) or minimal FastAPI with Mangum adapter

**Rationale**:

-   Constitution requires simplicity
-   Single endpoint doesn't need full framework
-   Direct handler is simplest, most serverless-native
-   FastAPI+Mangum if we need more structure (optional)

**Alternatives Considered**:

-   **Flask + Serverless WSGI**: Adds complexity, not needed for single endpoint
-   **Django**: Massive overkill
-   **Bare Lambda handler**: Simplest, meets requirements

**Implementation Notes**:

-   Use Lambda event/context directly
-   Parse JSON request body manually or with pydantic
-   Return proper API Gateway response format
-   Handle CORS if needed (simple headers)

---

### 8. Error Handling and Logging

**Decision**: Structured logging with Python `logging` module + CloudWatch

**Rationale**:

-   Python `logging` is standard library, no dependencies
-   CloudWatch automatically captures Lambda logs
-   Structured JSON logging for better parsing
-   Meets Observable principle

**Implementation Notes**:

-   Use structured logging (JSON format)
-   Log all operations: URL extraction, LLM calls, validation, retries
-   Include request ID, timing, error details
-   Return structured error responses per FR-010
-   Error codes: `URL_EXTRACTION_FAILED`, `INVALID_LANGUAGE`, `LLM_API_ERROR`, `VALIDATION_FAILED`, `MAX_RETRIES_EXCEEDED`

---

### 9. Language Validation

**Decision**: Maintain allowlist of supported language codes (ISO 639-1)

**Rationale**:

-   Simple validation before processing (per FR-001)
-   Prevents unnecessary API calls
-   Can be extended easily

**Implementation Notes**:

-   Validate language parameter against allowlist
-   Common languages: en, de, fr, es, it, etc.
-   Return error immediately if invalid (before URL extraction)

---

### 10. Retry Logic with LLM Feedback

**Decision**: Simple loop with conversation history

**Rationale**:

-   Constitution requires simplicity
-   3 retries (4 total attempts) is straightforward
-   Maintain conversation history with Claude API
-   Feed validation errors as user messages

**Implementation Notes**:

-   Keep message history array
-   On validation failure, append error details as user message
-   Request corrected JSON in assistant response
-   Track attempt count, log each retry reason
-   Return error after max retries exceeded

---

## Summary of Technology Choices

| Component          | Technology                        | Rationale                                        |
| ------------------ | --------------------------------- | ------------------------------------------------ |
| Platform           | AWS Lambda + Serverless Framework | Free tier, simple deployment, CloudWatch logging |
| Language           | Python 3.11+                      | User requirement, AI-friendly                    |
| HTTP Client        | requests                          | Standard, simple                                 |
| HTML Parsing       | beautifulsoup4                    | Robust, handles malformed HTML                   |
| Content Extraction | readability-lxml or trafilatura   | Extracts main content automatically              |
| LLM Client         | anthropic SDK                     | Official, well-maintained                        |
| JSON Schema        | jsonschema                        | Standard library, supports draft-07              |
| Type Safety        | pydantic v2                       | Python equivalent of Zod, runtime validation     |
| Validation         | Custom graph algorithms           | Simple, efficient, no dependencies               |
| Logging            | Python logging + CloudWatch       | Standard, automatic in Lambda                    |
| Testing            | pytest + pytest-asyncio           | Standard Python testing                          |

## Resolved Technical Unknowns

✅ Serverless platform: AWS Lambda with Serverless Framework  
✅ URL extraction: requests + beautifulsoup4 + readability-lxml  
✅ Tree validation: Graph-based DFS algorithm  
✅ Claude integration: Official anthropic SDK  
✅ JSON validation: jsonschema library  
✅ Type safety: Pydantic v2  
✅ API structure: Direct Lambda handler (simplest)  
✅ Error handling: Structured logging + CloudWatch  
✅ Language validation: ISO 639-1 allowlist  
✅ Retry logic: Simple loop with conversation history

All technical decisions align with Constitution principles: Simplicity First, AI-Native Development, Observable, Type Safety, and Technical Constraints.
