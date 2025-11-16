# Implementation Plan: Recipe Images

**Branch**: `003-recipe-images` | **Date**: 2025-01-27 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/003-recipe-images/spec.md`

**Note**: This template is filled in by the `/speckit.plan` command. See `.specify/templates/commands/plan.md` for the execution workflow.

## Summary

Extend the Recipe Converter API to automatically identify and include recipe-relevant image URLs in conversion results. The system extracts image URLs from the source webpage HTML, uses Claude AI to determine which images are relevant to the recipe, validates and normalizes the URLs, and includes them in an `images` property in the recipe result. Image extraction failures do not prevent successful recipe conversion.

## Technical Context

**Language/Version**: Python 3.11+ (existing)  
**Primary Dependencies**:
- BeautifulSoup4 (existing, for HTML parsing and image extraction)
- requests (existing, for URL fetching)
- Anthropic SDK (existing, for Claude API integration)
- Pydantic (existing, for type safety and validation)
- urllib.parse (standard library, for URL normalization)

**Storage**: N/A (stateless service, no persistent storage required)  
**Testing**: pytest (existing test infrastructure)  
**Target Platform**: AWS Lambda (serverless, existing infrastructure)  
**Project Type**: single (backend API service)  
**Performance Goals**: 
- Image extraction and identification should not significantly impact conversion time
- Total conversion time remains within 30 seconds for 90% of requests (existing goal)
- Image URL validation and normalization should complete in <1 second

**Constraints**:
- Serverless function timeout: 30 seconds (Lambda limit)
- Single-user scale (<100 recipes/day)
- Budget <$5/month (no additional costs expected)
- Image extraction failures must not prevent recipe conversion
- Must maintain backward compatibility (images property is optional)

**Scale/Scope**:
- Single user, <100 recipes/day
- Existing API endpoints (no new endpoints required)
- Image extraction from HTML during URL extraction phase
- Typically 0-10 images per recipe page

## Constitution Check

_GATE: Must pass before Phase 0 research. Re-check after Phase 1 design._

Verify compliance with Recipe Converter API Constitution principles:

-   **Simplicity First**: ✅ **PASS** - Extend existing URL extraction to also extract image URLs. Use Claude AI (already integrated) to identify relevant images. Simple HTML parsing with BeautifulSoup (already in use). No new infrastructure or complex image processing required.
-   **AI-Native Development**: ✅ **PASS** - Python/BeautifulSoup/Pydantic patterns are AI-friendly. Claude can assist with HTML parsing, URL validation, and prompt engineering for image relevance detection. Well-documented libraries.
-   **Fail Fast**: ✅ **PASS** - Can validate quickly with existing test infrastructure. Iteration plan: extract images → validate URLs → integrate with Claude → add to recipe result. Each step can be tested independently. Image extraction failures are handled gracefully (per FR-009).
-   **Observable**: ✅ **PASS** - Existing logging infrastructure will be extended for image extraction events. All image operations (extraction, validation, AI filtering) will be logged with structured logging. Image extraction failures logged but don't block conversion.
-   **Type Safety**: ✅ **PASS** - Using Pydantic (Python equivalent of Zod) for Recipe model extension. Type hints throughout. Image URLs validated with Pydantic HttpUrl type.
-   **Technical Constraints**: ✅ **PASS** - No additional infrastructure costs. Uses existing dependencies. Serverless only ✅. Single-user scale sufficient ✅. Budget <$5/month met (no additional costs).
-   **Decision Framework**: ✅ **PASS** - All 5 criteria met:
    1. Works for single-user testing? ✅ (HTML parsing and AI filtering work perfectly)
    2. Understandable/debuggable alone? ✅ (BeautifulSoup is well-documented, standard patterns)
    3. Can Claude help build/modify? ✅ (yes, Python/BeautifulSoup is AI-friendly)
    4. Cost near zero? ✅ (no additional costs, uses existing Claude API)
    5. Deploy in <10 minutes? ✅ (serverless framework handles deployment)
-   **Non-Goals**: ✅ **PASS** - No image processing (just URL extraction). No image storage. No image optimization. No multi-tenancy. No HA. All out-of-scope features avoided.

**Violations**: None. All principles met. Design extends existing functionality with minimal complexity.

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
│   └── recipe.py          # Updated: Add images property to Recipe model
├── services/
│   ├── url_extractor.py   # Updated: Add extract_image_urls() function
│   ├── claude_client.py   # Updated: Include image URLs in conversion prompt
│   └── converter.py       # Updated: Extract and pass image URLs to Claude
├── api/
│   └── handler.py         # No changes (uses existing converter service)
└── utils/
    └── schema.py          # Updated: Load updated recipe.schema.json with images property

tests/
├── unit/
│   └── test_image_extraction.py  # NEW: Tests for image extraction logic
└── integration/
    └── test_api.py        # Updated: Add tests for image inclusion in responses

recipe.schema.json         # Updated: Add optional images property
```

**Structure Decision**: Single project structure (matches existing codebase). This feature extends existing files rather than creating new ones:
- `src/models/recipe.py`: Add `images` field to Recipe model
- `src/services/url_extractor.py`: Add `extract_image_urls()` function
- `src/services/claude_client.py`: Update prompt to include image URLs
- `src/services/converter.py`: Integrate image extraction into conversion flow
- `recipe.schema.json`: Add optional `images` property
- `tests/unit/test_image_extraction.py`: New test file for image extraction

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

No violations. All principles met. Design extends existing functionality with minimal complexity.

---

## Post-Phase 1 Re-check

After completing Phase 1 design (data model, contracts, quickstart), all principles remain compliant:

-   **Simplicity First**: ✅ Confirmed - Extends existing URL extraction, reuses BeautifulSoup, no new infrastructure
-   **AI-Native Development**: ✅ Confirmed - Python/BeautifulSoup/Pydantic patterns are well-documented and AI-friendly
-   **Fail Fast**: ✅ Confirmed - Image extraction wrapped in try-except, failures logged but don't block conversion
-   **Observable**: ✅ Confirmed - Image extraction operations logged, failures logged with context
-   **Type Safety**: ✅ Confirmed - Pydantic HttpUrl for image URLs, type hints throughout
-   **Technical Constraints**: ✅ Confirmed - No additional costs, uses existing dependencies, serverless-only
-   **Decision Framework**: ✅ Confirmed - All 5 criteria met
-   **Non-Goals**: ✅ Confirmed - No image processing, no storage, no optimization, just URL extraction

**Status**: ✅ Ready for Phase 2 (task breakdown)
