# Implementation Tasks: Recipe Images

**Branch**: `003-recipe-images` | **Date**: 2025-01-27 | **Spec**: [spec.md](./spec.md) | **Plan**: [plan.md](./plan.md)

## Summary

This feature extends the Recipe Converter API to automatically identify and include recipe-relevant image URLs in conversion results. The implementation extends existing files with minimal changes, maintaining backward compatibility.

**Total Tasks**: 22  
**User Story 1 (P1)**: 10 tasks  
**User Story 2 (P2)**: 3 tasks  
**Polish**: 2 tasks

## Dependencies

```
Phase 2 (Foundational) → Phase 3 (US1) → Phase 4 (US2) → Phase 5 (Polish)
```

**Story Completion Order**:

1. **US1** (P1): Include Recipe Images in Conversion Result - Must complete first
2. **US2** (P2): Validate Image URLs - Builds on US1, ensures URL quality

**Parallel Opportunities**:

-   Image extraction function and Recipe model update can be done in parallel (different files)
-   Unit tests can be written in parallel with implementation
-   Schema update and model update can be done in parallel

## Implementation Strategy

**MVP Scope**: User Story 1 (P1) - Include Recipe Images in Conversion Result

-   This delivers the core functionality: extracting images and including them in results
-   URL validation (US2) is already partially implemented in US1, but can be enhanced

**Incremental Delivery**:

1. **Phase 2**: Implement foundational image extraction and URL handling
2. **Phase 3**: Integrate with Claude and Recipe model (US1 - MVP)
3. **Phase 4**: Enhance validation and edge cases (US2)
4. **Phase 5**: Polish, documentation, final testing

---

## Phase 1: Setup

**Goal**: Prepare development environment and verify prerequisites

-   [x] T001 Verify existing codebase structure matches plan.md expectations
-   [x] T002 Verify all required dependencies are installed (BeautifulSoup4, requests, Anthropic SDK, Pydantic)
-   [x] T003 Create feature branch `003-recipe-images` if not already created

---

## Phase 2: Foundational Tasks

**Goal**: Implement core image extraction and URL handling functionality that all user stories depend on

**Independent Test**: Image extraction function can extract URLs from HTML, normalize relative URLs, validate format, and deduplicate.

-   [x] T004 [P] Implement `extract_image_urls()` function in `src/services/url_extractor.py` that extracts all `<img>` tags from HTML, collects URLs from `src` and `srcset` attributes, and parses `srcset` format
-   [x] T005 [P] Implement URL normalization logic in `src/services/url_extractor.py` using `urllib.parse.urljoin()` to convert relative URLs to absolute URLs using source URL as base
-   [x] T006 [P] Implement URL validation logic in `src/services/url_extractor.py` using Pydantic `HttpUrl` type to validate URL format, filtering out invalid URLs with logging
-   [x] T007 [P] Implement URL deduplication logic in `src/services/url_extractor.py` to remove duplicate URLs while preserving order (first occurrence kept)

---

## Phase 3: User Story 1 - Include Recipe Images in Conversion Result (P1)

**Goal**: Automatically identify and include recipe-relevant image URLs in conversion results

**Independent Test**: Convert a recipe from a URL that contains recipe images, and verify the result includes an images property with relevant image URLs. Test with URLs that have no images, multiple images, and mix of relevant/irrelevant images.

**Acceptance Criteria**:

1. ✅ Recipe URL with relevant images → result includes images property with relevant URLs
2. ✅ Recipe URL with multiple recipe images → all relevant URLs included
3. ✅ Recipe URL with no images → empty images array or omitted property
4. ✅ Recipe URL with mixed images → only relevant images included, irrelevant filtered out

-   [x] T008 [P] [US1] Update Recipe model in `src/models/recipe.py` to add optional `images: Optional[List[HttpUrl]]` field with `Field(default_factory=list, description="Array of image URLs relevant to the recipe")`
-   [x] T009 [US1] Integrate image extraction into `extract_recipe_content()` flow in `src/services/url_extractor.py` by fetching HTML, extracting images using `extract_image_urls()`, and handling extraction failures gracefully (log warning, return empty list)
-   [x] T010 [US1] Update `_build_conversion_prompt()` in `src/services/claude_client.py` to accept `image_urls: List[str]` parameter and include image URLs section in prompt with guidance to identify relevant images and exclude irrelevant ones
-   [x] T011 [US1] Update `convert_recipe()` method in `src/services/claude_client.py` to accept and pass `image_urls` parameter to `_build_conversion_prompt()`
-   [x] T012 [US1] Update `convert_recipe_with_feedback()` method in `src/services/claude_client.py` to accept and pass `image_urls` parameter to `_build_conversion_prompt()`
-   [x] T013 [US1] Update `convert_recipe()` function in `src/services/converter.py` to extract image URLs during URL extraction phase, pass them to Claude API calls, and handle extraction failures gracefully (per FR-009)
-   [x] T014 [US1] Update recipe parsing logic in `src/services/converter.py` to handle optional `images` property from Claude response, defaulting to empty list if not present
-   [x] T015 [US1] Update `recipe.schema.json` to add optional `images` property (type: array, items: string with format: url) without adding it to required fields array
-   [x] T016 [P] [US1] Create unit tests in `tests/unit/test_image_extraction.py` for `extract_image_urls()` function covering: absolute URLs, relative URLs, srcset parsing, deduplication, invalid URL filtering, empty HTML, missing img tags
-   [x] T017 [US1] Update integration tests in `tests/integration/test_api.py` to verify images property is included in conversion responses, test with recipes that have images and without images

---

## Phase 4: User Story 2 - Validate Image URLs (P2)

**Goal**: Ensure all image URLs in results are valid, normalized, and deduplicated

**Independent Test**: Verify that all URLs in the images array are valid URL format, relative URLs are converted to absolute, and duplicate URLs are removed.

**Acceptance Criteria**:

1. ✅ All URLs in images array are valid URL format
2. ✅ Relative URLs converted to absolute using source URL as base
3. ✅ Duplicate URLs removed, each unique URL appears only once

-   [x] T018 [US2] Add validation in `src/services/converter.py` after parsing Claude response to re-validate and re-normalize image URLs from `images` array, ensuring all are absolute and valid (per FR-003, FR-004)
-   [x] T019 [US2] Add deduplication step in `src/services/converter.py` after parsing Claude response to remove any duplicate URLs from `images` array (per FR-005)
-   [x] T020 [P] [US2] Add unit tests in `tests/unit/test_image_extraction.py` for URL validation edge cases: protocol-relative URLs (//example.com), fragment-only URLs, malformed URLs, very long URLs

---

## Phase 5: Polish & Cross-Cutting Concerns

**Goal**: Final testing, documentation, and edge case handling

-   [x] T021 Update logging in `src/services/url_extractor.py` and `src/services/converter.py` to include image extraction events (count of images found, extraction failures, validation warnings)
-   [x] T022 Verify backward compatibility: test that recipes without images property still validate correctly, existing API responses work unchanged, schema allows optional images property

---

## Parallel Execution Examples

### Example 1: Foundational Tasks (Phase 2)

```bash
# These can be done in parallel (different functions in same file, but independent)
T004: extract_image_urls() implementation
T005: URL normalization logic
T006: URL validation logic
T007: URL deduplication logic
```

### Example 2: Model and Schema Updates (Phase 3)

```bash
# These can be done in parallel (different files)
T008: Update Recipe model
T015: Update recipe.schema.json
```

### Example 3: Tests and Implementation (Phase 3)

```bash
# Tests can be written in parallel with implementation
T016: Write unit tests for image extraction
T013: Implement converter integration
```

---

## Task Validation Checklist

-   ✅ All tasks have checkboxes `- [ ]`
-   ✅ All tasks have sequential IDs (T001-T022)
-   ✅ All user story tasks have [US1] or [US2] labels
-   ✅ All parallelizable tasks marked with [P]
-   ✅ All tasks include specific file paths
-   ✅ Tasks organized by user story priority
-   ✅ Dependencies clearly documented
-   ✅ Independent test criteria provided for each story
-   ✅ MVP scope identified (US1)

---

## Notes

-   **Backward Compatibility**: The `images` property is optional. Recipes without images are still valid.
-   **Error Handling**: Image extraction failures must never prevent recipe conversion (per FR-009). All extraction code wrapped in try-except.
-   **Testing**: Focus on unit tests for image extraction logic, integration tests for end-to-end flow.
-   **Performance**: Image extraction should complete in <1 second and not significantly impact conversion time.
