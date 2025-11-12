"""Unit tests for URL extractor."""

from unittest.mock import Mock, patch

import pytest
import requests

from src.services.url_extractor import URLExtractionError, extract_recipe_content


class TestURLExtraction:
    """Test URL extraction functionality."""

    @patch("src.services.url_extractor.requests.get")
    @patch("src.services.url_extractor.Document")
    def test_successful_extraction(self, mock_document, mock_get):
        """Test successful URL content extraction."""
        # Mock HTTP response
        mock_response = Mock()
        mock_response.headers = {"Content-Type": "text/html; charset=utf-8"}
        mock_response.text = "<html><body><p>Recipe content here with enough text to pass validation</p></body></html>"
        mock_response.content = b"<html><body><p>Recipe content</p></body></html>"
        mock_response.encoding = "utf-8"
        mock_response.apparent_encoding = "utf-8"
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        # Mock readability Document
        mock_doc = Mock()
        mock_doc.summary.return_value = (
            "<p>Recipe content here with enough text to pass validation</p>"
        )
        mock_document.return_value = mock_doc

        result = extract_recipe_content("https://example.com/recipe")
        assert len(result) > 50
        assert "Recipe content" in result

    @patch("src.services.url_extractor.requests.get")
    def test_timeout_error(self, mock_get):
        """Test timeout error handling."""
        mock_get.side_effect = requests.exceptions.Timeout("Request timed out")

        with pytest.raises(URLExtractionError) as exc_info:
            extract_recipe_content("https://example.com/recipe")
        assert "timed out" in str(exc_info.value).lower()

    @patch("src.services.url_extractor.requests.get")
    def test_http_401_error(self, mock_get):
        """Test authentication required error."""
        mock_response = Mock()
        mock_response.status_code = 401
        mock_response.headers = {}
        mock_get.side_effect = requests.exceptions.HTTPError(response=mock_response)
        mock_get.return_value = mock_response

        with pytest.raises(URLExtractionError) as exc_info:
            extract_recipe_content("https://example.com/recipe")
        assert "authentication" in str(exc_info.value).lower()

    @patch("src.services.url_extractor.requests.get")
    def test_http_403_error(self, mock_get):
        """Test forbidden error."""
        mock_response = Mock()
        mock_response.status_code = 403
        mock_response.headers = {}
        mock_get.side_effect = requests.exceptions.HTTPError(response=mock_response)
        mock_get.return_value = mock_response

        with pytest.raises(URLExtractionError) as exc_info:
            extract_recipe_content("https://example.com/recipe")
        assert "authentication" in str(exc_info.value).lower()

    @patch("src.services.url_extractor.requests.get")
    def test_non_html_content(self, mock_get):
        """Test non-HTML content error."""
        mock_response = Mock()
        mock_response.headers = {"Content-Type": "application/json"}
        mock_response.text = '{"data": "not html"}'
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        with pytest.raises(URLExtractionError) as exc_info:
            extract_recipe_content("https://example.com/api")
        assert "HTML content" in str(exc_info.value)

    @patch("src.services.url_extractor.requests.get")
    @patch("src.services.url_extractor.Document")
    def test_too_short_content(self, mock_document, mock_get):
        """Test error when extracted content is too short."""
        mock_response = Mock()
        mock_response.headers = {"Content-Type": "text/html"}
        mock_response.text = "<html><body><p>Short</p></body></html>"
        mock_response.content = b"<html><body><p>Short</p></body></html>"
        mock_response.encoding = "utf-8"
        mock_response.apparent_encoding = "utf-8"
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        mock_doc = Mock()
        mock_doc.summary.return_value = "<p>Short</p>"
        mock_document.return_value = mock_doc

        with pytest.raises(URLExtractionError) as exc_info:
            extract_recipe_content("https://example.com/recipe")
        assert "too short" in str(exc_info.value).lower()

    @patch("src.services.url_extractor.requests.get")
    def test_encoding_error_handling(self, mock_get):
        """Test encoding error handling."""
        mock_response = Mock()
        mock_response.headers = {"Content-Type": "text/html"}
        mock_response.text = "<html><body><p>Recipe content here with enough text to pass validation</p></body></html>"
        mock_response.content = b"<html><body><p>Recipe content here with enough text to pass validation</p></body></html>"
        mock_response.encoding = "utf-8"
        mock_response.apparent_encoding = None
        mock_response.raise_for_status = Mock()

        # Simulate encoding error on .text access
        def raise_encoding_error():
            raise UnicodeDecodeError("utf-8", b"", 0, 1, "invalid")

        mock_response.text = property(lambda self: raise_encoding_error())
        mock_response.content.decode.return_value = "<html><body><p>Recipe content here with enough text to pass validation</p></body></html>"
        mock_get.return_value = mock_response

        with patch("src.services.url_extractor.Document") as mock_document:
            mock_doc = Mock()
            mock_doc.summary.return_value = (
                "<p>Recipe content here with enough text to pass validation</p>"
            )
            mock_document.return_value = mock_doc

            result = extract_recipe_content("https://example.com/recipe")
            assert len(result) > 50
