"""Pydantic models for Recipe, Step, and Ingredient entities."""

from typing import Any, List, Optional, Literal

from pydantic import BaseModel, Field, HttpUrl, SerializerFunctionWrapHandler, model_serializer


class IngredientAmount(BaseModel):
    """Amount object for ingredient with value and unit."""

    value: float = Field(..., gt=0, description="The numerical quantity of the ingredient")
    unit: Literal["Piece", "Gram", "Liter"] = Field(
        ..., description="The unit of measure (Piece, Gram, or Liter only)"
    )


class Ingredient(BaseModel):
    """Represents a recipe ingredient with name and amount information."""

    name: str = Field(..., min_length=1, description="Name of the ingredient")
    amount: Optional[IngredientAmount] = Field(
        None, description="Amount object or null for 'to taste'"
    )


class Step(BaseModel):
    """Represents a single cooking operation within a recipe."""

    title: str = Field(..., description="Operation name in the target language")
    note: str = Field(..., description="Additional details in the target language")
    ingredients: List[Ingredient] = Field(
        ..., description="Array of ingredient objects used in this specific step"
    )
    utensils: List[str] = Field(..., description="Array of tools/equipment needed for this step")
    requires: List[int] = Field(
        ...,
        description="Array of 0-based step indices that must be completed before this step",
    )


class Recipe(BaseModel):
    """Represents a complete cooking recipe with structured information."""

    name: str = Field(..., description="The name of the recipe")
    description: str = Field(..., description="A brief description of the recipe")
    preparationDuration: str = Field(
        ...,
        description="Active working time in ISO 8601 duration format (e.g., 'PT10M')",
    )
    cookingDuration: str = Field(
        ...,
        description="Total cooking time including preparation in ISO 8601 duration format",
    )
    sourceName: Optional[str] = Field(None, description="Name of the source (if available)")
    sourceUrl: Optional[HttpUrl] = Field(
        None, description="The provided source URL for the recipe, if any"
    )
    ingredients: List[Ingredient] = Field(
        ...,
        description="Consolidated list of all unique ingredients used in the recipe",
    )
    steps: List[Step] = Field(
        ..., description="Array of step objects outlining the cooking process"
    )
    images: Optional[List[HttpUrl]] = Field(
        default_factory=list,
        description="Array of image URLs relevant to the recipe",
    )

    @model_serializer(mode="wrap")
    def _serialize(self, serializer: SerializerFunctionWrapHandler) -> Any:
        """Omit unset optional fields.

        ``sourceUrl`` and ``sourceName`` are optional strings in the JSON schema.
        A missing source (text conversions) is ``None`` on the model, and including
        those keys as JSON ``null`` fails schema validation when the job is saved.
        Nested nulls, such as an ingredient amount of "to taste", stay.
        """
        data = serializer(self)
        if not isinstance(data, dict):
            return data
        return {key: value for key, value in data.items() if value is not None}
