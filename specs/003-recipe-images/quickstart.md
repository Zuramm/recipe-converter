# Quickstart: Recipe Images

**Date**: 2025-01-27  
**Feature**: Recipe Images

## Overview

This guide provides a quick start for implementing the Recipe Images feature - extending the Recipe Converter API to automatically identify and include recipe-relevant image URLs in conversion results.

## Prerequisites

- Existing Recipe Converter API implementation (from `001-recipe-converter-api`)
- Python 3.11+
- Existing dependencies: BeautifulSoup4, requests, Anthropic SDK, Pydantic

## Quick Setup

### 1. No New Dependencies Required

This feature uses existing dependencies:
- BeautifulSoup4 (already in use for HTML parsing)
- urllib.parse (standard library, for URL normalization)
- Pydantic (already in use for type safety)

### 2. Implementation Steps

#### Step 1: Extend URL Extractor

Modify `src/services/url_extractor.py` to extract image URLs from HTML:

```python
from bs4 import BeautifulSoup
from urllib.parse import urljoin
from typing import List

def extract_image_urls(html_content: str, source_url: str) -> List[str]:
    """
    Extract image URLs from HTML content.
    
    Args:
        html_content: HTML content from webpage
        source_url: Source URL for relative URL conversion
        
    Returns:
        List of normalized, validated image URLs
    """
    soup = BeautifulSoup(html_content, 'html.parser')
    image_urls = []
    
    # Extract from img tags
    for img in soup.find_all('img'):
        # Get src attribute
        if img.get('src'):
            url = img['src']
            # Normalize relative URLs
            absolute_url = urljoin(source_url, url)
            image_urls.append(absolute_url)
        
        # Parse srcset attribute
        if img.get('srcset'):
            srcset = img['srcset']
            for entry in srcset.split(','):
                url = entry.strip().split()[0]  # Get URL before descriptor
                absolute_url = urljoin(source_url, url)
                image_urls.append(absolute_url)
    
    # Validate and deduplicate
    validated_urls = []
    seen = set()
    for url in image_urls:
        try:
            from pydantic import HttpUrl
            HttpUrl(url)  # Validate URL format
            if url not in seen:
                validated_urls.append(url)
                seen.add(url)
        except:
            # Skip invalid URLs
            continue
    
    return validated_urls
```

#### Step 2: Update Recipe Model

Modify `src/models/recipe.py` to include images property:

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

#### Step 3: Update Claude Prompt

Modify `src/services/claude_client.py` to include image URLs in conversion prompt:

```python
def _build_conversion_prompt(
    self, 
    recipe_text: str, 
    url: str, 
    language: str,
    image_urls: List[str] = None  # Add this parameter
) -> str:
    # ... existing prompt content ...
    
    # Add image URLs section if available
    if image_urls:
        image_section = f"""
## Image URLs

The following image URLs were found on the recipe page:
{chr(10).join(f"- {img_url}" for img_url in image_urls)}

Please identify which images are relevant to the recipe (finished dish, ingredients, cooking steps).
Exclude irrelevant images (ads, navigation icons, author photos, social media buttons).

Include relevant image URLs in the `images` array in your JSON response.
"""
    else:
        image_section = ""
    
    # Append image section to prompt
    prompt_template += image_section
    
    return prompt_template.format(recipe=recipe_text, url=url, language=language)
```

#### Step 4: Update Converter Service

Modify `src/services/converter.py` to extract and pass image URLs:

```python
def convert_recipe(
    request: ConversionRequest,
) -> Union[ConversionResponse, ErrorResponse]:
    # ... existing code ...
    
    # Extract recipe content and images from URL
    try:
        logger.info("Extracting recipe content and images from URL")
        recipe_text = extract_recipe_content(str(request.url))
        
        # Extract image URLs (graceful failure)
        try:
            # Fetch HTML for image extraction (reuse if possible)
            response = requests.get(str(request.url), timeout=10, headers={"User-Agent": "Mozilla/5.0"})
            html_content = response.text
            image_urls = extract_image_urls(html_content, str(request.url))
            logger.info(f"Extracted {len(image_urls)} image URLs", extra={"count": len(image_urls)})
        except Exception as e:
            logger.warning("Image extraction failed, continuing without images", extra={"error": str(e)})
            image_urls = []
        
    except URLExtractionError as e:
        # ... existing error handling ...
    
    # Pass image URLs to Claude
    if attempt == 1:
        json_response = claude_client.convert_recipe(
            recipe_text=recipe_text,
            url=str(request.url),
            language=request.language,
            image_urls=image_urls,  # Add this
        )
    # ... rest of conversion logic ...
```

#### Step 5: Update JSON Schema

Modify `recipe.schema.json` to include images property:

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

Note: Do NOT add `images` to the `required` array (for backward compatibility).

### 3. Testing

#### Unit Tests

Create `tests/unit/test_image_extraction.py`:

```python
import pytest
from src.services.url_extractor import extract_image_urls

def test_extract_image_urls_absolute():
    html = '<img src="https://example.com/image.jpg">'
    urls = extract_image_urls(html, "https://example.com/recipe")
    assert "https://example.com/image.jpg" in urls

def test_extract_image_urls_relative():
    html = '<img src="/images/recipe.jpg">'
    urls = extract_image_urls(html, "https://example.com/recipe")
    assert "https://example.com/images/recipe.jpg" in urls

def test_extract_image_urls_srcset():
    html = '<img srcset="image1.jpg 1x, image2.jpg 2x">'
    urls = extract_image_urls(html, "https://example.com/recipe")
    assert "https://example.com/image1.jpg" in urls
    assert "https://example.com/image2.jpg" in urls

def test_extract_image_urls_deduplication():
    html = '<img src="image.jpg"><img src="image.jpg">'
    urls = extract_image_urls(html, "https://example.com/recipe")
    assert urls.count("https://example.com/image.jpg") == 1
```

#### Integration Tests

Update `tests/integration/test_api.py` to test image inclusion:

```python
def test_conversion_includes_images(mock_claude_response_with_images):
    # Test that conversion result includes images array
    response = convert_recipe(request)
    assert "images" in response.recipe
    assert len(response.recipe.images) > 0
    assert all(isinstance(url, str) for url in response.recipe.images)

def test_conversion_without_images_still_succeeds():
    # Test that conversion succeeds even if no images found
    response = convert_recipe(request)
    assert response.recipe.images == []  # or omitted
```

### 4. Key Implementation Notes

1. **Graceful Degradation**: Image extraction failures must never prevent recipe conversion (per FR-009). Wrap image extraction in try-except.

2. **URL Normalization**: Always convert relative URLs to absolute using `urljoin(source_url, relative_url)`.

3. **Validation**: Use Pydantic `HttpUrl` type for URL validation. Filter out invalid URLs silently.

4. **Deduplication**: Remove duplicate URLs before passing to Claude.

5. **Backward Compatibility**: `images` property is optional. Recipes without images are still valid.

6. **Claude Integration**: Include image URLs in conversion prompt. Claude identifies relevant images and includes them in JSON response.

7. **Schema Updates**: Update JSON schema to include optional `images` property. Do not add to required fields.

### 5. Deployment

No changes to deployment configuration required. This feature extends existing functionality without adding new endpoints or infrastructure.

## Verification

After implementation, verify:

1. ✅ Image URLs are extracted from HTML
2. ✅ Relative URLs are converted to absolute
3. ✅ Invalid URLs are filtered out
4. ✅ Duplicate URLs are removed
5. ✅ Image URLs are passed to Claude
6. ✅ Claude includes relevant images in JSON response
7. ✅ Recipes without images still convert successfully
8. ✅ Image extraction failures don't block conversion
9. ✅ JSON schema includes optional `images` property
10. ✅ Backward compatibility maintained (recipes without images are valid)

## Next Steps

After implementing this feature:
1. Test with various recipe URLs (with and without images)
2. Monitor logs for image extraction failures
3. Verify Claude correctly identifies relevant images
4. Update API documentation with image examples

