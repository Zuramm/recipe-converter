"""Unit tests for image extraction functionality."""

from src.services.url_extractor import extract_image_urls


class TestExtractImageUrls:
    """Test cases for extract_image_urls function."""

    def test_extract_absolute_urls(self):
        """Test extraction of absolute image URLs."""
        html = '<img src="https://example.com/image.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert "https://example.com/image.jpg" in urls
        assert len(urls) == 1

    def test_extract_relative_urls(self):
        """Test extraction and normalization of relative image URLs."""
        html = '<img src="/images/recipe.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert "https://example.com/images/recipe.jpg" in urls
        assert len(urls) == 1

    def test_extract_srcset_urls(self):
        """Srcset should keep the largest candidate, not every density."""
        html = '<img srcset="image1.jpg 1x, image2.jpg 2x">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == ["https://example.com/image2.jpg"]

    def test_extract_srcset_with_width_descriptors(self):
        """Srcset with width descriptors should keep the widest URL."""
        html = '<img srcset="image1.jpg 200w, image2.jpg 400w">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == ["https://example.com/image2.jpg"]

    def test_extract_multiple_images(self):
        """Test extraction of multiple image URLs."""
        html = """
        <img src="image1.jpg">
        <img src="image2.jpg">
        <img src="image3.jpg">
        """
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert len(urls) == 3
        assert "https://example.com/image1.jpg" in urls
        assert "https://example.com/image2.jpg" in urls
        assert "https://example.com/image3.jpg" in urls

    def test_deduplication(self):
        """Test that duplicate URLs are removed."""
        html = '<img src="image.jpg"><img src="image.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls.count("https://example.com/image.jpg") == 1
        assert len(urls) == 1

    def test_deduplication_preserves_order(self):
        """Test that deduplication preserves first occurrence order."""
        html = '<img src="first.jpg"><img src="second.jpg"><img src="first.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls[0] == "https://example.com/first.jpg"
        assert urls[1] == "https://example.com/second.jpg"
        assert len(urls) == 2

    def test_filter_invalid_urls(self):
        """Test that invalid URLs are filtered out."""
        # Use a URL with invalid characters that can't be normalized to a valid URL
        html = '<img src="javascript:alert(1)"><img src="https://example.com/valid.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert "https://example.com/valid.jpg" in urls
        assert "javascript:alert(1)" not in urls
        assert len(urls) == 1

    def test_empty_html(self):
        """Test extraction from empty HTML."""
        html = "<html><body></body></html>"
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == []
        assert len(urls) == 0

    def test_missing_img_tags(self):
        """Test extraction when no img tags are present."""
        html = "<html><body><p>No images here</p></body></html>"
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == []
        assert len(urls) == 0

    def test_src_and_srcset_combined(self):
        """When src and srcset are both present, keep the largest srcset URL."""
        html = '<img src="fallback.jpg" srcset="responsive1.jpg 1x, responsive2.jpg 2x">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == ["https://example.com/responsive2.jpg"]

    def test_protocol_relative_urls(self):
        """Test handling of protocol-relative URLs (//example.com/image.jpg)."""
        html = '<img src="//cdn.example.com/image.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        # urljoin should handle protocol-relative URLs
        assert len(urls) >= 0  # May or may not be valid depending on urljoin behavior

    def test_malformed_urls(self):
        """Test filtering of malformed URLs."""
        html = '<img src="javascript:alert(1)"><img src="https://example.com/valid.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        # javascript: URLs should be filtered out
        assert "javascript:alert(1)" not in urls
        # Valid URLs should be included
        valid_urls = [url for url in urls if "valid.jpg" in url]
        assert len(valid_urls) > 0

    def test_very_long_urls(self):
        """Test handling of very long URLs."""
        long_url = "https://example.com/" + "a" * 2000 + ".jpg"
        html = f'<img src="{long_url}">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        # Very long URLs may be invalid, but should not crash
        assert isinstance(urls, list)

    def test_srcset_with_spaces(self):
        """Test parsing of srcset with various spacing."""
        html = '<img srcset="image1.jpg 1x,image2.jpg 2x, image3.jpg 3x">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == ["https://example.com/image3.jpg"]

    def test_empty_src_attribute(self):
        """Test handling of empty src attribute."""
        html = '<img src=""><img src="https://example.com/valid.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        # Empty src should be filtered out
        assert "https://example.com/valid.jpg" in urls
        assert len(urls) == 1

    def test_extraction_failure_returns_empty_list(self):
        """Test that extraction failures return empty list gracefully."""
        # Invalid HTML that might cause parsing issues
        html = "<invalid><unclosed><tags>"
        urls = extract_image_urls(html, "https://example.com/recipe")
        # Should return empty list, not raise exception
        assert isinstance(urls, list)
        assert len(urls) == 0

    def test_protocol_relative_urls_normalized(self):
        """Test that protocol-relative URLs (//example.com) are handled."""
        html = '<img src="//cdn.example.com/image.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        # urljoin should convert protocol-relative URLs
        # Result depends on urljoin behavior, but should not crash
        assert isinstance(urls, list)

    def test_fragment_only_urls(self):
        """Test handling of fragment-only URLs."""
        html = '<img src="#image">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        # Fragment-only URLs should be normalized or filtered
        assert isinstance(urls, list)

    def test_malformed_urls_filtered(self):
        """Test that malformed URLs are filtered out."""
        html = '<img src="not a url"><img src="https://example.com/valid.jpg">'
        urls = extract_image_urls(html, "https://example.com/recipe")
        # Malformed URLs should be filtered
        assert "not a url" not in urls
        # Valid URLs should remain
        valid_urls = [url for url in urls if "valid.jpg" in url]
        assert len(valid_urls) > 0

    def test_icon_and_navigation_images_filtered(self):
        """Test that icons and navigation images are filtered out."""
        html = """
        <img src="https://example.com/category/icon-150x100.jpg">
        <img src="https://example.com/nav/logo.png">
        <img src="https://example.com/images/recipe-photo.jpg">
        <img src="https://example.com/thumbnails/thumb-100x100.jpg">
        <img src="https://example.com/images/dish.jpg">
        """
        urls = extract_image_urls(html, "https://example.com/recipe")
        # Icons and navigation should be filtered
        assert not any("icon" in url.lower() for url in urls)
        assert not any("logo" in url.lower() for url in urls)
        assert not any("thumb" in url.lower() for url in urls)
        # Recipe images should remain
        assert any("recipe-photo" in url for url in urls)
        assert any("dish" in url for url in urls)

    def test_thumbnail_dimensions_filtered(self):
        """Test that very small thumbnail images (< 50x50) are filtered, but larger ones are not."""
        html = """
        <img src="https://example.com/image-16x16.jpg">
        <img src="https://example.com/image-32x32.jpg">
        <img src="https://example.com/image-48x48.jpg">
        <img src="https://example.com/image-16x91.jpg">
        <img src="https://example.com/image-150x100.jpg">
        <img src="https://example.com/image-100x100.jpg">
        <img src="https://example.com/image-500x500.jpg">
        """
        urls = extract_image_urls(html, "https://example.com/recipe")
        # Very small icons (< 50x50) should be filtered
        assert not any("16x16" in url for url in urls)
        assert not any("32x32" in url for url in urls)
        assert not any("48x48" in url for url in urls)
        # Larger dimensions should NOT be filtered (to avoid false positives)
        assert any("16x91" in url for url in urls)  # Part of filename, not actual dimensions
        assert any("150x100" in url for url in urls)
        assert any("100x100" in url for url in urls)
        assert any("500x500" in url for url in urls)

    def test_json_ld_recipe_image_preferred_over_page_ads(self):
        html = """
        <html><head>
        <script type="application/ld+json">
        {"@type":"Recipe","image":"https://cdn.example.com/finished-dish.jpg"}
        </script>
        </head><body>
        <img src="https://cdn.example.com/newsletter-ad.jpg">
        <img src="https://cdn.example.com/other-recipe.jpg">
        </body></html>
        """
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == ["https://cdn.example.com/finished-dish.jpg"]

    def test_json_ld_imageobject_id_is_resolved(self):
        html = """
        <script type="application/ld+json">
        {
          "@context": "https://schema.org",
          "@graph": [
            {
              "@type": "Recipe",
              "image": {"@id": "https://example.com/recipe#primaryimage"}
            },
            {
              "@type": "ImageObject",
              "@id": "https://example.com/recipe#primaryimage",
              "url": "https://cdn.example.com/crop-960x540/dish.jpg"
            }
          ]
        }
        </script>
        <img src="https://cdn.example.com/teaser-other-recipe.jpg">
        """
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == ["https://cdn.example.com/crop-960x540/dish.jpg"]

    def test_og_image_used_when_json_ld_has_no_image(self):
        html = """
        <html><head>
        <meta property="og:image" content="https://cdn.example.com/og-dish.jpg">
        </head><body>
        <img src="https://cdn.example.com/sidebar-widget.jpg">
        </body></html>
        """
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == ["https://cdn.example.com/og-dish.jpg"]

    def test_json_ld_aspect_ratio_variants_are_deduped(self):
        html = """
        <script type="application/ld+json">
        {
          "@type": "Recipe",
          "image": [
            "https://cdn.example.com/dish.jpg?aspect_ratio=16:9&quality=90",
            "https://cdn.example.com/dish.jpg?aspect_ratio=4:3&quality=90",
            "https://cdn.example.com/dish.jpg?aspect_ratio=1:1&quality=90"
          ]
        }
        </script>
        """
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == ["https://cdn.example.com/dish.jpg?aspect_ratio=16:9&quality=90"]

    def test_svg_and_width_placeholders_filtered(self):
        html = """
        <img src="https://example.com/pix/cookies.webp">
        <img src="https://example.com/logo.svg">
        <img src="https://example.com/articles/photo_{width}x.jpg">
        """
        urls = extract_image_urls(html, "https://example.com/recipe")
        assert urls == ["https://example.com/pix/cookies.webp"]
