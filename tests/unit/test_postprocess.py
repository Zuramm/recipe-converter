"""Unit tests for LLM recipe post-processing."""

from src.models.recipe import Recipe
from src.services.postprocess import postprocess_llm_recipe, reject
from src.services.validator import validate_json_schema


def test_postprocess_fills_defaults_and_remaps_string_ids():
    result = postprocess_llm_recipe(
        {
            "name": "Cookies",
            "steps": [
                {"id": "mix", "title": "Mix", "requires": []},
                {"id": "bake", "title": "Bake", "requires": ["mix"]},
            ],
        },
        source_url="https://example.com/cookies",
    )
    assert result.ok
    assert result.recipe is not None
    assert result.recipe["sourceUrl"] == "https://example.com/cookies"
    assert result.recipe["ingredients"] == []
    assert result.recipe["steps"][1]["requires"] == [0]


def test_postprocess_keeps_integer_requires():
    result = postprocess_llm_recipe(
        {
            "name": "Cookies",
            "steps": [
                {"title": "Mix", "requires": []},
                {"title": "Bake", "requires": [0]},
            ],
        },
        source_url="https://example.com/cookies",
    )
    assert result.ok
    assert result.recipe is not None
    assert result.recipe["steps"][1]["requires"] == [0]


def test_postprocess_rejects_non_object():
    result = postprocess_llm_recipe(["not", "an", "object"])
    assert not result.ok
    assert result.recipe is None
    assert result.errors[0].type == "POSTPROCESS_ERROR"


def test_postprocess_rejects_non_list_steps():
    result = postprocess_llm_recipe({"name": "x", "steps": {"a": {}}})
    assert not result.ok
    assert result.errors[0].type == "POSTPROCESS_ERROR"


def test_reject_helper():
    result = reject("bad output", {"reason": "test"})
    assert not result.ok
    assert result.errors[0].message == "bad output"
    assert result.errors[0].details == {"reason": "test"}


def test_postprocess_turns_exceptions_into_reject():
    result = postprocess_llm_recipe(
        {"name": "Cookies", "preparationDuration": "PT10M"},
        source_url="https://example.com",
    )
    if not result.ok:
        assert result.errors[0].type == "POSTPROCESS_ERROR"
        assert result.errors[0].message


def test_postprocess_normalizes_string_amounts_and_durations():
    result = postprocess_llm_recipe(
        {
            "name": "Cookies",
            "description": "Crisp",
            "preparationDuration": "15m",
            "cookingDuration": "1h 12m",
            "steps": [
                {
                    "id": "mix",
                    "title": "Mix",
                    "note": "",
                    "ingredients": [
                        {"name": "flour", "amount": "330g"},
                        {"name": "egg", "amount": "1"},
                        {"name": "chocolate", "amount": "100-200g"},
                        {"name": "butter", "amount": {"value": "225", "unit": "g"}},
                        {"name": "vanilla", "amount": {"value": 5, "unit": "g"}},
                        {"name": "salt"},
                    ],
                    "utensils": ["bowl"],
                    "requires": [],
                }
            ],
        },
        source_url="https://example.com/cookies",
    )
    assert result.ok
    recipe = result.recipe
    assert recipe is not None
    assert recipe["preparationDuration"] == "PT15M"
    assert recipe["cookingDuration"] == "PT1H12M"
    amounts = {item["name"]: item["amount"] for item in recipe["steps"][0]["ingredients"]}
    assert amounts["flour"] == {"value": 330.0, "unit": "Gram"}
    assert amounts["egg"] == {"value": 1.0, "unit": "Piece"}
    assert amounts["chocolate"] == {"value": 150.0, "unit": "Gram"}
    assert amounts["butter"] == {"value": 225.0, "unit": "Gram"}
    assert amounts["vanilla"] == {"value": 5.0, "unit": "Gram"}
    assert amounts["salt"] is None
    assert validate_json_schema(recipe) == []
    Recipe(**recipe)


def test_postprocess_replaces_empty_source_url():
    result = postprocess_llm_recipe(
        {
            "name": "Cookies",
            "description": "Crisp",
            "preparationDuration": "PT15M",
            "cookingDuration": "PT10M",
            "sourceUrl": "",
            "ingredients": [],
            "steps": [
                {
                    "title": "Mix",
                    "note": "",
                    "ingredients": [],
                    "utensils": [],
                    "requires": [],
                }
            ],
        },
        source_url="https://example.com/cookies",
    )
    assert result.ok
    recipe = result.recipe
    assert recipe is not None
    assert recipe["sourceUrl"] == "https://example.com/cookies"
    assert validate_json_schema(recipe) == []
    Recipe(**recipe)


def test_postprocess_replaces_invalid_source_url():
    result = postprocess_llm_recipe(
        {"name": "Soup", "sourceUrl": "not-a-url"},
        source_url="https://example.com/soup",
    )
    assert result.ok
    assert result.recipe is not None
    assert result.recipe["sourceUrl"] == "https://example.com/soup"


def test_postprocess_omits_source_url_for_text_only():
    result = postprocess_llm_recipe(
        {"name": "Soup", "sourceUrl": "not-a-url"},
        source_url=None,
    )
    assert result.ok
    assert result.recipe is not None
    assert "sourceUrl" not in result.recipe


def test_postprocess_uses_extracted_images_instead_of_model_guess():
    result = postprocess_llm_recipe(
        {
            "name": "Soup",
            "images": ["https://ads.example.com/banner.jpg"],
        },
        source_url="https://example.com/soup",
        image_urls=["https://cdn.example.com/finished-dish.jpg"],
    )
    assert result.ok
    assert result.recipe is not None
    assert result.recipe["images"] == ["https://cdn.example.com/finished-dish.jpg"]


def test_postprocess_clears_images_when_extraction_found_none():
    result = postprocess_llm_recipe(
        {
            "name": "Soup",
            "images": ["https://ads.example.com/banner.jpg"],
        },
        source_url="https://example.com/soup",
        image_urls=[],
    )
    assert result.ok
    assert result.recipe is not None
    assert result.recipe["images"] == []
