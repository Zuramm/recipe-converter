"""URL extraction service using requests + beautifulsoup4 + readability-lxml."""

import json
import re
import requests
from bs4 import BeautifulSoup
from readability import Document
from typing import List, Union, Tuple, Optional
from urllib.parse import urljoin
from pydantic import HttpUrl, ValidationError as PydanticValidationError

from src.utils.logging import get_logger
from src.utils.security import validate_url_security

logger = get_logger(__name__)


class URLExtractionError(Exception):
    """Exception raised when URL extraction fails."""

    pass


def _as_list(value):
    """Wrap a single JSON-LD value as a list."""
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _json_ld_type_includes(node: dict, type_name: str) -> bool:
    """Return True if @type is type_name or a list containing it."""
    node_type = node.get("@type", "")
    if isinstance(node_type, list):
        return any(type_name in str(item) for item in node_type)
    return type_name in str(node_type)


def _iter_json_ld_nodes(data):
    """Yield dict nodes from JSON-LD, expanding lists and @graph."""
    if isinstance(data, dict):
        yield data
        graph = data.get("@graph")
        if graph is not None:
            yield from _iter_json_ld_nodes(graph)
    elif isinstance(data, list):
        for item in data:
            yield from _iter_json_ld_nodes(item)


def _first_string(value) -> str:
    """Return the first string from a JSON-LD string or list of strings."""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        for item in value:
            if isinstance(item, str) and item.strip():
                return item.strip()
    return ""


def _collect_instruction_texts(instructions) -> List[str]:
    """Flatten HowToSection / HowToStep / ItemList / string instructions."""
    texts: List[str] = []
    for instruction in _as_list(instructions):
        if isinstance(instruction, str):
            if instruction.strip():
                texts.append(instruction.strip())
            continue
        if not isinstance(instruction, dict):
            continue
        nested = instruction.get("itemListElement")
        if nested is not None:
            heading = _first_string(instruction.get("name"))
            if heading:
                texts.append(heading)
            texts.extend(_collect_instruction_texts(nested))
            continue
        text = _first_string(instruction.get("text"))
        if text:
            texts.append(text)
            continue
        heading = _first_string(instruction.get("name"))
        if heading:
            texts.append(heading)
    return texts


def _extract_from_json_ld(html_content: str) -> Optional[str]:
    """
    Extract recipe content from JSON-LD structured data.

    Args:
        html_content: HTML content to parse

    Returns:
        Extracted recipe text if found, None otherwise
    """
    try:
        soup = BeautifulSoup(html_content, "html.parser")
        json_scripts = soup.find_all("script", type="application/ld+json")

        for script in json_scripts:
            try:
                raw = script.string if script.string is not None else script.get_text()
                if not raw or not raw.strip():
                    continue
                data = json.loads(raw)

                for recipe_data in _iter_json_ld_nodes(data):
                    if not isinstance(recipe_data, dict):
                        continue
                    if not _json_ld_type_includes(recipe_data, "Recipe"):
                        continue

                    name = _first_string(recipe_data.get("name", ""))
                    description = _first_string(recipe_data.get("description", ""))
                    instruction_texts = _collect_instruction_texts(
                        recipe_data.get("recipeInstructions")
                    )
                    if not instruction_texts:
                        continue

                    parts = []
                    if name:
                        parts.append(name)
                    if description:
                        parts.append(description)
                    parts.extend(instruction_texts)

                    ingredients = recipe_data.get("recipeIngredient", [])
                    ingredient_list = [
                        ingredient
                        for ingredient in _as_list(ingredients)
                        if isinstance(ingredient, str) and ingredient.strip()
                    ]
                    if ingredient_list:
                        parts.append(
                            "\nZutaten:\n" + "\n".join(f"- {ing}" for ing in ingredient_list)
                        )

                    recipe_text = "\n\n".join(parts)
                    if len(recipe_text.strip()) > 50:
                        logger.info(
                            "Extracted recipe from JSON-LD structured data",
                            extra={"steps": len(instruction_texts), "length": len(recipe_text)},
                        )
                        return recipe_text

            except (json.JSONDecodeError, KeyError, AttributeError, TypeError) as e:
                logger.debug(
                    "Failed to parse JSON-LD script",
                    extra={"error": str(e)},
                )
                continue

        return None
    except Exception as e:
        logger.debug(
            "Error extracting from JSON-LD",
            extra={"error": str(e)},
        )
        return None


def extract_recipe_content(
    url: str, timeout: int = 10, max_length: int = 100000, extract_images: bool = False
) -> Union[str, Tuple[str, List[str]]]:
    """
    Extract recipe text content from URL using readability-lxml.

    Args:
        url: Recipe URL to extract content from
        timeout: Request timeout in seconds (default: 10)
        max_length: Maximum content length in characters (default: 100000)

    Returns:
        Extracted recipe text content

    Raises:
        URLExtractionError: If URL extraction fails (inaccessible, non-recipe content, etc.)
    """
    try:
        logger.info("Extracting content from URL", extra={"url": url})

        # Security validation: check URL scheme, length, and blocked patterns
        is_valid, error_msg = validate_url_security(url)
        if not is_valid:
            logger.error("URL security validation failed", extra={"url": url, "error": error_msg})
            raise URLExtractionError(f"URL security validation failed: {error_msg}")

        # Fetch URL with timeout
        response = requests.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0"})
        response.raise_for_status()

        # Check if content is HTML
        content_type = response.headers.get("Content-Type", "").lower()
        if "text/html" not in content_type:
            raise URLExtractionError(
                f"URL does not contain HTML content. Content-Type: {content_type}"
            )

        # Handle encoding issues
        try:
            # Try to detect encoding from response
            response.encoding = response.apparent_encoding or "utf-8"
            html_content = response.text
        except (UnicodeDecodeError, LookupError) as e:
            logger.warning(
                "Encoding detection failed, using utf-8 with errors='replace'",
                extra={"url": url, "error": str(e)},
            )
            response.encoding = "utf-8"
            html_content = response.content.decode("utf-8", errors="replace")

        # Try to extract from JSON-LD structured data first (more complete)
        text_content = _extract_from_json_ld(html_content)

        # Fall back to readability if JSON-LD extraction didn't work
        if not text_content:
            logger.debug("JSON-LD extraction failed or incomplete, falling back to readability")
            # Use readability to extract main content
            doc = Document(html_content)
            readable_html = doc.summary()

            # Parse readable content and extract text
            readable_soup = BeautifulSoup(readable_html, "html.parser")
            text_content = readable_soup.get_text(separator="\n", strip=True)

        # Validate content length (edge case: extremely short content)
        if not text_content or len(text_content.strip()) < 50:
            raise URLExtractionError(
                "Extracted content is too short or empty (minimum 50 characters required): "
                + text_content
            )

        # Edge case: extremely long content (warn but allow)
        if len(text_content) > 50000:
            logger.warning(
                "Extracted content is very long",
                extra={"url": url, "length": len(text_content)},
            )

        logger.info(
            "Successfully extracted content from URL",
            extra={"url": url, "length": len(text_content)},
        )

        # Extract images if requested
        if extract_images:
            try:
                image_urls = extract_image_urls(html_content, url)
                logger.info(
                    "Extracted images during content extraction",
                    extra={"url": url, "image_count": len(image_urls)},
                )
                return text_content, image_urls
            except Exception as e:
                logger.warning(
                    "Image extraction failed during content extraction, continuing without images",
                    extra={"url": url, "error": str(e)},
                )
                return text_content, []

        return text_content

    except requests.exceptions.Timeout:
        logger.error("URL extraction timeout", extra={"url": url, "timeout": timeout})
        raise URLExtractionError(f"Request to URL timed out after {timeout} seconds")
    except requests.exceptions.HTTPError as e:
        status_code = e.response.status_code if e.response else None
        logger.error("URL extraction HTTP error", extra={"url": url, "status_code": status_code})
        if status_code == 401 or status_code == 403:
            raise URLExtractionError("URL requires authentication")
        raise URLExtractionError(f"HTTP error {status_code}: {str(e)}")
    except requests.exceptions.RequestException as e:
        logger.error("URL extraction request error", extra={"url": url, "error": str(e)})
        raise URLExtractionError(f"Failed to fetch URL: {str(e)}")
    except Exception as e:
        logger.error("URL extraction unexpected error", extra={"url": url, "error": str(e)})
        raise URLExtractionError(f"Unexpected error during URL extraction: {str(e)}")


def _is_icon_or_navigation_image(url: str) -> bool:
    """
    Check if an image URL is likely an icon or navigation element.

    Args:
        url: Image URL to check

    Returns:
        True if URL appears to be an icon/navigation image, False otherwise
    """
    url_lower = url.lower()

    # Common icon/navigation patterns in URL paths
    icon_patterns = [
        r"/icon[s]?/",
        r"/icons/",
        r"/category/",
        r"/nav/",
        r"/navigation/",
        r"/logo[s]?/",
        r"/button[s]?/",
        r"/badge[s]?/",
        r"/avatar[s]?/",
        r"/thumbnail[s]?/",
        r"/thumb[s]?/",
        r"/social/",
        r"/share/",
        r"/widget/",
        r"/sprite/",
        r"/sprites/",
        r"icon\.(jpg|png|gif|svg|webp)",
        r"logo\.(jpg|png|gif|svg|webp)",
        r"button\.(jpg|png|gif|svg|webp)",
        r"badge\.(jpg|png|gif|svg|webp)",
        r"avatar\.(jpg|png|gif|svg|webp)",
        r"thumbnail\.(jpg|png|gif|svg|webp)",
        r"thumb\.(jpg|png|gif|svg|webp)",
    ]

    # Check for icon patterns
    for pattern in icon_patterns:
        if re.search(pattern, url_lower):
            return True

    # Check for small thumbnail dimensions in URL (e.g., 150x100, 100x100)
    # Only filter if dimensions are very small (< 100x100) or appear in thumbnail-specific paths
    # This avoids false positives from dimensions in filenames (e.g., "image_16x91.jpg")
    thumbnail_path_patterns = [
        r"/thumb[s]?/.*?[-_](\d{1,3})x(\d{1,3})",
        r"/thumbnail[s]?/.*?[-_](\d{1,3})x(\d{1,3})",
        r"/cache/.*?[-_](\d{1,3})x(\d{1,3})",
        r"/resized/.*?[-_](\d{1,3})x(\d{1,3})",
    ]
    for pattern in thumbnail_path_patterns:
        match = re.search(pattern, url_lower)
        if match:
            width = int(match.group(1))
            height = int(match.group(2))
            # Filter thumbnails in thumbnail-specific paths
            if width <= 200 and height <= 200:
                return True

    # For other patterns, only filter very small square dimensions (< 50x50) to avoid false positives
    # This catches true icons (16x16, 32x32, 48x48) but avoids filtering dimensions in filenames
    general_thumbnail_patterns = [
        r"[-_](\d{1,2})x(\d{1,2})[-_]",  # Very small dimensions with separators (e.g., _16x16_)
        r"[-_](\d{1,2})x(\d{1,2})\.(jpg|png|gif|webp)",  # Very small dimensions before extension
    ]
    for pattern in general_thumbnail_patterns:
        match = re.search(pattern, url_lower)
        if match:
            width = int(match.group(1))
            height = int(match.group(2))
            # Only filter very small dimensions (< 50x50) to catch icons but avoid false positives
            # This filters icons like 16x16, 32x32, 48x48 but not dimensions in filenames like 16x91
            if width < 50 and height < 50:
                return True

    # Check for common icon file names
    icon_filenames = [
        "favicon",
        "apple-touch-icon",
        "icon-",
        "logo-",
        "nav-",
        "menu-",
        "button-",
        "arrow-",
        "chevron-",
        "close-",
        "search-",
        "cart-",
        "user-",
        "account-",
    ]
    for icon_name in icon_filenames:
        if icon_name in url_lower:
            return True

    return False


def extract_image_urls(html_content: str, source_url: str) -> List[str]:
    """
    Extract image URLs from HTML content using multiple methods.

    Extracts image URLs from:
    - <img> tags (src and srcset attributes)
    - Regex pattern matching for image URLs in HTML (data attributes, CSS, etc.)
    - Filters out icons and navigation images before returning

    Args:
        html_content: HTML content from webpage
        source_url: Source URL for relative URL conversion

    Returns:
        List of normalized, validated, unique image URLs (icons/navigation filtered out)
    """
    try:
        image_urls = []  # Use list to preserve order
        seen = set()  # Use set to track duplicates

        # Method 1: Extract from <img> tags
        soup = BeautifulSoup(html_content, "html.parser")
        for img in soup.find_all("img"):
            # Get src attribute
            if img.get("src"):
                url = img["src"]
                absolute_url = urljoin(source_url, url)
                if absolute_url not in seen:
                    image_urls.append(absolute_url)
                    seen.add(absolute_url)

            # Parse srcset attribute
            if img.get("srcset"):
                srcset = img["srcset"]
                for entry in srcset.split(","):
                    entry = entry.strip()
                    if entry:
                        # Get URL before descriptor (e.g., "url1 1x" -> "url1")
                        url = entry.split()[0]
                        absolute_url = urljoin(source_url, url)
                        if absolute_url not in seen:
                            image_urls.append(absolute_url)
                            seen.add(absolute_url)

            # Check data attributes (data-src, data-lazy-src, etc.)
            for attr in img.attrs:
                if attr.startswith("data-") and ("src" in attr.lower() or "image" in attr.lower()):
                    url = img.get(attr)
                    if url:
                        absolute_url = urljoin(source_url, url)
                        if absolute_url not in seen:
                            image_urls.append(absolute_url)
                            seen.add(absolute_url)

        # Method 2: Regex pattern matching for image URLs in HTML
        # Pattern matches common image file extensions in URLs
        image_url_pattern = re.compile(
            r'https?://[^\s<>"\'{}|\\^`\[\]]+\.(jpg|jpeg|png|gif|webp|svg|bmp|ico)(?:\?[^\s<>"\'{}|\\^`\[\]]*)?',
            re.IGNORECASE,
        )
        # Extract full URLs from matches
        for match in image_url_pattern.finditer(html_content):
            url = match.group(0)
            absolute_url = urljoin(source_url, url)
            if absolute_url not in seen:
                image_urls.append(absolute_url)
                seen.add(absolute_url)

        # Also look for relative URLs with image extensions
        relative_image_pattern = re.compile(
            r'(?:src|href|data-src|data-lazy-src|data-image)=["\']([^"\']+\.(jpg|jpeg|png|gif|webp|svg|bmp|ico)(?:\?[^"\']*)?)["\']',
            re.IGNORECASE,
        )
        for match in relative_image_pattern.finditer(html_content):
            url = match.group(1)
            if not url.startswith(("http://", "https://", "//", "data:", "javascript:")):
                absolute_url = urljoin(source_url, url)
                if absolute_url not in seen:
                    image_urls.append(absolute_url)
                    seen.add(absolute_url)

        # Validate, filter icons/navigation, and deduplicate
        validated_urls = []
        validated_seen = set()  # Separate set for final validation step
        filtered_count = 0

        for url in image_urls:
            try:
                # Validate URL format using Pydantic HttpUrl
                HttpUrl(url)

                # Filter out icons and navigation images
                if _is_icon_or_navigation_image(url):
                    filtered_count += 1
                    logger.debug(
                        "Filtered out icon/navigation image",
                        extra={"url": url, "source_url": source_url},
                    )
                    continue

                # Deduplicate (in case same URL appears multiple times after filtering)
                if url not in validated_seen:
                    validated_urls.append(url)
                    validated_seen.add(url)
            except (PydanticValidationError, ValueError) as e:
                # Skip invalid URLs with logging
                logger.debug(
                    "Skipping invalid image URL",
                    extra={"url": url, "error": str(e), "source_url": source_url},
                )
                continue

        logger.info(
            "Extracted image URLs from HTML",
            extra={
                "source_url": source_url,
                "total_found": len(image_urls),
                "filtered_icons": filtered_count,
                "valid_count": len(validated_urls),
            },
        )
        return validated_urls

    except Exception as e:
        logger.warning(
            "Image extraction failed, continuing without images",
            extra={"source_url": source_url, "error": str(e)},
        )
        return []
