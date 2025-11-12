"""Request models for Recipe Converter API."""

from pydantic import BaseModel, Field, HttpUrl


class ConversionRequest(BaseModel):
    """Represents the input to the conversion endpoint."""

    url: HttpUrl = Field(..., description="Recipe URL to extract and convert")
    id: str = Field(..., min_length=1, description="Unique identifier for the recipe")
    language: str = Field(
        ...,
        pattern="^[a-z]{2}$",
        description="Target language code (ISO 639-1, e.g., 'en', 'de', 'fr')",
    )
