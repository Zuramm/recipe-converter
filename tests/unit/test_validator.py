"""Unit tests for recipe validator."""

import json
from pathlib import Path

import pytest

from src.services.validator import (
    validate_indices,
    validate_json_schema,
    validate_tree_structure,
)


@pytest.fixture
def sample_recipes():
    """Load sample recipes from fixtures."""
    fixtures_path = Path(__file__).parent.parent / "fixtures" / "sample_recipes.json"
    with open(fixtures_path, "r") as f:
        return json.load(f)


@pytest.fixture
def valid_recipe(sample_recipes):
    """Get a valid recipe from fixtures."""
    return sample_recipes["valid_recipes"][0]


@pytest.fixture
def valid_recipe_with_dependencies(sample_recipes):
    """Get a valid recipe with step dependencies."""
    return sample_recipes["valid_recipes"][1]


class TestJSONSchemaValidation:
    """Test JSON schema validation."""

    def test_valid_recipe_passes_schema_validation(self, valid_recipe):
        """Valid recipe should pass JSON schema validation."""
        errors = validate_json_schema(valid_recipe)
        assert len(errors) == 0

    def test_missing_required_field_fails(self, valid_recipe):
        """Recipe missing required field should fail validation."""
        invalid = valid_recipe.copy()
        del invalid["name"]
        errors = validate_json_schema(invalid)
        assert len(errors) > 0
        assert any(e.type == "JSON_SCHEMA_ERROR" for e in errors)

    def test_recipe_without_images_property_valid(self, valid_recipe):
        """Recipe without images property should still validate (backward compatibility)."""
        # Remove images if present
        recipe_without_images = valid_recipe.copy()
        recipe_without_images.pop("images", None)
        errors = validate_json_schema(recipe_without_images)
        assert len(errors) == 0

    def test_recipe_with_empty_images_array_valid(self, valid_recipe):
        """Recipe with empty images array should validate."""
        recipe_with_empty_images = valid_recipe.copy()
        recipe_with_empty_images["images"] = []
        errors = validate_json_schema(recipe_with_empty_images)
        assert len(errors) == 0

    def test_recipe_with_images_property_valid(self, valid_recipe):
        """Recipe with images property should validate."""
        recipe_with_images = valid_recipe.copy()
        recipe_with_images["images"] = [
            "https://example.com/image1.jpg",
            "https://example.com/image2.jpg",
        ]
        errors = validate_json_schema(recipe_with_images)
        assert len(errors) == 0

    def test_invalid_field_type_fails(self, valid_recipe):
        """Recipe with invalid field type should fail validation."""
        invalid = valid_recipe.copy()
        invalid["preparationDuration"] = 123  # Should be string
        errors = validate_json_schema(invalid)
        assert len(errors) > 0

    def test_additional_properties_are_allowed(self, valid_recipe):
        extra = valid_recipe.copy()
        extra["unexpectedRoot"] = True
        extra["steps"] = [dict(step, extraStepField="x") for step in extra["steps"]]
        extra["ingredients"] = [dict(ing, extraIng="y") for ing in extra["ingredients"]]
        errors = validate_json_schema(extra)
        assert errors == []


class TestIndexValidation:
    """Test index validation."""

    def test_valid_indices_pass(self, valid_recipe_with_dependencies):
        """Recipe with valid indices should pass validation."""
        errors = validate_indices(valid_recipe_with_dependencies)
        assert len(errors) == 0

    def test_invalid_index_out_of_bounds_fails(self):
        """Recipe with index out of bounds should fail."""
        recipe = {
            "steps": [
                {"requires": []},
                {"requires": [5]},  # Invalid: only 2 steps (0-1)
            ]
        }
        errors = validate_indices(recipe)
        assert len(errors) > 0
        assert any(e.type == "INVALID_INDEX" for e in errors)

    def test_negative_index_fails(self):
        """Recipe with negative index should fail."""
        recipe = {
            "steps": [
                {"requires": []},
                {"requires": [-1]},  # Invalid: negative index
            ]
        }
        errors = validate_indices(recipe)
        assert len(errors) > 0
        assert any(e.type == "INVALID_INDEX" for e in errors)

    def test_stringified_index_still_valid(self):
        """Legacy string indexes like '0' are accepted."""
        recipe = {
            "steps": [
                {"requires": []},
                {"requires": ["0"]},
            ]
        }
        errors = validate_indices(recipe)
        assert errors == []

    def test_unknown_string_id_fails(self):
        recipe = {
            "steps": [
                {"requires": []},
                {"requires": ["nope"]},
            ]
        }
        errors = validate_indices(recipe)
        assert len(errors) > 0
        assert any(e.type == "INVALID_INDEX" for e in errors)

    def test_string_step_ids_in_requires_are_valid(self):
        recipe = {
            "steps": [
                {"id": "mix", "requires": []},
                {"id": "bake", "requires": ["mix"]},
            ]
        }
        errors = validate_indices(recipe)
        assert errors == []
        assert validate_tree_structure(recipe) == []


class TestTreeStructureValidation:
    """Test tree structure validation."""

    def test_valid_tree_passes(self, valid_recipe_with_dependencies):
        """Valid tree structure should pass validation."""
        errors = validate_tree_structure(valid_recipe_with_dependencies)
        assert len(errors) == 0

    def test_multiple_roots_fails(self):
        """Two final steps (nothing requires either) should fail."""
        recipe = {
            "steps": [
                {"requires": []},
                {"requires": []},
            ]
        }
        errors = validate_tree_structure(recipe)
        assert len(errors) > 0
        assert any(e.type == "MULTIPLE_ROOTS" for e in errors)

    def test_two_unjoined_branches_are_multiple_roots(self):
        """Parallel chains that never meet have two final steps."""
        recipe = {
            "steps": [
                {"requires": []},
                {"requires": [0]},
                {"requires": []},
                {"requires": [2]},
            ]
        }
        errors = validate_tree_structure(recipe)
        assert any(e.type == "MULTIPLE_ROOTS" for e in errors)
        roots = next(e.details["root_indices"] for e in errors if e.type == "MULTIPLE_ROOTS")
        assert roots == [1, 3]

    def test_no_root_fails(self):
        """Tree with no final step should fail."""
        recipe = {
            "steps": [
                {"requires": [1]},
                {"requires": [0]},  # Cycle, but also no root
            ]
        }
        errors = validate_tree_structure(recipe)
        assert any(e.type in ["NO_ROOT", "CYCLE_DETECTED"] for e in errors)

    def test_cycle_detected_fails(self):
        """Tree with cycle should fail."""
        recipe = {
            "steps": [
                {"requires": [1]},  # Step 0 requires step 1
                {"requires": [0]},  # Step 1 requires step 0 (cycle)
            ]
        }
        errors = validate_tree_structure(recipe)
        assert len(errors) > 0
        assert any(e.type == "CYCLE_DETECTED" for e in errors)

    def test_shared_parent_fails(self):
        """A step used by two later steps is not a tree."""
        recipe = {
            "steps": [
                {"requires": []},
                {"requires": [0]},
                {"requires": [0]},
            ]
        }
        errors = validate_tree_structure(recipe)
        assert len(errors) > 0
        assert any(e.type == "SHARED_PARENT" for e in errors)

    def test_parallel_leaves_joining_one_root_passes(self):
        """Several starting steps may join into one final step."""
        recipe = {
            "steps": [
                {"requires": []},  # 0 Mix dry
                {"requires": []},  # 1 Beat wet
                {"requires": [0, 1]},  # 2 Combine
                {"requires": []},  # 3 Preheat
                {"requires": [2]},  # 4 Scoop
                {"requires": [4, 3]},  # 5 Bake
                {"requires": [5]},  # 6 Cool (final)
            ]
        }
        errors = validate_tree_structure(recipe)
        assert errors == []

    def test_linear_chain_passes(self):
        """A linear dependency chain is a valid tree."""
        recipe = {
            "steps": [
                {"requires": []},
                {"requires": [0]},
                {"requires": [1]},
            ]
        }
        errors = validate_tree_structure(recipe)
        assert errors == []

    def test_multiple_roots_message_uses_step_ids_not_indexes(self):
        recipe = {
            "steps": [
                {"id": "chop", "title": "Chop", "requires": []},
                {"id": "simmer", "title": "Simmer", "requires": [0]},
                {"id": "dice", "title": "Dice", "requires": []},
                {"id": "garnish", "title": "Garnish", "requires": [2]},
            ]
        }
        errors = validate_tree_structure(recipe)
        error = next(e for e in errors if e.type == "MULTIPLE_ROOTS")
        assert error.details["root_indices"] == [1, 3]
        assert error.details["root_ids"] == ["simmer", "garnish"]
        assert "simmer" in error.message
        assert "garnish" in error.message
        assert "final step" in error.message
        assert "[1, 3]" not in error.message
        assert "root" not in error.message.lower()

    def test_shared_parent_message_uses_step_ids(self):
        recipe = {
            "steps": [
                {"id": "chop", "requires": []},
                {"id": "mix", "requires": [0]},
                {"id": "fry", "requires": [0]},
            ]
        }
        errors = validate_tree_structure(recipe)
        error = next(e for e in errors if e.type == "SHARED_PARENT")
        assert "chop" in error.message
        assert "mix" in error.message
        assert "fry" in error.message
        assert "Step 0" not in error.message

    def test_invalid_index_message_uses_step_id(self):
        recipe = {
            "steps": [
                {"id": "chop", "requires": []},
                {"id": "mix", "requires": [99]},
            ]
        }
        errors = validate_indices(recipe)
        assert errors
        assert "mix" in errors[0].message
        assert "Step 1" not in errors[0].message
        assert "valid range" not in errors[0].message
