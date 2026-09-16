"""Unit tests for recipe-to-Mermaid conversion."""

from src.inspect.mermaid import recipe_to_mermaid

CUT = {
    "title": "Cut",
    "note": "into strips",
    "ingredients": [{"name": "turkey", "amount": {"value": 300.0, "unit": "Gram"}}],
    "utensils": ["knife"],
    "requires": [],
}

FRY = {
    "title": "Fry",
    "note": "",
    "ingredients": [],
    "utensils": ["pan"],
    "requires": [0],
}


def test_recipe_to_mermaid_labels_and_edges():
    source = recipe_to_mermaid({"steps": [CUT, FRY]})
    assert source.startswith("stateDiagram-v2")
    assert "s0 : **Cut** <br> _into strips_ <br> 300 Gram turkey <br> using knife" in source
    assert "s1 : **Fry** <br> using pan" in source
    assert "s0 --> s1" in source
    fry_line = [line for line in source.splitlines() if line.strip().startswith("s1 :")][0]
    assert "_" not in fry_line.replace("s1 :", "")


def test_recipe_to_mermaid_omits_empty_note_ingredients_utensils():
    source = recipe_to_mermaid(
        {
            "steps": [
                {"title": "Rest", "note": "", "ingredients": [], "utensils": [], "requires": []}
            ]
        }
    )
    assert "s0 : **Rest**" in source
    assert "<br>" not in source
    assert "using " not in source


def test_recipe_to_mermaid_string_index_requires():
    source = recipe_to_mermaid({"steps": [CUT, {**FRY, "requires": ["0"]}]})
    assert "s0 --> s1" in source


def test_recipe_to_mermaid_string_step_ids():
    source = recipe_to_mermaid(
        {
            "steps": [
                {**CUT, "id": "cut"},
                {**FRY, "id": "fry", "requires": ["cut"]},
            ]
        }
    )
    assert "s0 --> s1" in source
    assert "s0 : cut **Cut**" in source
    assert "s1 : fry **Fry**" in source


def test_recipe_to_mermaid_requires_by_title():
    source = recipe_to_mermaid(
        {
            "steps": [
                {**CUT, "id": "cut-turkey"},
                {**FRY, "requires": ["Cut"]},
            ]
        }
    )
    assert "s0 --> s1" in source


def test_recipe_to_mermaid_comma_separated_ingredients():
    source = recipe_to_mermaid(
        {
            "steps": [
                {
                    "title": "Mix",
                    "note": "",
                    "ingredients": [
                        {"name": "flour", "amount": {"value": 200, "unit": "Gram"}},
                        {"name": "salt", "amount": None},
                    ],
                    "utensils": ["bowl", "whisk"],
                    "requires": [],
                }
            ]
        }
    )
    assert "200 Gram flour, salt" in source
    assert "using bowl, whisk" in source
    mix_line = [line for line in source.splitlines() if "**Mix**" in line][0]
    assert mix_line.count("<br>") == 2


def test_recipe_to_mermaid_ignores_out_of_range_requires():
    source = recipe_to_mermaid(
        {
            "steps": [
                {**CUT, "requires": [9, 0]},
            ]
        }
    )
    assert "-->" not in source
