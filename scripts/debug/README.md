# Debug Scripts

This directory contains debug scripts to help understand each step in the recipe conversion process.

## Overview

The recipe conversion process consists of the following steps:

1. **Language Validation** - Validate the language parameter against supported languages
2. **URL Extraction** - Extract recipe text and images from the recipe URL
3. **Prompt Building** - Build the prompt that will be sent to Claude API
4. **Claude API Call** - Call Claude API to convert the recipe text to structured JSON
5. **JSON Extraction** - Extract JSON from Claude's response (which may include analysis)
6. **JSON Schema Validation** - Validate the JSON against the recipe schema
7. **Index Validation** - Validate that all step indices in `requires` arrays are valid
8. **Tree Structure Validation** - Validate that step dependencies form a valid tree structure
9. **Image Validation** - Validate and normalize image URLs from Claude's response

## Scripts

### `debug_language_validation.py`

Tests language validation step. Shows which languages are valid/invalid.

**Usage:**

```bash
python scripts/debug/debug_language_validation.py
```

**Requirements:** None

---

### `debug_url_extraction.py`

Shows the URL extraction step. Extracts recipe text and images from a recipe URL.

**Usage:**

```bash
python scripts/debug/debug_url_extraction.py
```

**Requirements:** None

**Note:** Uses a hardcoded test URL. Modify the script to test different URLs.

---

### `debug_prompt_building.py`

Shows how the prompt is built before sending to Claude API. Displays the full prompt that will be sent.

**Usage:**

```bash
python scripts/debug/debug_prompt_building.py
```

**Requirements:** None

---

### `debug_claude_api_call.py`

Shows the Claude API call step. Makes an actual API call to Claude and shows the response.

**Usage:**

```bash
export ANTHROPIC_API_KEY=your_key_here
python scripts/debug/debug_claude_api_call.py
```

**Requirements:**

-   `ANTHROPIC_API_KEY` environment variable must be set

---

### `debug_json_extraction.py`

Shows the JSON extraction step. Extracts JSON from Claude's response and validates it.

**Usage:**

```bash
export ANTHROPIC_API_KEY=your_key_here
python scripts/debug/debug_json_extraction.py
```

**Requirements:**

-   `ANTHROPIC_API_KEY` environment variable must be set

---

### `debug_json_schema_validation.py`

Shows the JSON schema validation step. Validates the extracted JSON against the recipe schema.

**Usage:**

```bash
export ANTHROPIC_API_KEY=your_key_here
python scripts/debug/debug_json_schema_validation.py
```

**Requirements:**

-   `ANTHROPIC_API_KEY` environment variable must be set

---

### `debug_index_validation.py`

Shows the index validation step. Validates that all step indices in `requires` arrays are within bounds.

**Usage:**

```bash
export ANTHROPIC_API_KEY=your_key_here
python scripts/debug/debug_index_validation.py
```

**Requirements:**

-   `ANTHROPIC_API_KEY` environment variable must be set

---

### `debug_tree_structure_validation.py`

Shows the tree structure validation step. Validates that step dependencies form a valid tree (single root, no cycles, single parents).

**Usage:**

```bash
export ANTHROPIC_API_KEY=your_key_here
python scripts/debug/debug_tree_structure_validation.py
```

**Requirements:**

-   `ANTHROPIC_API_KEY` environment variable must be set

**Note:** This script also displays a visual representation of the dependency tree.

---

### `debug_image_validation.py`

Shows the image validation step. Validates and normalizes image URLs from Claude's response.

**Usage:**

```bash
export ANTHROPIC_API_KEY=your_key_here
python scripts/debug/debug_image_validation.py
```

**Requirements:**

-   `ANTHROPIC_API_KEY` environment variable must be set

---

## Other Scripts

### `debug_extraction.py` (moved from root)

Original debug script that shows URL extraction, prompt building, and what would be sent to Claude.

**Usage:**

```bash
python scripts/debug/debug_extraction.py
```

**Requirements:** None

---

### `clear_recipe_cache.py` (moved from root)

Script to clear recipe cache (DynamoDB jobs table).

**Usage:**

```bash
# Clear all jobs (with confirmation)
python scripts/debug/clear_recipe_cache.py

# Clear specific job by ID
python scripts/debug/clear_recipe_cache.py <job_id>
```

**Requirements:**

-   `JOBS_TABLE_NAME` environment variable must be set
-   AWS credentials configured

---

## Running All Steps Sequentially

To see the full process, you can run the scripts in order:

```bash
# Step 1: Language validation
python scripts/debug/debug_language_validation.py

# Step 2: URL extraction
python scripts/debug/debug_url_extraction.py

# Step 3: Prompt building
python scripts/debug/debug_prompt_building.py

# Step 4: Claude API call (requires API key)
export ANTHROPIC_API_KEY=your_key_here
python scripts/debug/debug_claude_api_call.py

# Step 5: JSON extraction (requires API key)
python scripts/debug/debug_json_extraction.py

# Step 6: JSON schema validation (requires API key)
python scripts/debug/debug_json_schema_validation.py

# Step 7: Index validation (requires API key)
python scripts/debug/debug_index_validation.py

# Step 8: Tree structure validation (requires API key)
python scripts/debug/debug_tree_structure_validation.py

# Step 9: Image validation (requires API key)
python scripts/debug/debug_image_validation.py
```

## Customizing Test URLs

Most scripts use a hardcoded test URL. To test with a different URL, edit the script and change the `url` variable at the top of the `main()` function.
