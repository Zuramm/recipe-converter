"""URL extraction service using requests + beautifulsoup4 + readability-lxml."""

import requests
from bs4 import BeautifulSoup
from readability import Document
from typing import List, Union, Tuple
from urllib.parse import urljoin
from pydantic import HttpUrl, ValidationError as PydanticValidationError

from src.utils.logging import get_logger
from src.utils.security import validate_url_security

logger = get_logger(__name__)


class URLExtractionError(Exception):
    """Exception raised when URL extraction fails."""

    pass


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

        # Check content length before processing
        if len(html_content) > max_length:
            logger.warning(
                "HTML content is very long, truncating",
                extra={
                    "url": url,
                    "length": len(html_content),
                    "max_length": max_length,
                },
            )
            html_content = html_content[:max_length]

        # Use readability to extract main content
        doc = Document(html_content)
        readable_html = doc.summary()

        # Parse readable content and extract text
        readable_soup = BeautifulSoup(readable_html, "html.parser")
        text_content = readable_soup.get_text(separator="\n", strip=True)

        # Validate content length (edge case: extremely short content)
        if not text_content or len(text_content.strip()) < 50:
            raise URLExtractionError(
                "Extracted content is too short or empty (minimum 50 characters required)"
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


def extract_image_urls(html_content: str, source_url: str) -> List[str]:
    """
    Extract image URLs from HTML content.

    Extracts all <img> tags from HTML, collects URLs from src and srcset attributes,
    normalizes relative URLs to absolute, validates URL format, and deduplicates.

    Args:
        html_content: HTML content from webpage
        source_url: Source URL for relative URL conversion

    Returns:
        List of normalized, validated, unique image URLs
    """
    try:
        soup = BeautifulSoup(html_content, "html.parser")
        image_urls = []

        # Extract from img tags
        for img in soup.find_all("img"):
            # Get src attribute
            if img.get("src"):
                url = img["src"]
                # Normalize relative URLs
                absolute_url = urljoin(source_url, url)
                image_urls.append(absolute_url)

            # Parse srcset attribute
            if img.get("srcset"):
                srcset = img["srcset"]
                for entry in srcset.split(","):
                    entry = entry.strip()
                    if entry:
                        # Get URL before descriptor (e.g., "url1 1x" -> "url1")
                        url = entry.split()[0]
                        absolute_url = urljoin(source_url, url)
                        image_urls.append(absolute_url)

        # Validate and deduplicate
        validated_urls = []
        seen = set()
        for url in image_urls:
            try:
                # Validate URL format using Pydantic HttpUrl
                HttpUrl(url)
                if url not in seen:
                    validated_urls.append(url)
                    seen.add(url)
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
