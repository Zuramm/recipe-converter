"""Unit tests for URL extractor."""

import json
from unittest.mock import Mock, patch

import pytest
import requests

from src.services.url_extractor import (
    URLExtractionError,
    _extract_from_json_ld,
    extract_recipe_content,
)

CHEFKOCH_STYLE_JSON_LD = {
    "@context": "https://schema.org",
    "@graph": [
        {
            "@type": "Recipe",
            "name": "Sahniges Putengeschnetzeltes von Pappkamerad",
            "description": "Putenstreifen in einer cremig-fruchtigen Soße.",
            "recipeInstructions": [
                {
                    "@type": "HowToSection",
                    "name": "Zubereitung",
                    "itemListElement": [
                        {
                            "@type": "HowToStep",
                            "position": 1,
                            "text": "Die Putenschnitzel in Streifen schneiden und anbraten.",
                        },
                        {
                            "@type": "HowToStep",
                            "position": 2,
                            "text": "Sahne und Schmelzkäse dazugeben und köcheln lassen.",
                        },
                    ],
                }
            ],
            "recipeIngredient": ["300 g Putenschnitzel", "200 ml Sahne"],
        },
        {"@type": "WebPage", "name": "Chefkoch"},
    ],
}

POPUP_HTML = """
<div>
  <p>Durchschnittliche Schätzung für eine Portion, basierend auf den Zutaten dieses Rezepts.</p>
  <p>Mit Unterstützung von KI berechnet.</p>
  <p>Melde dich an, um eine eigene, bearbeitbare Kopie dieses Rezepts zu erstellen.</p>
</div>
"""


def _html_with_json_ld(payload) -> str:
    return (
        "<html><head><script type='application/ld+json'>"
        f"{json.dumps(payload, ensure_ascii=False)}"
        "</script></head><body>"
        f"{POPUP_HTML}"
        "</body></html>"
    )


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
        mock_response.encoding = "utf-8"
        mock_response.apparent_encoding = None
        mock_response.raise_for_status = Mock()

        # Simulate encoding error on .text access
        def raise_encoding_error():
            raise UnicodeDecodeError("utf-8", b"", 0, 1, "invalid")

        # Mock the text property to raise encoding error
        type(mock_response).text = property(lambda self: raise_encoding_error())

        # Mock content as a Mock object with a decode method
        mock_content = Mock()
        mock_content.decode = Mock(
            return_value="<html><body><p>Recipe content here with enough text to pass validation</p></body></html>"
        )
        mock_response.content = mock_content

        mock_get.return_value = mock_response

        with patch("src.services.url_extractor.Document") as mock_document:
            mock_doc = Mock()
            mock_doc.summary.return_value = (
                "<p>Recipe content here with enough text to pass validation</p>"
            )
            mock_document.return_value = mock_doc

            result = extract_recipe_content("https://example.com/recipe")
            assert len(result) > 50


class TestJsonLdExtraction:
    """JSON-LD recipe extraction, including Chefkoch-style @graph markup."""

    def test_extracts_recipe_from_graph_with_howto_sections(self):
        html = _html_with_json_ld(CHEFKOCH_STYLE_JSON_LD)

        result = _extract_from_json_ld(html)

        assert result is not None
        assert "Sahniges Putengeschnetzeltes" in result
        assert "Die Putenschnitzel in Streifen schneiden" in result
        assert "Sahne und Schmelzkäse dazugeben" in result
        assert "300 g Putenschnitzel" in result
        assert "Durchschnittliche Schätzung" not in result

    def test_extracts_flat_howto_step_list(self):
        html = _html_with_json_ld(
            {
                "@type": "Recipe",
                "name": "Simple Pasta",
                "description": "A simple pasta recipe for dinner.",
                "recipeInstructions": [
                    {"@type": "HowToStep", "text": "Boil the pasta until al dente."},
                    {"@type": "HowToStep", "text": "Drain and serve with sauce."},
                ],
                "recipeIngredient": ["200 g pasta"],
            }
        )

        result = _extract_from_json_ld(html)

        assert result is not None
        assert "Boil the pasta until al dente." in result
        assert "200 g pasta" in result

    def test_skips_recipe_without_parsable_instructions(self):
        html = _html_with_json_ld(
            {
                "@type": "Recipe",
                "name": "Incomplete",
                "description": "Long enough description that would previously pass the length check.",
                "recipeInstructions": [{"@type": "HowToSection", "itemListElement": []}],
            }
        )

        assert _extract_from_json_ld(html) is None

    @patch("src.services.url_extractor.requests.get")
    @patch("src.services.url_extractor.Document")
    def test_prefers_json_ld_over_readability_popup(self, mock_document, mock_get):
        html = _html_with_json_ld(CHEFKOCH_STYLE_JSON_LD)
        mock_response = Mock()
        mock_response.headers = {"Content-Type": "text/html; charset=utf-8"}
        mock_response.text = html
        mock_response.content = html.encode("utf-8")
        mock_response.encoding = "utf-8"
        mock_response.apparent_encoding = "utf-8"
        mock_response.raise_for_status = Mock()
        mock_get.return_value = mock_response

        mock_doc = Mock()
        mock_doc.summary.return_value = POPUP_HTML
        mock_document.return_value = mock_doc

        result = extract_recipe_content("https://example.com/rezepte/putengeschnetzeltes")

        assert "Die Putenschnitzel in Streifen schneiden" in result
        assert "300 g Putenschnitzel" in result
        assert "Durchschnittliche Schätzung" not in result
        mock_document.assert_not_called()
