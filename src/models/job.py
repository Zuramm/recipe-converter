"""Job models for async request handling."""

from datetime import datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from src.models.recipe import Recipe
from src.models.request import ConversionRequest


class JobStatus(str, Enum):
    """Job status enumeration."""

    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"


class JobError(BaseModel):
    """Error information for failed jobs."""

    code: str = Field(..., description="Error code")
    message: str = Field(..., description="Human-readable error message")
    details: Optional[dict] = Field(None, description="Additional error context")


class JobResult(BaseModel):
    """Result information for completed jobs."""

    recipe: Recipe = Field(..., description="Converted recipe JSON matching the schema")


class ConversionJob(BaseModel):
    """Represents an asynchronous conversion job."""

    jobId: str = Field(..., description="Unique job identifier (UUID v4)")
    status: JobStatus = Field(..., description="Current job status")
    createdAt: datetime = Field(..., description="Job creation timestamp")
    updatedAt: datetime = Field(..., description="Last update timestamp")
    completedAt: Optional[datetime] = Field(None, description="Job completion timestamp")
    request: ConversionRequest = Field(..., description="Original conversion request")
    result: Optional[JobResult] = Field(None, description="Conversion result (when completed)")
    error: Optional[JobError] = Field(None, description="Error information (when failed)")
    userId: Optional[str] = Field(None, description="Cognito user sub that owns this job")
    ttl: int = Field(..., description="DynamoDB TTL attribute (Unix timestamp)")
