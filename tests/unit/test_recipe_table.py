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


def _problem_messages(problems):
    return [p.message for p in problems.problems]


def test_multiple_roots_problem_uses_provided_ids():
    rt = _load_recipe_table()
    problems = rt.Problems()
    steps, name = rt.normalize_recipe(
        {
            "name": "Soup",
            "steps": [
                _step("Scratch", [], "scratch-tomatoes"),
                _step("Peel", ["scratch-tomatoes"], "peel-tomatoes"),
                _step("Chop", ["peel-tomatoes"], "chop-tomatoes"),
                _step("Dice", [], "dice-onions"),
                _step("Press", [], "press-garlic"),
                _step("Saute", ["dice-onions", "press-garlic"], "saute-onions-garlic"),
                _step("Add tomatoes", ["saute-onions-garlic"], "add-tomatoes"),
                _step("Add broth", ["add-tomatoes"], "add-broth-spices"),
                _step("Cook", ["add-broth-spices"], "cook-soup"),
                _step("Stir", ["cook-soup"], "stir-tomato-paste"),
                _step("Blend", ["stir-tomato-paste"], "blend-soup"),
                _step("Season", ["blend-soup"], "season-soup"),
                _step("Garnish", ["season-soup"], "garnish-parsley"),
            ],
        },
        problems,
    )
    rt.render_grid(steps, name, problems)
    messages = _problem_messages(problems)
    roots = next(m for m in messages if m.startswith("multiple roots"))
    assert "chop-tomatoes" in roots
    assert "garnish-parsley" in roots
    assert "[2, 12]" not in roots


def test_cycle_problem_uses_provided_ids():
    rt = _load_recipe_table()
    problems = rt.Problems()
    steps, name = rt.normalize_recipe(
        {
            "name": "Loop",
            "steps": [
                _step("Mix", ["bake"], "mix"),
                _step("Bake", ["mix"], "bake"),
            ],
        },
        problems,
    )
    rt.render_grid(steps, name, problems)
    cycle = next(p for p in problems.problems if p.kind == "cycle")
    assert "mix" in cycle.message
    assert "bake" in cycle.message
    assert "dropping mix -> bake" in cycle.message or "dropping bake -> mix" in cycle.message
    assert cycle.broken_by[0] in (0, 1)
    assert cycle.broken_by[1] in (0, 1)


def test_dag_to_tree_problem_uses_provided_ids():
    rt = _load_recipe_table()
    problems = rt.Problems()
    steps, name = rt.normalize_recipe(
        {
            "name": "Share",
            "steps": [
                _step("Chop", [], "chop"),
                _step("Mix", ["chop"], "mix"),
                _step("Bake", ["chop"], "bake"),
            ],
        },
        problems,
    )
    rt.render_grid(steps, name, problems)
    dag = next(p for p in problems.problems if p.kind == "dag-to-tree")
    assert "chop" in dag.message
    assert "mix" in dag.message
    assert "bake" in dag.message
    assert "step 0" not in dag.message


def test_problem_messages_fall_back_to_index_without_id():
    rt = _load_recipe_table()
    problems = rt.Problems()
    steps, name = rt.normalize_recipe(
        {
            "name": "Two trees",
            "steps": [_step("Mix", []), _step("Garnish", [])],
        },
        problems,
    )
    rt.render_grid(steps, name, problems)
    roots = next(p.message for p in problems.problems if p.kind == "multiple roots")
    assert roots == "multiple roots [0, 1]; laid out separately"
