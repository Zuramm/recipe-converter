"""Post-process LLM recipe JSON into the app recipe shape.

Called before schema/tree validation and before rendering. Return errors
to reject the output (converter retries; renderer surfaces the message).
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
from urllib.parse import urlparse
import re

from src.models.validation import ValidationError
from src.services.validator import remap_step_requires_to_indices


@dataclass
class PostprocessResult:
    """Outcome of LLM recipe post-processing."""

    recipe: Optional[Dict[str, Any]] = None
    errors: List[ValidationError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors and self.recipe is not None


def _fill_if_absent(obj: dict, key: str, default) -> None:
    if key not in obj or obj[key] is None:
        obj[key] = default


def _http_url_or_none(value: Any) -> Optional[str]:
    """Return a stripped http(s) URL, or None if the value cannot be one."""
    if not isinstance(value, str):
        return None
    text = value.strip()
    parsed = urlparse(text)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return text
    return None


def _fill_ingredient_defaults(ingredient: dict) -> None:
    if not isinstance(ingredient, dict):
        return
    _fill_if_absent(ingredient, "name", "")
    if "amount" not in ingredient:
        ingredient["amount"] = None


def _parse_duration(duration: str) -> str:
    """Parse a duration string into a ISO 8601 duration string."""

    if not isinstance(duration, str):
        duration = "" if duration is None else str(duration)
    text = duration.strip()
    if not text:
        return ""
    if re.match(r"^P(?=\d|T)", text):
        return text

    days = 0
    hours = 0
    minutes = 0
    seconds = 0

    match = re.search(r"(\d+)\s*d", text, re.IGNORECASE)
    if match:
        days = int(match.group(1)) or days

    match = re.search(r"(\d+)\s*h", text, re.IGNORECASE)
    if match:
        hours = int(match.group(1)) or hours

    match = re.search(r"(\d+)\s*m", text, re.IGNORECASE)
    if match:
        minutes = int(match.group(1)) or minutes

    match = re.search(r"(\d+)\s*s", text, re.IGNORECASE)
    if match:
        seconds = int(match.group(1)) or seconds

    match = re.match(r"(?P<hours>\d+)\s*:\s*(?P<minutes>\d+)(?:\s+:\s+(?P<seconds>\d+))?", text)
    if match:
        hours = int(match.group("hours")) or 0
        minutes = int(match.group("minutes")) or 0
        seconds = int(match.group("seconds")) or 0

    pt = "P"

    if days > 0:
        pt += f"{days}D"

    pt += "T"

    if hours > 0:
        pt += f"{hours}H"
    if minutes > 0:
        pt += f"{minutes}M"
    if seconds > 0:
        pt += f"{seconds}S"

    if pt == "PT":
        return "PT0S"
    return pt


def _amount(value: float, unit: str) -> Optional[dict]:
    if value <= 0:
        return None
    return {"value": value, "unit": unit}


def _canonicalize_unit(number: float, unit_raw: Any) -> Optional[dict]:
    unit = "" if unit_raw is None else str(unit_raw).strip().lower()
    unit = re.sub(r"[.\s]+", " ", unit).strip()
    aliases = {
        "g": ("Gram", 1.0),
        "gram": ("Gram", 1.0),
        "grams": ("Gram", 1.0),
        "kg": ("Gram", 1000.0),
        "kilogram": ("Gram", 1000.0),
        "kilograms": ("Gram", 1000.0),
        "oz": ("Gram", 28.3495),
        "ounce": ("Gram", 28.3495),
        "ounces": ("Gram", 28.3495),
        "lb": ("Gram", 453.592),
        "lbs": ("Gram", 453.592),
        "pound": ("Gram", 453.592),
        "pounds": ("Gram", 453.592),
        "ml": ("Liter", 0.001),
        "milliliter": ("Liter", 0.001),
        "milliliters": ("Liter", 0.001),
        "millilitre": ("Liter", 0.001),
        "millilitres": ("Liter", 0.001),
        "l": ("Liter", 1.0),
        "liter": ("Liter", 1.0),
        "litre": ("Liter", 1.0),
        "liters": ("Liter", 1.0),
        "tsp": ("Liter", 0.005),
        "teaspoon": ("Liter", 0.005),
        "teaspoons": ("Liter", 0.005),
        "tbsp": ("Liter", 0.015),
        "tablespoon": ("Liter", 0.015),
        "tablespoons": ("Liter", 0.015),
        "cup": ("Liter", 0.24),
        "cups": ("Liter", 0.24),
        "pt": ("Liter", 0.473),
        "pint": ("Liter", 0.473),
        "pints": ("Liter", 0.473),
        "qt": ("Liter", 0.946),
        "quart": ("Liter", 0.946),
        "gal": ("Liter", 3.785),
        "gallon": ("Liter", 3.785),
        "fl oz": ("Liter", 0.03),
        "floz": ("Liter", 0.03),
        "fluid ounce": ("Liter", 0.03),
        "fluid ounces": ("Liter", 0.03),
        "piece": ("Piece", 1.0),
        "pieces": ("Piece", 1.0),
        "pc": ("Piece", 1.0),
        "pcs": ("Piece", 1.0),
        "": ("Piece", 1.0),
    }
    if unit not in aliases:
        return None
    name, factor = aliases[unit]
    return _amount(number * factor, name)


def _parse_amount(amount: Any) -> Optional[dict]:
    """Turn an LLM amount into {value: number, unit: Piece|Gram|Liter} or null."""
    if amount is None:
        return None
    if isinstance(amount, dict):
        try:
            number = float(amount.get("value"))
        except TypeError, ValueError:
            return None
        return _canonicalize_unit(number, amount.get("unit"))
    if isinstance(amount, bool):
        return None
    if isinstance(amount, (int, float)):
        return _amount(float(amount), "Piece")
    if not isinstance(amount, str):
        return None
    text = amount.strip()
    if not text:
        return None
    range_match = re.match(
        r"^(\d+(?:\.\d+)?)\s*[-–]\s*(\d+(?:\.\d+)?)\s*(.*)$", text, re.IGNORECASE
    )
    if range_match:
        number = (float(range_match.group(1)) + float(range_match.group(2))) / 2
        return _canonicalize_unit(number, range_match.group(3) or "g")
    numbered = re.match(r"^(\d+(?:\.\d+)?)\s*(.*)$", text)
    if numbered:
        number = float(numbered.group(1))
        rest = numbered.group(2).strip()
        return _canonicalize_unit(number, rest)
    return None


def fill_recipe_defaults(recipe_data: dict, source_url: str) -> None:
    """Fill missing required fields with empty/zero values instead of failing validation."""
    _fill_if_absent(recipe_data, "name", "")
    _fill_if_absent(recipe_data, "description", "")
    _fill_if_absent(recipe_data, "preparationDuration", "")
    _fill_if_absent(recipe_data, "cookingDuration", "")
    # Empty or invalid sourceUrl fails Pydantic HttpUrl. Prefer the conversion
    # request URL; otherwise keep a valid model URL; otherwise omit the field.
    resolved_source_url = _http_url_or_none(source_url) or _http_url_or_none(
        recipe_data.get("sourceUrl")
    )
    if resolved_source_url:
        recipe_data["sourceUrl"] = resolved_source_url
    else:
        recipe_data.pop("sourceUrl", None)
    _fill_if_absent(recipe_data, "steps", [])
    _fill_if_absent(recipe_data, "ingredients", [])
    _fill_if_absent(recipe_data, "images", [])

    recipe_data["preparationDuration"] = (
        _parse_duration(recipe_data["preparationDuration"]) or "PT0S"
    )
    recipe_data["cookingDuration"] = _parse_duration(recipe_data["cookingDuration"]) or "PT0S"

    for ingredient in recipe_data.get("ingredients") or []:
        if isinstance(ingredient, dict):
            _fill_ingredient_defaults(ingredient)
            ingredient["amount"] = _parse_amount(ingredient.get("amount"))

    for step in recipe_data.get("steps") or []:
        if not isinstance(step, dict):
            continue
        _fill_if_absent(step, "title", "")
        _fill_if_absent(step, "note", "")
        _fill_if_absent(step, "ingredients", [])
        _fill_if_absent(step, "utensils", [])
        _fill_if_absent(step, "requires", [])
        for ingredient in step.get("ingredients") or []:
            if isinstance(ingredient, dict):
                _fill_ingredient_defaults(ingredient)
                ingredient["amount"] = _parse_amount(ingredient.get("amount"))

    remap_step_requires_to_indices(recipe_data)


def reject(message: str, details: Optional[dict] = None) -> PostprocessResult:
    """Fail post-processing. Converter retries; renderer shows the message."""
    return PostprocessResult(
        recipe=None,
        errors=[
            ValidationError(
                type="POSTPROCESS_ERROR",
                message=message,
                details=details or {},
            )
        ],
    )


def postprocess_llm_recipe(
    raw: Any,
    *,
    source_url: Optional[str] = None,
    image_urls: Optional[List[str]] = None,
) -> PostprocessResult:
    """Turn LLM recipe JSON into the app recipe object.

    Fills missing fields and remaps string step ids in ``requires`` to
    0-based indexes. When ``image_urls`` is provided (including an empty
    list), it replaces any ``images`` the model returned. Return
    ``reject(...)`` to fail the attempt before validation and rendering.
    """
    if not isinstance(raw, dict):
        return reject(
            "LLM output is not a JSON object",
            {"type": type(raw).__name__},
        )

    data = copy.deepcopy(raw)
    if "steps" in data and data["steps"] is not None and not isinstance(data["steps"], list):
        return reject(
            "steps must be an array",
            {"type": type(data["steps"]).__name__},
        )

    url = source_url if source_url is not None else data.get("sourceUrl") or ""
    try:
        fill_recipe_defaults(data, str(url))
    except Exception as exc:
        return reject(f"{type(exc).__name__}: {exc}")

    if image_urls is not None:
        # Structured extraction is more reliable than LLM URL guessing.
        data["images"] = [u for u in image_urls if _http_url_or_none(u)]

    return PostprocessResult(recipe=data, errors=[])
