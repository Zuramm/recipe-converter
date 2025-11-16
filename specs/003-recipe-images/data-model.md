# Data Model: Recipe Images

**Date**: 2025-01-27  
**Feature**: Recipe Images

## Overview

This feature extends the existing Recipe Converter API data model to include recipe-relevant image URLs. The Recipe entity is extended with an optional `images` property containing an array of image URLs. Image URLs are extracted from the source webpage HTML, validated, normalized, and filtered by Claude AI to identify only recipe-relevant images.

## Entities

### Recipe (Extended)

Represents a complete cooking recipe with structured information, now including optional image URLs.

**Fields** (existing fields unchanged):
- `id` (string, required): Unique identifier for the recipe, provided by client
- `name` (string, required): The name of the recipe
- `description` (string, required): A brief description of the recipe
- `preparationDuration` (string, required): Active working time in ISO 8601 duration format (e.g., "PT10M")
- `cookingDuration` (string, required): Total cooking time including preparation in ISO 8601 duration format
- `sourceName` (string, optional): Name of the source (if available)
- `sourceUrl` (string, required): The provided source URL for the recipe (must be valid URL)
- `ingredients` (array[Ingredient], required): Consolidated list of all unique ingredients used in the recipe
- `steps` (array[Step], required): Array of step objects outlining the cooking process

**New Fields**:
- `images` (array[string], optional): Array of image URLs relevant to the recipe. Each URL must be a valid HTTP/HTTPS URL pointing to an image resource. URLs are absolute (relative URLs converted to absolute using sourceUrl as base). Duplicate URLs are removed.

**Validation Rules**:
- All existing validation rules apply
- If `images` is present, it must be an array
- Each URL in `images` array must be a valid URL format (validated using Pydantic HttpUrl)
- All URLs in `images` array must be absolute (no relative URLs)
- No duplicate URLs in `images` array (deduplication applied)
- `images` property is optional - if not present or empty, recipe is still valid

**State Transitions**: N/A (stateless service, no state persistence)

---

### Image URL

Represents a single image URL that is relevant to the recipe.

**Fields**:
- URL string (required): Valid HTTP/HTTPS URL pointing to an image resource

**Validation Rules**:
- Must be valid URL format (validated using Pydantic HttpUrl type)
- Must be absolute URL (relative URLs converted to absolute using sourceUrl as base)
- Should point to an image resource (jpg, png, gif, webp, etc.) - validation may check file extension or Content-Type

**Relationships**:
- Appears in Recipe `images` array
- Source URL used as base for relative URL conversion

**State Transitions**: N/A (stateless service)

---

### Image Extraction Result

Represents the result of extracting image URLs from webpage HTML (internal data structure, not part of API response).

**Fields**:
- `raw_urls` (array[string]): All image URLs extracted from HTML (src and srcset attributes)
- `normalized_urls` (array[string]): URLs after normalization (relative to absolute conversion)
- `validated_urls` (array[string]): URLs after format validation
- `deduplicated_urls` (array[string]): Final list of unique URLs

**Usage**:
- Internal data structure during image extraction process
- Not exposed in API responses
- Used to pass image URLs to Claude AI for relevance filtering

---

## Data Flow

1. **URL Extraction Phase**:
   - Fetch webpage HTML from source URL
   - Parse HTML with BeautifulSoup
   - Extract all `<img>` tags
   - Collect URLs from `src` and `srcset` attributes
   - Normalize relative URLs to absolute using sourceUrl as base
   - Validate URL format
   - Deduplicate URLs
   - Result: List of candidate image URLs

2. **Claude AI Filtering**:
   - Pass candidate image URLs to Claude in conversion prompt
   - Claude analyzes recipe context (name, ingredients, steps) and image URLs
   - Claude identifies which images are relevant (finished dish, ingredients, cooking steps)
   - Claude filters out irrelevant images (ads, navigation, social media buttons)
   - Claude returns relevant image URLs in `images` array in recipe JSON

3. **Validation and Normalization**:
   - Validate all URLs in `images` array using Pydantic HttpUrl
   - Ensure all URLs are absolute (re-normalize if needed)
   - Deduplicate URLs (in case Claude returns duplicates)
   - Result: Final list of validated, normalized, unique image URLs

4. **Recipe Response**:
   - Include `images` array in Recipe object
   - If no images found or extraction failed, `images` is empty array or omitted
   - Recipe conversion succeeds regardless of image extraction success/failure

---

## Validation Logic Details

### Image URL Extraction

1. **HTML Parsing**:
   ```python
   soup = BeautifulSoup(html_content, 'html.parser')
   img_tags = soup.find_all('img')
   ```

2. **URL Collection**:
   - Extract `src` attribute from each `<img>` tag
   - Parse `srcset` attribute (format: "url1 1x, url2 2x" or "url1 200w, url2 400w")
   - Collect all URLs into list

3. **Normalization**:
   - Convert relative URLs to absolute using `urllib.parse.urljoin(source_url, relative_url)`
   - Handle edge cases: protocol-relative URLs (//example.com/image.jpg), fragment-only URLs

4. **Validation**:
   - Validate URL format using Pydantic HttpUrl type
   - Filter out invalid URLs (log warning, don't fail)

5. **Deduplication**:
   - Remove duplicate URLs (case-sensitive comparison)
   - Preserve order (first occurrence kept)

### Image Relevance Filtering (Claude AI)

Claude AI receives:
- Recipe text content
- Recipe name, ingredients, steps
- List of candidate image URLs
- Source URL context

Claude AI task:
- Identify images relevant to recipe (finished dish, ingredients, cooking steps)
- Filter out irrelevant images (ads, navigation icons, author photos, social media buttons)
- Return only relevant image URLs in `images` array

Prompt guidance:
- "Identify images relevant to the recipe (finished dish, ingredients, cooking steps)"
- "Exclude ads, navigation icons, author photos, social media buttons"
- "Include image URLs in the `images` array in the JSON response"

---

## Pydantic Models

Models will be updated in `src/models/recipe.py`:

```python
from typing import List, Optional
from pydantic import BaseModel, Field, HttpUrl

class Recipe(BaseModel):
    # ... existing fields ...
    images: Optional[List[HttpUrl]] = Field(
        default_factory=list,
        description="Array of image URLs relevant to the recipe"
    )
```

**Changes**:
- Add `images` field to Recipe model
- Type: `Optional[List[HttpUrl]]`
- Default: empty list (using `default_factory=list`)
- Validation: Pydantic HttpUrl ensures valid URL format

---

## JSON Schema Updates

The `recipe.schema.json` file will be updated to include `images` property:

```json
{
  "properties": {
    // ... existing properties ...
    "images": {
      "type": "array",
      "description": "Array of image URLs relevant to the recipe",
      "items": {
        "type": "string",
        "format": "url"
      }
    }
  }
}
```

**Changes**:
- Add `images` property (optional, not in `required` array)
- Type: array of strings
- Format: URL format validation
- Backward compatible: existing recipes without `images` are still valid

---

## Error Handling

### Image Extraction Failures

- **HTML parsing errors**: Log warning, continue with empty images array
- **URL normalization errors**: Log warning, skip invalid URLs, continue with valid ones
- **URL validation errors**: Log warning, filter out invalid URLs, continue with valid ones
- **Claude AI doesn't return images**: Default to empty array, don't fail validation

**Principle**: Image extraction failures must never prevent recipe conversion from succeeding (per FR-009).

---

## Example Data

### Recipe with Images

```json
{
  "id": "recipe123",
  "name": "Chocolate Chip Cookies",
  "description": "Classic homemade chocolate chip cookies",
  "preparationDuration": "PT15M",
  "cookingDuration": "PT25M",
  "sourceName": "Example Recipes",
  "sourceUrl": "https://example.com/recipes/chocolate-chip-cookies",
  "images": [
    "https://example.com/images/cookies-finished.jpg",
    "https://example.com/images/cookies-ingredients.jpg",
    "https://cdn.example.com/recipes/cookies-step1.jpg"
  ],
  "ingredients": [...],
  "steps": [...]
}
```

### Recipe without Images

```json
{
  "id": "recipe456",
  "name": "Simple Salad",
  "description": "Basic green salad",
  "preparationDuration": "PT5M",
  "cookingDuration": "PT0M",
  "sourceName": "Example Recipes",
  "sourceUrl": "https://example.com/recipes/simple-salad",
  "images": [],
  "ingredients": [...],
  "steps": [...]
}
```

### Recipe with Images Omitted (Backward Compatible)

```json
{
  "id": "recipe789",
  "name": "Old Recipe",
  "description": "Recipe from before images feature",
  "preparationDuration": "PT10M",
  "cookingDuration": "PT20M",
  "sourceName": "Example Recipes",
  "sourceUrl": "https://example.com/recipes/old-recipe",
  "ingredients": [...],
  "steps": [...]
}
```

Note: Recipe without `images` property is still valid (backward compatibility).

