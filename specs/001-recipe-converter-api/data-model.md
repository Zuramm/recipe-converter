# Data Model: Recipe Converter API

**Date**: 2025-01-27  
**Feature**: Recipe Converter API

## Overview

The Recipe Converter API is a stateless service with no persistent storage. All data models represent request/response structures and in-memory processing. The service converts recipe URLs into structured JSON format according to the recipe schema.

## Entities

### Recipe

Represents a complete cooking recipe with structured information.

**Fields**:
- `id` (string, required): Unique identifier for the recipe, provided by client
- `name` (string, required): The name of the recipe
- `description` (string, required): A brief description of the recipe
- `preparationDuration` (string, required): Active working time in ISO 8601 duration format (e.g., "PT10M")
- `cookingDuration` (string, required): Total cooking time including preparation in ISO 8601 duration format
- `sourceName` (string, optional): Name of the source (if available)
- `sourceUrl` (string, required): The provided source URL for the recipe (must be valid URL)
- `ingredients` (array[Ingredient], required): Consolidated list of all unique ingredients used in the recipe
- `steps` (array[Step], required): Array of step objects outlining the cooking process

**Validation Rules**:
- All required fields must be present
- `preparationDuration` and `cookingDuration` must be valid ISO 8601 duration strings
- `sourceUrl` must be a valid URL format
- `steps` array must form a valid tree structure (see Step entity)
- All step `requires` indices must be valid (within bounds of steps array)

**State Transitions**: N/A (stateless service, no state persistence)

---

### Step

Represents a single cooking operation within a recipe.

**Fields**:
- `title` (string, required): Operation name (Cut, Wash, Add, Mix, Cook, etc.) in the target language
- `note` (string, required): Additional details like duration, technique, or important tips in the target language
- `ingredients` (array[Ingredient], required): Array of ingredient objects used in this specific step
- `utensils` (array[string], required): Array of tools/equipment needed for this step
- `requires` (array[integer], required): Array of 0-based step indices that must be completed before this step

**Validation Rules**:
- `requires` array must contain valid indices (0 to len(steps)-1)
- Steps must form a valid tree structure:
  - **Single root**: Exactly one step must have an empty `requires` array (no dependencies)
  - **Single parents**: Each step (except root) must appear in exactly one other step's `requires` array
  - **No cycles**: The dependency graph must be acyclic (no circular dependencies)
- All indices in `requires` must be valid (within bounds of the steps array)

**Relationships**:
- Each step can depend on zero or more other steps (via `requires` array)
- Steps form a directed acyclic graph (DAG) that must be a tree (single root, single parents)

**State Transitions**: N/A (stateless service)

---

### Ingredient

Represents a recipe ingredient with name and amount information.

**Fields**:
- `name` (string, required): Name of the ingredient
- `amount` (object | null, required): 
  - If object: `{value: number, unit: string}` where unit must be "Piece", "Gram", or "Liter"
  - If null: Represents "to taste" or unspecified amount

**Validation Rules**:
- `name` must be non-empty string
- If `amount` is object:
  - `value` must be a positive number
  - `unit` must be one of: "Piece", "Gram", "Liter"
- If `amount` is null, ingredient is considered "to taste"

**Relationships**:
- Ingredients appear in the root `ingredients` array (consolidated list)
- Ingredients also appear in individual step `ingredients` arrays (step-specific usage)

**State Transitions**: N/A (stateless service)

---

### ValidationError

Represents a detected issue with the recipe structure that prevents acceptance.

**Fields** (for error reporting):
- `type` (string): Error type - one of:
  - `JSON_SCHEMA_ERROR`: Response is not valid JSON or doesn't match schema
  - `INVALID_INDEX`: Step `requires` array contains invalid index
  - `MULTIPLE_ROOTS`: More than one step has empty `requires` array
  - `SHARED_PARENT`: A step appears in multiple `requires` arrays
  - `CYCLE_DETECTED`: Dependency graph contains a cycle
  - `NO_ROOT`: No step has empty `requires` array
- `message` (string): Human-readable error message
- `details` (object, optional): Additional error context (e.g., invalid index value, cycle path)

**Usage**:
- Generated during validation phase
- Fed back to LLM for correction (per FR-007)
- Included in error responses when max retries exceeded (per FR-010)

---

### ConversionRequest

Represents the input to the conversion endpoint.

**Fields**:
- `url` (string, required): Recipe URL to extract and convert
- `id` (string, required): Unique identifier for the recipe
- `language` (string, required): Target language code (ISO 639-1, e.g., "en", "de", "fr")

**Validation Rules**:
- `url` must be a valid URL format
- `id` must be non-empty string
- `language` must be in allowlist of supported languages (validated before processing per FR-001)

---

### ConversionResponse

Represents the successful output from the conversion endpoint.

**Fields**:
- `recipe` (Recipe, required): The validated recipe object matching the schema

---

### ErrorResponse

Represents an error response from the conversion endpoint.

**Fields**:
- `error` (object, required):
  - `code` (string, required): Error code (e.g., "URL_EXTRACTION_FAILED", "INVALID_LANGUAGE", "LLM_API_ERROR", "VALIDATION_FAILED", "MAX_RETRIES_EXCEEDED")
  - `message` (string, required): Human-readable error message
  - `details` (object, optional): Additional error context

**Error Codes**:
- `INVALID_LANGUAGE`: Language parameter is invalid or unsupported
- `URL_EXTRACTION_FAILED`: Failed to extract content from URL (inaccessible, non-recipe content, authentication required)
- `LLM_API_ERROR`: Claude API is unavailable or returned an error (unrecoverable)
- `VALIDATION_FAILED`: Recipe failed validation after max retries
- `MAX_RETRIES_EXCEEDED`: Validation failed after 3 retries (4 total attempts)

---

## Data Flow

1. **Request**: Client sends `ConversionRequest` with URL, ID, and language
2. **Language Validation**: System validates language parameter (return error if invalid)
3. **URL Extraction**: System extracts recipe text from URL (return error if fails)
4. **LLM Conversion**: System sends recipe text to Claude API with conversion prompt
5. **Validation**: System validates LLM response:
   - JSON schema validation (jsonschema)
   - Index validation (all requires indices valid)
   - Tree structure validation (single root, single parents, no cycles)
6. **Retry Logic**: If validation fails and retries available:
   - Feed validation errors to LLM
   - Request corrected response
   - Repeat validation (up to 3 retries)
7. **Response**: Return `ConversionResponse` with validated recipe, or `ErrorResponse` if failed

---

## Validation Logic Details

### Tree Structure Validation Algorithm

1. **Index Validation**:
   ```python
   for step_idx, step in enumerate(steps):
       for req_idx in step.requires:
           if req_idx < 0 or req_idx >= len(steps):
               return ValidationError(INVALID_INDEX, ...)
   ```

2. **Build Dependency Graph**:
   - Create adjacency list from `requires` arrays
   - Track in-degree (number of incoming edges) for each node

3. **Root Validation**:
   - Count steps with empty `requires` array
   - Must be exactly 1 (single root)

4. **Parent Validation**:
   - For each step, count how many other steps reference it in their `requires` array
   - Each step (except root) must appear in exactly one `requires` array (single parent)

5. **Cycle Detection**:
   - Use depth-first search (DFS) with recursion stack
   - If node is visited and in recursion stack → cycle detected

### Example Valid Tree

```
Step 0 (root): requires []
Step 1: requires [0]
Step 2: requires [0]
Step 3: requires [1]
Step 4: requires [2]
```

Tree structure:
```
    0
   / \
  1   2
  |   |
  3   4
```

### Example Invalid Trees

**Multiple Roots**: Steps 0 and 1 both have `requires []`
**Shared Parent**: Step 2 appears in both Step 1's and Step 3's `requires` arrays
**Cycle**: Step 0 requires [1], Step 1 requires [0] (circular dependency)

---

## Pydantic Models

Models will be defined in `src/models/`:

- `recipe.py`: Recipe, Step, Ingredient models
- `request.py`: ConversionRequest model
- `response.py`: ConversionResponse, ErrorResponse models
- `validation.py`: ValidationError model

All models use Pydantic v2 for runtime validation and type safety.

