# Research: Recipe Images

**Date**: 2025-01-27  
**Feature**: Recipe Images  
**Plan**: [plan.md](./plan.md)

## Research Questions

### 1. How to extract image URLs from HTML using BeautifulSoup?

**Decision**: Extract all `<img>` tags from HTML, collect `src` and `srcset` attributes, and parse `srcset` for responsive images.

**Rationale**: 
- BeautifulSoup is already in use for text extraction
- Standard HTML parsing approach
- `srcset` attribute contains multiple image URLs for responsive images
- Need to handle both absolute and relative URLs

**Alternatives considered**:
- Using regex to find image URLs: Rejected - less reliable, doesn't handle HTML structure
- Using specialized image extraction libraries: Rejected - adds unnecessary dependency, BeautifulSoup is sufficient
- Extracting only from main content area: Considered - but recipe images may be in sidebar or header, so extract all and let AI filter

**Implementation approach**:
```python
# Extract all img tags
soup = BeautifulSoup(html_content, 'html.parser')
images = soup.find_all('img')

# Collect URLs from src and srcset
image_urls = []
for img in images:
    if img.get('src'):
        image_urls.append(img['src'])
    if img.get('srcset'):
        # Parse srcset: "url1 1x, url2 2x" or "url1 200w, url2 400w"
        srcset = img['srcset']
        for entry in srcset.split(','):
            url = entry.strip().split()[0]  # Get URL before descriptor
            image_urls.append(url)
```

### 2. How to use Claude AI to identify relevant recipe images?

**Decision**: Extend the Claude conversion prompt to include image URLs and ask Claude to identify which images are relevant to the recipe. Include image URLs in the prompt context along with recipe text.

**Rationale**:
- Claude already has context about the recipe (name, ingredients, steps)
- Claude can understand semantic relevance (finished dish, ingredients, cooking steps vs. ads, navigation)
- No need for separate API call - include in existing conversion prompt
- Leverages Claude's understanding of recipe context

**Alternatives considered**:
- Separate Claude API call for image filtering: Rejected - adds latency and cost, unnecessary when recipe context is already available
- Rule-based filtering (file names, alt text, dimensions): Rejected - too brittle, many false positives/negatives
- Image analysis APIs (computer vision): Rejected - adds cost, complexity, and latency; Claude's semantic understanding is sufficient

**Implementation approach**:
- Add image URLs section to existing conversion prompt
- Ask Claude to identify relevant images and include them in JSON output
- Claude returns image URLs in `images` array in recipe JSON
- Prompt includes guidance: "Identify images relevant to the recipe (finished dish, ingredients, cooking steps). Exclude ads, navigation icons, author photos, social media buttons."

### 3. How to validate and normalize image URLs?

**Decision**: Use Pydantic's `HttpUrl` type for validation, and `urllib.parse.urljoin()` for converting relative URLs to absolute URLs.

**Rationale**:
- Pydantic already in use for type safety
- `HttpUrl` provides built-in URL validation
- `urljoin()` is standard library, handles edge cases correctly
- Need to deduplicate URLs after normalization

**Alternatives considered**:
- Custom URL validation regex: Rejected - error-prone, doesn't handle all edge cases
- Third-party URL validation libraries: Rejected - unnecessary when Pydantic provides this
- Manual URL parsing: Rejected - `urljoin()` handles edge cases better

**Implementation approach**:
```python
from urllib.parse import urljoin
from pydantic import HttpUrl

def normalize_image_url(url: str, base_url: str) -> str:
    """Convert relative URL to absolute using base URL."""
    return urljoin(base_url, url)

def validate_image_url(url: str) -> bool:
    """Validate URL format using Pydantic."""
    try:
        HttpUrl(url)
        return True
    except:
        return False

# Deduplicate after normalization
unique_urls = list(set(normalized_urls))
```

### 4. How to integrate image extraction into existing conversion flow?

**Decision**: Extend `url_extractor.py` to return both recipe text and image URLs. Pass image URLs to Claude in the conversion prompt. Include images in Recipe model as optional property.

**Rationale**:
- Minimal changes to existing code structure
- Reuses existing URL fetching (single HTTP request)
- Images extracted alongside text (efficient)
- Graceful degradation if image extraction fails (per FR-009)

**Alternatives considered**:
- Separate image extraction service: Rejected - adds complexity, unnecessary separation
- Extract images in separate HTTP request: Rejected - inefficient, adds latency
- Extract images after recipe conversion: Rejected - loses context, Claude needs images during conversion to determine relevance

**Implementation approach**:
1. Modify `extract_recipe_content()` to return tuple: `(recipe_text, image_urls)`
2. Or create new function `extract_recipe_content_with_images()` that returns both
3. Pass image URLs to Claude in conversion prompt
4. Update Recipe Pydantic model to include optional `images: List[HttpUrl]` field
5. Update JSON schema to include optional `images` array

### 5. How to handle image extraction failures gracefully?

**Decision**: Wrap image extraction in try-except, log errors, and continue with empty images array if extraction fails. Never fail recipe conversion due to image extraction issues.

**Rationale**:
- Per FR-009: conversion must not fail if image extraction fails
- Images are enhancement, not core functionality
- Logging provides observability for debugging

**Implementation approach**:
```python
try:
    image_urls = extract_image_urls(html_content, source_url)
except Exception as e:
    logger.warning("Image extraction failed, continuing without images", extra={"error": str(e)})
    image_urls = []
```

### 6. How to handle Claude not returning images in some cases?

**Decision**: If Claude doesn't include `images` property in JSON response, default to empty array. Schema validation should allow optional `images` property.

**Rationale**:
- Per FR-008: empty array or omitted property is acceptable
- Schema should be backward compatible
- Don't fail validation if images missing

**Implementation approach**:
- Make `images` optional in Recipe model: `images: Optional[List[HttpUrl]] = Field(default_factory=list)`
- In JSON schema, mark `images` as optional property
- After parsing Claude response, set `images = []` if not present

## Summary

All research questions resolved. Implementation approach:
1. Extract image URLs from HTML during URL extraction phase
2. Pass image URLs to Claude in conversion prompt
3. Claude identifies relevant images and includes in JSON response
4. Validate and normalize image URLs using Pydantic and urllib
5. Handle failures gracefully - never block recipe conversion
6. Make images property optional for backward compatibility

No additional dependencies required. All functionality can be implemented with existing libraries.

