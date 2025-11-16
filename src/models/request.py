"""Request models for Recipe Converter API."""

from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, field_validator

from src.utils.model_selection import ModelSelection


class ConversionRequest(BaseModel):
    """Represents the input to the conversion endpoint."""

    url: HttpUrl = Field(..., description="Recipe URL to extract and convert")
    language: str = Field(
        ...,
        pattern="^[a-z]{2}$",
        description="Target language code (ISO 639-1, e.g., 'en', 'de', 'fr')",
    )
    model: Literal["haiku", "sonet"] = Field(
        default="sonet",
        description="AI model to use for conversion ('haiku' or 'sonet'). Defaults to 'sonet'.",
    )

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
