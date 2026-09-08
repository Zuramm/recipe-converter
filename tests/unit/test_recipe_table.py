"""Unit tests for scripts/report/recipe_table.py string step ids."""

import importlib.util
from pathlib import Path


def _load_recipe_table():
    path = Path(__file__).resolve().parents[2] / "scripts" / "report" / "recipe_table.py"
    spec = importlib.util.spec_from_file_location("recipe_table", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _step(title, requires, step_id=None):
    step = {
        "title": title,
        "note": "",
        "ingredients": [],
        "utensils": [],
        "requires": requires,
    }
    if step_id is not None:
        step["id"] = step_id
    return step


def test_string_ids_in_requires_become_indices():
    rt = _load_recipe_table()
    problems = rt.Problems()
    steps, _name = rt.normalize_recipe(
        {
            "name": "Cookies",
            "steps": [
                _step("Mix", [], "mix-dry"),
                _step("Beat", [], "beat-wet"),
                _step("Combine", ["mix-dry", "beat-wet"], "combine"),
            ],
        },
        problems,
    )
    assert steps[2]["requires"] == [0, 1]
    assert not any(p.kind == "invalid requires" for p in problems.problems)


def test_render_steps_without_id_does_not_crash():
    rt = _load_recipe_table()
    problems = rt.Problems()
    steps, name = rt.normalize_recipe(
        {"name": "Cookies", "steps": [_step("Mix", []), _step("Bake", [0])]},
        problems,
    )
    html = rt.render_grid(steps, name, problems)
    assert "Mix" in html
    assert "Bake" in html


def test_integer_requires_still_work():
    rt = _load_recipe_table()
    problems = rt.Problems()
    steps, _name = rt.normalize_recipe(
        {
            "name": "Cookies",
            "steps": [_step("Mix", []), _step("Bake", [0])],
        },
        problems,
    )
    assert steps[1]["requires"] == [0]
    assert not any(p.kind == "invalid requires" for p in problems.problems)


def test_string_id_tree_renders_without_dropping_edges():
    rt = _load_recipe_table()
    problems = rt.Problems()
    steps, name = rt.normalize_recipe(
        {
            "name": "Cookies",
            "steps": [
                _step("Mix", [], "mix"),
                _step("Bake", ["mix"], "bake"),
            ],
        },
        problems,
    )
    html = rt.render_grid(steps, name, problems)
    assert "mix" in html
    assert "bake" in html
    assert steps[1]["requires"] == [0]
    assert not any("unknown" in p.message for p in problems.problems)


def test_integer_requires_are_indexes_even_when_ids_are_numeric():
    """Legacy requires: [1] means array index 1, not the step whose id is 1."""
    rt = _load_recipe_table()
    problems = rt.Problems()
    steps, _name = rt.normalize_recipe(
        {
            "name": "Cookies",
            "steps": [
                _step("First", [], 1),
                _step("Second", [1], 2),
            ],
        },
        problems,
    )
    assert steps[1]["requires"] == [1]
    assert not any(p.kind == "invalid requires" for p in problems.problems)
