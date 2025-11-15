# Feature Specification: Recipe Images

**Feature Branch**: `003-recipe-images`  
**Created**: 2025-01-27  
**Status**: Draft  
**Input**: User description: "the AI should find images relevant to the recipe and list the urls in the result in an images property."

## Clarifications

_No clarifications needed at this time. All aspects of the feature can be reasonably inferred from the description and existing system context._

## User Scenarios & Testing _(mandatory)_

### User Story 1 - Include Recipe Images in Conversion Result (Priority: P1)

A user or system needs recipe images to be automatically identified and included in the conversion result. When a recipe is converted from a URL, the system should find images relevant to the recipe from the source webpage and include their URLs in the result, making them available for display or further processing.

**Why this priority**: Images are valuable visual content that enhance recipe presentation and user experience. Users expect recipe images to be available alongside recipe data.

**Independent Test**: Can be fully tested by converting a recipe from a URL that contains recipe images, and verifying the result includes an images property with relevant image URLs.

**Acceptance Scenarios**:

1. **Given** a recipe URL that contains images relevant to the recipe, **When** the conversion is performed, **Then** the system identifies relevant images and includes their URLs in the result's images property
2. **Given** a recipe URL with multiple recipe-related images, **When** the conversion is performed, **Then** the system includes all relevant image URLs in the images array
3. **Given** a recipe URL that contains no recipe images, **When** the conversion is performed, **Then** the system includes an empty images array or omits the images property
4. **Given** a recipe URL with both recipe images and unrelated images (ads, navigation, etc.), **When** the conversion is performed, **Then** the system only includes URLs for images relevant to the recipe, filtering out irrelevant images

---

### User Story 2 - Validate Image URLs (Priority: P2)

The system should ensure that image URLs included in the result are valid and accessible. Image URLs should be properly formatted and point to actual image resources.

**Why this priority**: Invalid or malformed image URLs would break downstream systems that attempt to display images. Basic validation ensures data quality.

**Independent Test**: Can be fully tested by verifying that all URLs in the images array are valid URL format and can be accessed (or at least have valid URL structure).

**Acceptance Scenarios**:

1. **Given** a recipe conversion result with images, **When** the images property is examined, **Then** all URLs in the array are valid URL format
2. **Given** a recipe conversion result, **When** image URLs are included, **Then** relative URLs are converted to absolute URLs using the source URL as base
3. **Given** a recipe conversion result, **When** image URLs are included, **Then** duplicate URLs are removed, with each unique image URL appearing only once

---

### Edge Cases

- **No images found**: When the recipe URL contains no images or no recipe-relevant images, the system includes an empty images array or omits the images property. The conversion should still succeed normally
- **Invalid image URLs**: When the AI identifies image URLs that are malformed or invalid, the system should either filter them out or include them with a note. The conversion should not fail due to invalid image URLs
- **Relative image URLs**: When images are referenced with relative paths, the system converts them to absolute URLs using the source URL as the base
- **Large number of images**: When a recipe page contains many images, the system should prioritize the most relevant recipe images and may limit the number included to prevent excessive data
- **Image extraction failures**: If image extraction from the source URL fails but recipe text extraction succeeds, the system should proceed with conversion and include an empty images array or omit the images property
- **Images from different domains**: When recipe images are hosted on different domains (CDNs, image services), the system should include all relevant image URLs regardless of domain
- **Duplicate images**: When the same image appears multiple times on the page (e.g., thumbnail and full-size versions), the system should deduplicate and include each unique image URL only once
- **Recipe images vs. non-recipe images**: The system must distinguish between recipe-relevant images (finished dish, ingredients, cooking steps) and irrelevant images (ads, navigation icons, author photos, social media buttons) and only include relevant ones

## Requirements _(mandatory)_

### Functional Requirements

- **FR-001**: System MUST identify images relevant to the recipe from the source webpage during the conversion process
- **FR-002**: System MUST include an images property in the conversion result containing an array of image URLs
- **FR-003**: System MUST ensure all image URLs in the images array are valid URL format
- **FR-004**: System MUST convert relative image URLs to absolute URLs using the source URL as the base
- **FR-005**: System MUST remove duplicate image URLs, ensuring each unique image URL appears only once in the images array
- **FR-006**: System MUST filter out images that are not relevant to the recipe (e.g., ads, navigation icons, social media buttons, author photos)
- **FR-007**: System MUST prioritize recipe-relevant images (finished dish, ingredients, cooking steps) over other images when multiple images are available
- **FR-008**: System MUST handle cases where no recipe images are found by including an empty images array or omitting the images property. The conversion should still succeed normally
- **FR-009**: System MUST not fail the conversion if image identification or extraction fails. If images cannot be identified or extracted, the system should proceed with an empty images array or omit the images property
- **FR-010**: System MUST use the AI (Claude) to determine which images are relevant to the recipe, leveraging its understanding of recipe context and visual content

### Key Entities _(include if feature involves data)_

- **Recipe**: Extended to include an optional `images` property containing an array of image URLs relevant to the recipe
- **Image URL**: A valid URL pointing to an image resource that is relevant to the recipe (e.g., finished dish photo, ingredient photo, cooking step illustration)

## Success Criteria _(mandatory)_

### Measurable Outcomes

- **SC-001**: System successfully identifies and includes recipe-relevant images in 90% of conversions where images are present on the source page
- **SC-002**: System filters out non-recipe images effectively, with less than 10% of included images being irrelevant to the recipe
- **SC-003**: System includes at least one relevant recipe image URL when images are available on the source page in 85% of cases
- **SC-004**: All image URLs included in results are valid URL format (100% validation rate)
- **SC-005**: System handles image extraction failures gracefully, with conversion success rate remaining above 95% even when image extraction fails
- **SC-006**: System deduplicates image URLs effectively, with no duplicate URLs appearing in the images array

## Assumptions

- Images relevant to recipes can be identified from the source webpage HTML content or metadata
- The AI (Claude) has sufficient context to determine which images are relevant to the recipe based on the recipe text and webpage content
- Recipe images are typically embedded in the webpage HTML as `<img>` tags or similar elements
- Image URLs may be absolute or relative, and relative URLs need to be converted to absolute using the source URL
- Some recipe pages may not contain images, and this is acceptable
- Image extraction failures should not prevent successful recipe conversion
- The images property should be optional in the recipe schema to maintain backward compatibility
- Image URLs may point to images hosted on different domains (CDNs, image services)
- The system should prioritize quality and relevance over quantity when selecting images to include

