"""Validation error models for Recipe Converter API."""

from typing import Optional, Literal, Dict, Any
from pydantic import BaseModel, Field


class ValidationError(BaseModel):
    """Represents a detected issue with the recipe structure that prevents acceptance."""

    type: Literal[
        "JSON_SCHEMA_ERROR",
        "INVALID_INDEX",
        "MULTIPLE_ROOTS",
        "SHARED_PARENT",
        "CYCLE_DETECTED",
        "NO_ROOT",
        "POSTPROCESS_ERROR",
    ] = Field(..., description="Error type")
    message: str = Field(..., description="Human-readable error message")
    details: Optional[Dict[str, Any]] = Field(
        None, description="Additional error context (e.g., invalid index value, cycle path)"
    )
