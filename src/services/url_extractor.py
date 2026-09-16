"""URL extraction service using requests + beautifulsoup4 + readability-lxml."""

import json
import re
import requests
from bs4 import BeautifulSoup
from readability import Document
from typing import List, Union, Tuple, Optional
from urllib.parse import urljoin, urlparse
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


def _load_json_ld_nodes(html_content: str) -> List[dict]:
    """Parse application/ld+json scripts into a flat list of dict nodes."""
    nodes: List[dict] = []
    try:
        soup = BeautifulSoup(html_content, "html.parser")
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                raw = script.string if script.string is not None else script.get_text()
                if not raw or not raw.strip():
                    continue
                data = json.loads(raw)
                for node in _iter_json_ld_nodes(data):
                    if isinstance(node, dict):
                        nodes.append(node)
            except (json.JSONDecodeError, KeyError, AttributeError, TypeError) as e:
                logger.debug(
                    "Failed to parse JSON-LD script",
                    extra={"error": str(e)},
                )
                continue
    except Exception as e:
        logger.debug(
            "Error extracting from JSON-LD",
            extra={"error": str(e)},
        )
    return nodes


def _extract_from_json_ld(html_content: str) -> Optional[str]:
    """
    Extract recipe content from JSON-LD structured data.

    Args:
        html_content: HTML content to parse

    Returns:
        Extracted recipe text if found, None otherwise
    """
    try:
        for recipe_data in _load_json_ld_nodes(html_content):
            if not _json_ld_type_includes(recipe_data, "Recipe"):
                continue

            name = _first_string(recipe_data.get("name", ""))
            description = _first_string(recipe_data.get("description", ""))
            instruction_texts = _collect_instruction_texts(recipe_data.get("recipeInstructions"))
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
                parts.append("\nZutaten:\n" + "\n".join(f"- {ing}" for ing in ingredient_list))

            recipe_text = "\n\n".join(parts)
            if len(recipe_text.strip()) > 50:
                logger.info(
                    "Extracted recipe from JSON-LD structured data",
                    extra={"steps": len(instruction_texts), "length": len(recipe_text)},
                )
                return recipe_text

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


MAX_RECIPE_IMAGES = 10


def _image_dedup_key(url: str) -> str:
    """Same photo under different crops/query params should collapse to one URL."""
    parsed = urlparse(url)
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{parsed.path}"


def _is_unusable_image_url(url: str) -> bool:
    """Reject placeholders, data URIs, and non-photo assets."""
    if not url or not isinstance(url, str):
        return True
    text = url.strip()
    if not text or "{" in text or "}" in text:
        return True
    lower = text.lower()
    if lower.startswith(("data:", "javascript:", "about:")):
        return True
    path = urlparse(text).path.lower()
    if path.endswith((".svg", ".ico", ".bmp", ".mp4", ".webm", ".mp3", ".js", ".css")):
        return True
    return False


def _best_srcset_url(srcset: str) -> Optional[str]:
    """Return the largest candidate from a srcset attribute."""
    best_url: Optional[str] = None
    best_score = -1
    for entry in srcset.split(","):
        parts = entry.strip().split()
        if not parts:
            continue
        url = parts[0]
        score = 0
        if len(parts) > 1:
            descriptor = parts[1].lower()
            try:
                if descriptor.endswith("w"):
                    score = int(descriptor[:-1])
                elif descriptor.endswith("x"):
                    score = int(float(descriptor[:-1]) * 1000)
            except TypeError, ValueError:
                score = 0
        if score >= best_score:
            best_score = score
            best_url = url
    return best_url


def _url_from_img_element(element, source_url: str) -> Optional[str]:
    """Prefer the largest srcset URL, then lazy-load attrs, then src."""
    srcset = element.get("srcset") or element.get("data-srcset")
    if srcset:
        best = _best_srcset_url(srcset)
        if best:
            return urljoin(source_url, best)
    for attr in ("data-src", "data-lazy-src", "data-original", "src"):
        value = element.get(attr)
        if value and str(value).strip():
            return urljoin(source_url, str(value).strip())
    return None


def _images_from_img_tags(html_content: str, source_url: str) -> List[str]:
    """Collect candidate URLs from img/source tags in a HTML fragment."""
    soup = BeautifulSoup(html_content, "html.parser")
    urls: List[str] = []
    for element in soup.find_all(["img", "source"]):
        url = _url_from_img_element(element, source_url)
        if url:
            urls.append(url)
    return urls


def _image_value_to_urls(value, by_id: dict, seen_ids: Optional[set] = None) -> List[str]:
    """Flatten schema.org image values (URL, ImageObject, @id ref, lists)."""
    if seen_ids is None:
        seen_ids = set()
    urls: List[str] = []
    for item in _as_list(value):
        if isinstance(item, str):
            text = item.strip()
            if not text:
                continue
            if text in by_id and text not in seen_ids:
                seen_ids.add(text)
                urls.extend(_image_value_to_urls(by_id[text], by_id, seen_ids))
            else:
                urls.append(text)
            continue
        if not isinstance(item, dict):
            continue
        url = item.get("url") or item.get("contentUrl")
        if isinstance(url, str) and url.strip():
            urls.append(url.strip())
            continue
        node_id = item.get("@id")
        if isinstance(node_id, str) and node_id and node_id not in seen_ids:
            seen_ids.add(node_id)
            if node_id in by_id:
                urls.extend(_image_value_to_urls(by_id[node_id], by_id, seen_ids))
    return urls


def _images_from_json_ld(html_content: str) -> List[str]:
    """Recipe.image from JSON-LD, resolving ImageObject @id references."""
    nodes = _load_json_ld_nodes(html_content)
    by_id = {node["@id"]: node for node in nodes if isinstance(node.get("@id"), str)}
    urls: List[str] = []
    for node in nodes:
        if not _json_ld_type_includes(node, "Recipe"):
            continue
        urls.extend(_image_value_to_urls(node.get("image"), by_id))
    return urls


def _images_from_meta(html_content: str, source_url: str) -> List[str]:
    """Open Graph / Twitter / link rel=image_src photos."""
    soup = BeautifulSoup(html_content, "html.parser")
    urls: List[str] = []

    def add_content(value: Optional[str]) -> None:
        if value and str(value).strip():
            urls.append(urljoin(source_url, str(value).strip()))

    for prop in ("og:image", "og:image:url"):
        for tag in soup.find_all("meta", attrs={"property": prop}):
            add_content(tag.get("content"))
    for name in ("twitter:image", "twitter:image:src", "og:image"):
        for tag in soup.find_all("meta", attrs={"name": name}):
            add_content(tag.get("content"))
    for tag in soup.find_all("link"):
        rel = tag.get("rel") or []
        rel_values = rel if isinstance(rel, list) else [rel]
        if any(str(item).lower() == "image_src" for item in rel_values):
            add_content(tag.get("href"))
    return urls


def _images_from_main_content(html_content: str, source_url: str) -> List[str]:
    """Images inside readability's main content, not the whole chrome."""
    try:
        readable_html = Document(html_content).summary()
    except Exception as e:
        logger.debug(
            "Readability image extraction failed",
            extra={"source_url": source_url, "error": str(e)},
        )
        return []
    return _images_from_img_tags(readable_html, source_url)


def _finalize_image_urls(urls: List[str], source_url: str, *, apply_icon_filter: bool) -> List[str]:
    """Validate, optionally drop icons, and dedupe near-identical crops."""
    finalized: List[str] = []
    seen_keys = set()
    for url in urls:
        if not isinstance(url, str) or not url.strip():
            continue
        absolute = urljoin(source_url, url.strip())
        if _is_unusable_image_url(absolute):
            continue
        if apply_icon_filter and _is_icon_or_navigation_image(absolute):
            continue
        try:
            HttpUrl(absolute)
        except PydanticValidationError, ValueError:
            continue
        key = _image_dedup_key(absolute)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        finalized.append(absolute)
        if len(finalized) >= MAX_RECIPE_IMAGES:
            break
    return finalized


def extract_image_urls(html_content: str, source_url: str) -> List[str]:
    """
    Extract recipe image URLs, preferring structured metadata over page chrome.

    Priority:
    1. JSON-LD Recipe.image (including ImageObject @id refs)
    2. og:image / twitter:image / link rel=image_src
    3. Images in the main article (readability), then remaining <img> tags

    Args:
        html_content: HTML content from webpage
        source_url: Source URL for relative URL conversion

    Returns:
        List of normalized, validated, unique recipe image URLs
    """
    try:
        json_ld = _finalize_image_urls(
            _images_from_json_ld(html_content), source_url, apply_icon_filter=False
        )
        if json_ld:
            logger.info(
                "Extracted recipe images from JSON-LD",
                extra={"source_url": source_url, "valid_count": len(json_ld)},
            )
            return json_ld

        meta = _finalize_image_urls(
            _images_from_meta(html_content, source_url),
            source_url,
            apply_icon_filter=False,
        )
        if meta:
            logger.info(
                "Extracted recipe images from Open Graph/Twitter",
                extra={"source_url": source_url, "valid_count": len(meta)},
            )
            return meta

        content_urls = _images_from_main_content(html_content, source_url)
        page_urls = _images_from_img_tags(html_content, source_url)
        fallback = _finalize_image_urls(
            content_urls + page_urls, source_url, apply_icon_filter=True
        )
        logger.info(
            "Extracted recipe images from page content",
            extra={
                "source_url": source_url,
                "content_count": len(content_urls),
                "page_count": len(page_urls),
                "valid_count": len(fallback),
            },
        )
        return fallback

    except Exception as e:
        logger.warning(
            "Image extraction failed, continuing without images",
            extra={"source_url": source_url, "error": str(e)},
        )
        return []
