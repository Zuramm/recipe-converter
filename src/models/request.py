"""Request models for Recipe Converter API."""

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
    model: str = Field(
        default="sonet",
        description="AI model to use for conversion. See GET /models for valid ids. Defaults to 'sonet'.",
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

    @field_validator("model")
    @classmethod
    def validate_known_model(cls, v: str) -> str:
        if not ModelSelection.is_valid_model(v):
            valid = ", ".join(ModelSelection.list_model_ids())
            raise ValueError(f"Invalid model '{v}'. Valid models: {valid}")
        return v
