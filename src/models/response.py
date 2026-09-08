"""Response models for Recipe Converter API."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field

from src.models.job import JobError, JobResult
from src.models.recipe import Recipe


class ConversionResponse(BaseModel):
    """Represents the successful output from the conversion endpoint."""

    recipe: Recipe = Field(..., description="The validated recipe object matching the schema")


class ErrorDetails(BaseModel):
    """Additional error context."""

    model_config = ConfigDict(extra="allow")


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
    websocketUrl: Optional[str] = Field(
        None,
        description="WebSocket URL for status updates; fetch result via GET /status/{jobId}",
    )


class JobStatusResponse(BaseModel):
    """Response for job status endpoint."""

    jobId: str = Field(..., description="Unique job identifier")
    status: str = Field(..., description="Current job status")
    createdAt: datetime = Field(..., description="Job creation timestamp")
    updatedAt: datetime = Field(..., description="Last update timestamp")
    completedAt: Optional[datetime] = Field(None, description="Job completion timestamp")
    model: Optional[str] = Field(
        None, description="AI model used for conversion ('haiku' or 'sonet')"
    )
    result: Optional[JobResult] = Field(None, description="Conversion result (when completed)")
    error: Optional[JobError] = Field(None, description="Error information (when failed)")
