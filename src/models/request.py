"""Request models for Recipe Converter API."""

import hashlib
from typing import Optional

from pydantic import BaseModel, Field, HttpUrl, field_validator, model_validator

from src.utils.model_selection import ModelSelection

MAX_RECIPE_TEXT_LENGTH = 50000


class ConversionRequest(BaseModel):
    """Represents the input to the conversion endpoint."""

    url: Optional[HttpUrl] = Field(None, description="Recipe URL to extract and convert")
    text: Optional[str] = Field(
        None,
        max_length=MAX_RECIPE_TEXT_LENGTH,
        description="Recipe text to convert directly, skipping URL extraction",
    )
    language: str = Field(
        ...,
        pattern="^[a-z]{2}$",
        description="Target language code (ISO 639-1, e.g., 'en', 'de', 'fr')",
    )
    model: str = Field(
        default="sonet",
        description="AI model to use for conversion. See GET /models for valid ids. Defaults to 'sonet'.",
    )

    @field_validator("text", mode="before")
    @classmethod
    def normalize_text(cls, v):
        """Treat blank text as omitted so the url-or-text check can run."""
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("text must be a string")
        stripped = v.strip()
        return stripped or None

    @field_validator("model", mode="before")
    @classmethod
    def normalize_model(cls, v):
        """Normalize model parameter: strip whitespace, lowercase and default to sonet."""
        if v is None:
            return ModelSelection.get_default_model()
        # Handle empty string case
        if isinstance(v, str) and not v.strip():
            return ModelSelection.get_default_model()
        return ModelSelection.normalize_model(v)

    @field_validator("model")
    @classmethod
    def validate_known_model(cls, v: str) -> str:
        if not ModelSelection.is_valid_model(v):
            valid = ", ".join(ModelSelection.list_model_ids())
            raise ValueError(f"Invalid model '{v}'. Valid models: {valid}")
        return v

    @model_validator(mode="after")
    def require_url_or_text(self):
        if self.url is not None and self.text is not None:
            raise ValueError("Provide either url or text, not both")
        if self.url is None and self.text is None:
            raise ValueError("Either url or text is required")
        return self

    def identity_value(self) -> str:
        """GSI identity without language: source URL or a hash of posted text."""
        if self.url is not None:
            return str(self.url)
        assert self.text is not None
        digest = hashlib.sha256(self.text.encode("utf-8")).hexdigest()
        return f"text:{digest}"

    def source_url_str(self) -> str:
        """Request URL as a string, or empty when converting posted text."""
        return str(self.url) if self.url is not None else ""
