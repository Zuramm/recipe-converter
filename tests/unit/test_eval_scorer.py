"""Unit tests for field-level recipe scoring."""

import json
from pathlib import Path

from src.eval.scorer import score_recipe

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "eval"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_missing_ingredient_lowers_f1_and_is_listed():
    expected = _load("expected_pasta.json")
    produced = _load("produced_missing_onion.json")
    scores = score_recipe(produced, expected)
    assert scores.missing_ingredients.value == ["onion"]
    assert scores.ingredient_f1.value is not None
    assert scores.ingredient_f1.value < 1.0
    assert scores.ingredient_recall.value == 2 / 3


def test_amount_within_ten_percent_is_scored_not_failed():
    expected = _load("expected_pasta.json")
    produced = json.loads(json.dumps(expected))
    produced["ingredients"][0]["amount"]["value"] = 210  # 5% over 200g
    scores = score_recipe(produced, expected)
    assert scores.amount_mae.value is not None
    assert scores.amount_mae.value == 5.0
    assert scores.amount_mean_relative_error.value is not None
    assert scores.amount_mean_relative_error.value < 0.10


def test_piece_amount_must_match_exactly():
    expected = _load("expected_pasta.json")
    produced = json.loads(json.dumps(expected))
    produced["ingredients"][1]["amount"]["value"] = 2
    scores = score_recipe(produced, expected)
    assert scores.amount_mae.value == 0.5


def test_shuffled_step_indices_keep_high_jaccard():
    expected = _load("expected_pasta.json")
    produced = _load("produced_shuffled_steps.json")
    scores = score_recipe(produced, expected)
    assert scores.dependency_jaccard.value == 1.0
    assert scores.step_count_delta.value == 0


def test_structural_failure_still_records_content_scores():
    expected = _load("expected_pasta.json")
    produced = json.loads(json.dumps(expected))
    produced["steps"][1]["requires"] = [99]
    scores = score_recipe(produced, expected)
    assert scores.structural_validity.passed is False
    assert scores.structural_validity.errors
    assert scores.ingredient_f1.value == 1.0


def test_skip_reasons_when_recipes_missing():
    expected = _load("expected_pasta.json")
    none_produced = score_recipe(None, expected)
    assert none_produced.ingredient_f1.skipped_reason == "no_produced_recipe"
    none_expected = score_recipe(expected, None)
    assert none_expected.ingredient_f1.skipped_reason == "no_expected_recipe"
    assert none_expected.structural_validity.passed is not None


def test_equivalent_recipes_are_not_a_total_failure():
    expected = _load("expected_pasta.json")
    produced = json.loads(json.dumps(expected))
    produced["description"] = "Slightly different wording"
    produced["name"] = "Pasta"
    scores = score_recipe(produced, expected)
    assert scores.ingredient_f1.value == 1.0
    assert scores.dependency_jaccard.value == 1.0


def test_string_step_ids_in_requires_score_like_indices():
    expected = _load("expected_pasta.json")
    produced = json.loads(json.dumps(expected))
    for index, step in enumerate(produced["steps"]):
        step["id"] = f"s{index}"
    produced["steps"][1]["requires"] = ["s0"]
    scores = score_recipe(produced, expected)
    assert scores.dependency_jaccard.value == 1.0
    assert scores.structural_validity.passed is True
