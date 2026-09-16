#!/usr/bin/env python3
"""
Export a recipe's step dependency graph as a CSS Grid HTML page, cloning the
look of the app's CookieRecipe/Step composables (ViewRecipe.kt): parallel
prep steps side by side, sequential steps stacked, cyan cards.

The renderer is forgiving: missing fields are defaulted, cycles are broken,
DAGs are reduced to trees, and multiple roots are laid out as separate
trees stacked vertically. Every problem is printed to stderr with step ids;
graph edits also name the ids that changed.

Input format: either a full recipe object with a `steps` array,
  {"name": "Creamy Turkey Strips", "steps": [ ... ]}
or a dict of steps keyed by id, or a bare array of steps:
  [
    {
      "title": "Cut",
      "note": "",
      "ingredients": [{"name": "turkey strips", "amount": {"value": 300.0, "unit": "Gram"}}],
      "utensils": [],
      "requires": []
    },
    ...
  ]

Layout rule (reverse-engineered from CookieRecipe in ViewRecipe.kt):
  - Layout walks from the root (final step, bottom of the grid). Each child
    of a step attaches at that step's top: the first child in the same
    column (stacked above), the second one column to the right, the third
    two columns to the right, and so on. Taller child trees extend further
    toward the leaves; siblings share the same attachment row.
  - Corner radii come from the step's role in the tree: a leaf (no
    `requires`) is top-rounded, the root (nothing requires it) is
    bottom-rounded, and a non-first child is bottom-right rounded.

Usage:
    cat recipe.json | python scripts/report/recipe_table.py
    python scripts/report/recipe_table.py < recipe.json
"""

from __future__ import annotations

import html
import json
import re
import sys
import random
import string
from typing import Any
from pathlib import Path

PAGE_TEMPLATE = """<div class="recipe-table" style="--lane-count: {lane_count}; --gap: {gap}px;">
{problems}<div class="grid">
{cards}
<svg class="graph">
    <defs>
        <!-- Define the arrowhead marker -->
        <marker id="arrow" viewBox="0 0 10 10" refX="5" refY="5"
                markerWidth="6" markerHeight="6" orient="auto-start-reverse">
            <path d="M 0 0 L 10 5 L 0 10 z" fill="none" stroke="red" stroke-width="2" />
        </marker>
    </defs>
    {connections}
</svg>
</div>
</div>"""

CARD_TEMPLATE = """<div data-index="{index}" class="step" style="grid-column: {column}; grid-row: {row_start} / {row_end}; border-radius: {radius}; margin-top: {margin_top}px; align-self: {align_self};">
<p class="title"><span class="idx">{label}</span> {title}</p>
{note}{ingredients}{utensils}</div>"""

CONNECTION_TEMPLATE = """<path data-from="{from_}" data-to="{to}" stroke="red" fill="none" stroke-width="2" marker-end="url(#arrow)" />"""

GAP = 12
BIG_RADIUS = 16

STEP_FIELDS: tuple[tuple[str, Any], ...] = (
    ("title", ""),
    ("note", ""),
    ("ingredients", []),
    ("utensils", []),
    ("requires", []),
)


class Problems:
    """Collect renderer issues and echo each one to stderr."""

    def __init__(self) -> None:
        self.problems: list[Problem] = []

    def report(self, problem: Problem) -> None:
        self.problems.append(problem)
        line = f"{problem.kind}: {problem.message}"
        print(f"recipe_table: {line}", file=sys.stderr)


class Problem:
    def __init__(self, kind: str, message: str) -> None:
        self.kind = kind
        self.message = message


class InvalidStepProblem(Problem):
    def __init__(self, index: int, item: Any) -> None:
        super().__init__(
            "invalid step",
            f"step {step_label(item, index)} is {type(item).__name__}, defaulted to empty step",
        )
        self.index = index
        self.item = item


class MissingFieldProblem(Problem):
    def __init__(self, index: int, field: str, default: Any, label: str | None = None) -> None:
        shown = label if label is not None else str(index)
        super().__init__(
            "missing field", f"step {shown} missing '{field}', defaulted to {default!r}"
        )
        self.index = index
        self.field = field
        self.default = default


class InvalidFieldProblem(Problem):
    def __init__(
        self, index: int, field: str, value: Any, default: Any, label: str | None = None
    ) -> None:
        shown = label if label is not None else str(index)
        super().__init__(
            "invalid field",
            f"step {shown} '{field}' is {type(value).__name__}, defaulted to {default!r}",
        )
        self.index = index
        self.field = field
        self.value = value
        self.default = default


class InvalidRequiresNotAnIntProblem(Problem):
    def __init__(self, index: int, requires: Any, label: str | None = None) -> None:
        shown = label if label is not None else str(index)
        super().__init__(
            "invalid requires",
            f"step {shown} requires {requires!r} (not a known step id or index), dropped",
        )
        self.index = index
        self.requires = requires


class InvalidRequiresOutOfRangeProblem(Problem):
    def __init__(self, index: int, requires: int, count: int, label: str | None = None) -> None:
        shown = label if label is not None else str(index)
        super().__init__(
            "invalid requires",
            f"step {shown} requires {requires} (out of range 0..{count - 1}), dropped",
        )
        self.index = index
        self.requires = requires
        self.count = count


class CycleProblem(Problem):
    def __init__(
        self,
        cycle: list[int],
        broken_by: tuple[int, int],
        steps: list[Any] | None = None,
    ) -> None:
        src, dst = broken_by
        super().__init__(
            "cycle",
            f"broke cycle {ids(cycle, steps)} by dropping {label_at(steps, src)} -> {label_at(steps, dst)}",
        )
        self.cycle = cycle
        self.broken_by = broken_by


class InvalidRequiresDuplicateProblem(Problem):
    def __init__(self, index: int, requires: int, steps: list[Any] | None = None) -> None:
        super().__init__(
            "invalid requires",
            f"step {label_at(steps, index)} lists {label_at(steps, requires)} more than once, dropped duplicate",
        )
        self.index = index
        self.requires = requires


class DagToTreeProblem(Problem):
    def __init__(
        self,
        child: int,
        parents: list[int],
        kept: int,
        dropped: list[int],
        steps: list[Any] | None = None,
    ) -> None:
        super().__init__(
            "dag-to-tree",
            f"step {label_at(steps, child)} had multiple parents {ids(parents, steps)}; "
            f"kept {label_at(steps, kept)}, dropped {label_at(steps, child)} from requires of {ids(dropped, steps)}",
        )
        self.child = child
        self.parents = parents
        self.kept = kept
        self.dropped = dropped


class SingleObjectProblem(Problem):
    def __init__(self, index: int, item: Any) -> None:
        super().__init__(
            "single object",
            f"step {step_label(item, index)} is a single object, converted to a one-element array",
        )
        self.index = index
        self.item = item


class StepsIsDictProblem(Problem):
    def __init__(self, index: int, keys: list[Any]) -> None:
        super().__init__(
            "steps is dict",
            f"steps is a dict, converted keys {format_keys(keys)} to indices {ids(list(range(len(keys))))}",
        )
        self.index = index
        self.keys = keys


class InvalidRecipeProblem(Problem):
    def __init__(self, index: int, item: Any) -> None:
        super().__init__(
            "invalid recipe", f"recipe {index} is {type(item).__name__}, defaulted to empty recipe"
        )
        self.index = index
        self.item = item


class InvalidStepIngredientTypeProblem(Problem):
    def __init__(self, index: int, ingredient: Any, label: str | None = None) -> None:
        shown = label if label is not None else str(index)
        super().__init__(
            "invalid step ingredient",
            f"step {shown} ingredient {index} is {type(ingredient).__name__}, defaulted to empty ingredient",
        )
        self.index = index
        self.ingredient = ingredient


class InvalidStepIngredientNameProblem(Problem):
    def __init__(self, index: int, ingredient: Any, label: str | None = None) -> None:
        shown = label if label is not None else str(index)
        super().__init__(
            "invalid step ingredient",
            f"step {shown} ingredient {index} is {type(ingredient).__name__}, defaulted to empty ingredient",
        )
        self.index = index
        self.ingredient = ingredient


class DisconnectedStepProblem(Problem):
    def __init__(
        self, leftover: list[int], roots: list[int], steps: list[Any] | None = None
    ) -> None:
        super().__init__(
            "disconnected",
            f"steps {ids(leftover, steps)} not reachable from roots {ids(roots, steps)}; laid out separately",
        )
        self.leftover = leftover
        self.roots = roots


class MultipleRootsProblem(Problem):
    def __init__(self, roots: list[int], steps: list[Any] | None = None) -> None:
        super().__init__(
            "multiple roots", f"multiple roots {ids(roots, steps)}; laid out separately"
        )
        self.roots = roots


def step_label(step: Any, index: int) -> str:
    if isinstance(step, dict):
        sid = step.get("id")
        if sid not in (None, ""):
            return str(sid)
    return str(index)


def label_at(steps: list[Any] | None, index: int) -> str:
    if steps is None or index < 0 or index >= len(steps):
        return str(index)
    return step_label(steps[index], index)


def ids(values: list[int], steps: list[Any] | None = None) -> str:
    return "[" + ", ".join(label_at(steps, v) for v in values) + "]"


def as_int(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        text = value.strip()
        if text.lstrip("-").isdigit():
            return int(text)
    return None


def looks_like_step(item: Any) -> bool:
    if not isinstance(item, dict):
        return False
    return bool({"title", "note", "ingredients", "utensils", "requires"} & item.keys())


def format_keys(values: list[Any]) -> str:
    parts: list[str] = []
    for value in values:
        number = as_int(value)
        parts.append(
            str(number) if number is not None and str(value).strip() == str(number) else repr(value)
        )
    return "[" + ", ".join(parts) + "]"


def collect_step_id_map(items: list[Any]) -> dict[Any, int]:
    """Map each step's `id` (string or number) to its array index."""
    mapping: dict[Any, int] = {}
    for index, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        sid = item.get("id")
        if sid is None or sid == "":
            continue
        mapping[sid] = index
        mapping[str(sid)] = index
    return mapping


def remap_requires(requires: Any, id_to_index: dict[Any, int], step_count: int) -> list[Any]:
    """Resolve requires entries to array indices.

    Integers in range are always 0-based indexes (legacy). Strings match a
    step id first, then a numeric index. Out-of-range integers may still
    match a dict-keyed id (e.g. key 10 in a 2-step map).
    """
    if requires is None:
        return []
    if not isinstance(requires, list):
        requires = [requires]
    remapped: list[Any] = []
    for req in requires:
        if isinstance(req, bool):
            remapped.append(req)
            continue
        if isinstance(req, int):
            if 0 <= req < step_count:
                remapped.append(req)
                continue
            if req in id_to_index:
                remapped.append(id_to_index[req])
                continue
            remapped.append(req)
            continue
        if isinstance(req, str):
            if req in id_to_index:
                remapped.append(id_to_index[req])
                continue
            number = as_int(req)
            if number is not None and 0 <= number < step_count:
                remapped.append(number)
                continue
            remapped.append(req)
            continue
        remapped.append(req)
    return remapped


def apply_requires_remap(items: list[Any], id_to_index: dict[Any, int]) -> None:
    count = len(items)
    for item in items:
        if isinstance(item, dict) and "requires" in item:
            item["requires"] = remap_requires(item.get("requires"), id_to_index, count)


def coerce_steps(steps_raw: Any, problems: Problems) -> list[Any]:
    """Accept a steps array, a single step object, or a dict keyed by id."""
    if isinstance(steps_raw, list):
        return steps_raw
    if not isinstance(steps_raw, dict):
        problems.report(InvalidFieldProblem(0, "steps", steps_raw, []))
        return []
    if not steps_raw:
        problems.report(InvalidFieldProblem(0, "steps", steps_raw, []))
        return []

    keys = list(steps_raw.keys())
    numeric_keys = all(as_int(key) is not None for key in keys)
    if looks_like_step(steps_raw) and not numeric_keys:
        problems.report(SingleObjectProblem(0, steps_raw))
        return [steps_raw]

    ordered_keys = sorted(
        keys,
        key=lambda key: (0, as_int(key)) if as_int(key) is not None else (1, str(key)),
    )
    id_to_index: dict[Any, int] = {}
    for index, key in enumerate(ordered_keys):
        id_to_index[key] = index
        id_to_index[str(key)] = index
        number = as_int(key)
        if number is not None:
            id_to_index[number] = index

    problems.report(StepsIsDictProblem(0, ordered_keys))

    items: list[Any] = []
    for key in ordered_keys:
        item = steps_raw[key]
        if isinstance(item, dict):
            item = dict(item)
            if "id" not in item or item.get("id") in (None, ""):
                item["id"] = key
        items.append(item)
    apply_requires_remap(items, {**id_to_index, **collect_step_id_map(items)})
    return items


def css_tag(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    random_tag = "".join(random.choice(string.ascii_uppercase + string.digits) for _ in range(8))
    return f"recipe-table-{slug or 'recipe'}-{random_tag}"


def normalize_recipe(raw: Any, problems: Problems) -> tuple[list[dict[str, Any]], str]:
    if isinstance(raw, dict):
        if "name" not in raw or raw.get("name") in (None, ""):
            problems.report(MissingFieldProblem(0, "name", "Recipe Steps"))
            name = "Recipe Steps"
        else:
            name = str(raw.get("name"))
        if "steps" not in raw:
            problems.report(MissingFieldProblem(0, "steps", []))
            steps_raw: Any = []
        else:
            steps_raw = coerce_steps(raw.get("steps"), problems)
    elif isinstance(raw, list):
        name = "Recipe Steps"
        steps_raw = raw
    else:
        problems.report(InvalidRecipeProblem(0, raw))
        return [], "Recipe Steps"

    apply_requires_remap(steps_raw, collect_step_id_map(steps_raw))

    steps = [normalize_step(item, i, problems) for i, item in enumerate(steps_raw)]
    return steps, name


def normalize_step(item: Any, index: int, problems: Problems) -> dict[str, Any]:
    if not isinstance(item, dict):
        problems.report(InvalidStepProblem(index, item))
        item = {}

    label = step_label(item, index)
    step: dict[str, Any] = {}
    for field, default in STEP_FIELDS:
        if field not in item:
            problems.report(MissingFieldProblem(index, field, default, label=label))
            step[field] = [] if isinstance(default, list) else default
            continue
        step[field] = item[field]

    if not isinstance(step["title"], str):
        step["title"] = "" if step["title"] is None else str(step["title"])
    if not isinstance(step["note"], str):
        step["note"] = "" if step["note"] is None else str(step["note"])

    if not isinstance(step["ingredients"], list):
        problems.report(
            InvalidFieldProblem(index, "ingredients", step["ingredients"], [], label=label)
        )
        step["ingredients"] = []
    if not isinstance(step["utensils"], list):
        problems.report(InvalidFieldProblem(index, "utensils", step["utensils"], [], label=label))
        step["utensils"] = []
    else:
        step["utensils"] = [str(u) for u in step["utensils"]]

    if not isinstance(step["requires"], list):
        problems.report(InvalidFieldProblem(index, "requires", step["requires"], [], label=label))
        step["requires"] = []
    else:
        cleaned: list[int] = []
        for req in step["requires"]:
            if isinstance(req, bool) or not isinstance(req, int):
                problems.report(InvalidRequiresNotAnIntProblem(index, req, label=label))
                continue
            cleaned.append(req)
        step["requires"] = cleaned

    if "id" in item and item["id"] not in (None, ""):
        step["id"] = item["id"]

    return step


def valid_requires(step: dict[str, Any], step_count: int) -> list[int]:
    return [r for r in (step.get("requires") or []) if isinstance(r, int) and 0 <= r < step_count]


def clean_requires(steps: list[dict[str, Any]], problems: Problems) -> None:
    count = len(steps)
    for i, step in enumerate(steps):
        cleaned: list[int] = []
        seen: set[int] = set()
        label = step_label(step, i)
        for req in list(step.get("requires") or []):
            if not isinstance(req, int) or isinstance(req, bool):
                problems.report(InvalidRequiresNotAnIntProblem(i, req, label=label))
                continue
            if req < 0 or req >= count:
                problems.report(InvalidRequiresOutOfRangeProblem(i, req, count, label=label))
                continue
            if req == i:
                problems.report(CycleProblem([i], (i, i), steps=steps))
                continue
            if req in seen:
                problems.report(InvalidRequiresDuplicateProblem(i, req, steps=steps))
                continue
            seen.add(req)
            cleaned.append(req)
        step["requires"] = cleaned


def find_cycle(steps: list[dict[str, Any]]) -> list[int] | None:
    """Return a cycle path [a, b, ..., a] following requires edges, if any."""
    count = len(steps)
    white, gray, black = 0, 1, 2
    color = [white] * count
    came_from = [-1] * count

    def dfs(node: int) -> list[int] | None:
        color[node] = gray
        for req in valid_requires(steps[node], count):
            if color[req] == gray:
                chain = [node]
                cursor = node
                while cursor != req:
                    cursor = came_from[cursor]
                    if cursor < 0:
                        break
                    chain.append(cursor)
                chain.reverse()
                return chain + [req]
            if color[req] == white:
                came_from[req] = node
                found = dfs(req)
                if found:
                    return found
        color[node] = black
        return None

    for i in range(count):
        if color[i] == white:
            found = dfs(i)
            if found:
                return found
    return None


def break_cycles(steps: list[dict[str, Any]], problems: Problems) -> None:
    while True:
        cycle = find_cycle(steps)
        if not cycle or len(cycle) < 2:
            return
        # last edge of the cycle: cycle[-2] requires cycle[-1] (== cycle[0])
        src, dst = cycle[-2], cycle[-1]
        before = list(steps[src]["requires"])
        steps[src]["requires"] = [r for r in before if r != dst]
        problems.report(CycleProblem(cycle, (src, dst), steps=steps))
        if steps[src]["requires"] == before:
            return


def dag_to_tree(steps: list[dict[str, Any]], problems: Problems) -> None:
    """Each node may appear in at most one parent's requires list."""
    count = len(steps)
    parents: list[list[int]] = [[] for _ in range(count)]
    for i, step in enumerate(steps):
        for req in valid_requires(step, count):
            parents[req].append(i)

    for child, pars in enumerate(parents):
        if len(pars) <= 1:
            continue
        keep, dropped = pars[0], pars[1:]
        for parent in dropped:
            steps[parent]["requires"] = [r for r in steps[parent]["requires"] if r != child]
        problems.report(DagToTreeProblem(child, pars, keep, dropped, steps=steps))


def sanitize_graph(steps: list[dict[str, Any]], problems: Problems) -> None:
    clean_requires(steps, problems)
    break_cycles(steps, problems)
    dag_to_tree(steps, problems)


def find_roots(steps: list[dict[str, Any]]) -> list[int]:
    count = len(steps)
    has_parent = [False] * count
    for step in steps:
        for req in valid_requires(step, count):
            has_parent[req] = True
    return [i for i in range(count) if not has_parent[i]]


def tree_nodes(steps: list[dict[str, Any]], root: int) -> list[int]:
    count = len(steps)
    ordered: list[int] = []
    stack = [root]
    seen: set[int] = set()
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        ordered.append(node)
        for child in reversed(valid_requires(steps[node], count)):
            stack.append(child)
    return ordered


def format_amount(amount: Any) -> str:
    if not isinstance(amount, dict):
        return ""
    value = amount.get("value")
    unit = amount.get("unit")
    if value is None:
        return ""
    text = f"{value:g}" if isinstance(value, float) else str(value)
    if unit:
        text += f" {unit}"
    return text


def format_ingredients(
    ingredients: list[Any], step_index: int, problems: Problems, step: Any = None
) -> str:
    parts: list[str] = []
    label = step_label(step, step_index)
    for item in ingredients:
        if not isinstance(item, dict):
            problems.report(InvalidStepIngredientTypeProblem(step_index, item, label=label))
            continue
        name = item.get("name", "")
        if not name:
            problems.report(InvalidStepIngredientNameProblem(step_index, item, label=label))
            continue
        amount = format_amount(item.get("amount"))
        parts.append(f"{amount} {name}" if amount else str(name))
    return ", ".join(parts)


def subtree_height(steps: list[dict[str, Any]], node: int, memo: dict[int, int], count: int) -> int:
    if node in memo:
        return memo[node]
    children = valid_requires(steps[node], count)
    if not children:
        height = 1
    else:
        height = 1 + max(subtree_height(steps, child, memo, count) for child in children)
    memo[node] = height
    return height


def parent_index(steps: list[dict[str, Any]]) -> tuple[list[int], list[int]]:
    """For each step, the unique step that requires it and this step's
    index in that parent's `requires` list. -1 if it is a root."""
    count = len(steps)
    parent = [-1] * count
    index_in_parent = [-1] * count
    for j, step in enumerate(steps):
        for k, source in enumerate(valid_requires(step, count)):
            parent[source] = j
            index_in_parent[source] = k
    return parent, index_in_parent


def corner_radius(is_leaf: bool, is_root: bool, is_not_first_child: bool) -> str:
    top = BIG_RADIUS if is_leaf else 0
    bottom_left = BIG_RADIUS if is_root else 0
    bottom_right = BIG_RADIUS if is_root or is_not_first_child else 0
    return f"{top}px {top}px {bottom_right}px {bottom_left}px"


def layout_steps(
    steps: list[dict[str, Any]],
) -> tuple[list[int], list[int], list[int], int]:
    """Place a tree: child i is in parent_column + i, all meeting at the
    parent's top. First child stacks in the same column; further children
    sit to the right at that same height."""
    count = len(steps)
    if count == 0:
        return [], [], [], 1
    roots = find_roots(steps)
    root = roots[0] if roots else 0
    memo: dict[int, int] = {}
    height = subtree_height(steps, root, memo, count)
    column = [0] * count
    row_start = [1] * count
    row_end = [2] * count
    parent, index_in_parent = parent_index(steps)

    def place(node: int, col: int, end_row: int) -> None:
        row_end[node] = end_row
        row_start[node] = end_row - 1
        column[node] = col
        children = valid_requires(steps[node], count)
        for i, child in reversed(list(enumerate(children))):
            place(child, col + i, row_start[node])

    def cells_of(members: set[int]) -> set[tuple[int, int]]:
        used: set[tuple[int, int]] = set()
        for i in members:
            for row in range(row_start[i], row_end[i]):
                used.add((column[i], row))
        return used

    def hits_foreign(members: set[int]) -> bool:
        own = cells_of(members)
        others = set(range(count)) - members
        return bool(own & cells_of(others))

    place(root, 0, height + 1)
    extras = [i for i in range(count) if index_in_parent[i] > 0]
    extras.sort(key=lambda i: (row_start[i], column[i]))
    for extra in extras:
        members = set(tree_nodes(steps, extra))
        guard = 0
        while hits_foreign(members) and guard < count:
            for i in members:
                column[i] += 1
            guard += 1

    used = tree_nodes(steps, root)
    lane_count = max((column[i] for i in used), default=0) + 1
    return [c + 1 for c in column], row_start, row_end, lane_count


def extract_subtree(steps: list[dict[str, Any]], nodes: list[int]) -> list[dict[str, Any]]:
    remap = {old: new for new, old in enumerate(nodes)}
    subtree: list[dict[str, Any]] = []
    for old in nodes:
        copy = dict(steps[old])
        copy["requires"] = [remap[r] for r in steps[old]["requires"] if r in remap]
        subtree.append(copy)
    return subtree


def layout_forest(
    steps: list[dict[str, Any]], problems: Problems
) -> tuple[list[int], list[int], list[int], int]:
    count = len(steps)
    column = [1] * count
    row_start = [1] * count
    row_end = [2] * count
    if count == 0:
        return column, row_start, row_end, 1

    roots = find_roots(steps)
    assigned: set[int] = set()
    components: list[list[int]] = []
    for root in roots:
        nodes = sorted(tree_nodes(steps, root))
        assigned.update(nodes)
        components.append(nodes)

    leftover = [i for i in range(count) if i not in assigned]
    if leftover:
        problems.report(DisconnectedStepProblem(leftover, roots, steps=steps))
        components.append(leftover)

    if len(roots) > 1:
        problems.report(MultipleRootsProblem(roots, steps=steps))

    offset = 0
    max_cols = 1
    for nodes in components:
        if not nodes:
            continue
        local_col, local_start, local_end, nlanes = layout_steps(extract_subtree(steps, nodes))
        max_cols = max(max_cols, nlanes)
        for local, orig in enumerate(nodes):
            column[orig] = local_col[local]
            row_start[orig] = local_start[local] + offset
            row_end[orig] = local_end[local] + offset
        offset += max(local_end) if local_end else 1

    return column, row_start, row_end, max_cols


def render_line(class_name: str, prefix: str, text: str) -> str:
    if not text:
        return ""
    return f'<p class="line {class_name}">{prefix}{html.escape(text)}</p>\n'


def render_problems(messages: list[Problem]) -> str:
    if not messages:
        return ""
    items = "".join(f"<li>{html.escape(m.message)}</li>" for m in messages)
    return f'<ul class="problems">{items}</ul>\n'


def render_grid(steps: list[dict[str, Any]], name: str, problems: Problems) -> str:
    sanitize_graph(steps, problems)
    column, row_start, row_end, lane_count = layout_forest(steps, problems)
    parent, index_in_parent = parent_index(steps)
    count = len(steps)

    cards = []
    for i, step in enumerate(steps):
        note = str(step.get("note", ""))
        note_html = f'<p class="line note">{html.escape(note)}</p>\n' if note else ""
        ingredients_html = render_line(
            "ingredients",
            "",
            format_ingredients(step.get("ingredients") or [], i, problems, step),
        )
        utensils = ", ".join(str(item) for item in (step.get("utensils") or []))
        utensils_html = render_line("utensils", "using ", utensils)

        is_leaf = not valid_requires(step, count)
        is_root = parent[i] == -1
        is_not_first_child = index_in_parent[i] > 0
        radius = corner_radius(is_leaf, is_root, is_not_first_child)
        margin_top = 0 if is_leaf else -GAP

        cards.append(
            CARD_TEMPLATE.format(
                column=column[i],
                row_start=row_start[i],
                row_end=row_end[i],
                radius=radius,
                margin_top=margin_top,
                align_self="stretch",
                index=i,
                label=html.escape(step_label(step, i)),
                title=html.escape(str(step.get("title", ""))),
                note=note_html,
                ingredients=ingredients_html,
                utensils=utensils_html,
            )
        )

    connections = []

    for problem in problems.problems:
        if isinstance(problem, CycleProblem):
            connections.append(
                CONNECTION_TEMPLATE.format(from_=problem.broken_by[0], to=problem.broken_by[1])
            )
        elif isinstance(problem, DagToTreeProblem):
            for dropped in problem.dropped:
                connections.append(CONNECTION_TEMPLATE.format(from_=dropped, to=problem.child))

    return PAGE_TEMPLATE.format(
        lane_count=lane_count,
        gap=GAP,
        cards="\n".join(cards),
        connections="\n".join(connections),
        problems=render_problems(problems.problems),
        tag=css_tag(name),
    )


def main() -> int:
    problems = Problems()
    try:
        raw = json.load(sys.stdin)
    except json.JSONDecodeError as error:
        print(f"recipe_table: invalid JSON: {error}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"recipe_table: {error}", file=sys.stderr)
        return 1

    if isinstance(raw, dict):
        repo = Path(__file__).resolve().parents[2]
        if str(repo) not in sys.path:
            sys.path.insert(0, str(repo))
        from src.services.postprocess import postprocess_llm_recipe

        processed = postprocess_llm_recipe(raw)
        if not processed.ok:
            for err in processed.errors:
                print(f"recipe_table: {err.type}: {err.message}", file=sys.stderr)
            return 1
        raw = processed.recipe

    steps, name = normalize_recipe(raw, problems)
    print(render_grid(steps, name, problems))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
