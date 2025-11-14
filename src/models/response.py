"""Response models for Recipe Converter API."""

from typing import Optional
from pydantic import BaseModel, Field

from src.models.recipe import Recipe


class ConversionResponse(BaseModel):
    """Represents the successful output from the conversion endpoint."""

    recipe: Recipe = Field(..., description="The validated recipe object matching the schema")


class ErrorDetails(BaseModel):
    """Additional error context."""

    pass  # Additional properties allowed per OpenAPI spec


class ErrorResponse(BaseModel):
    """Represents an error response from the conversion endpoint."""

    error: "ErrorInfo" = Field(..., description="Error information")


class ErrorInfo(BaseModel):
    """Error information object."""

    code: str = Field(
        ...,
        description="Error code",
    )
    message: str = Field(..., description="Human-readable error message")
    details: Optional[ErrorDetails] = Field(None, description="Additional error context")


# Update forward reference
ErrorResponse.model_rebuild()


class JobSubmissionResponse(BaseModel):
    """Response for job submission endpoint."""

    jobId: str = Field(..., description="Unique job identifier")
    status: str = Field(..., description="Current job status")
    message: str = Field(..., description="Human-readable message")
