"""Recipe validation service for JSON schema and business rules."""

from typing import Any, Dict, List, Optional

import jsonschema
from jsonschema import ValidationError as JSONSchemaValidationError

from src.models.validation import ValidationError
from src.utils.schema import load_recipe_schema
from src.utils.logging import get_logger

logger = get_logger(__name__)


def step_display_id(step: Any, index: int) -> str:
    """LLM-facing step name: ``id``, else ``title``, else a fallback label."""
    if isinstance(step, dict):
        for key in ("id", "title"):
            value = step.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
    return f"step {index}"


def step_display_ids(steps: List[Any], indices: List[int]) -> List[str]:
    """Map array indexes to LLM-facing step names."""
    labels: List[str] = []
    for index in indices:
        step = steps[index] if isinstance(index, int) and 0 <= index < len(steps) else None
        labels.append(step_display_id(step, index if isinstance(index, int) else -1))
    return labels


def step_id_map(steps: List[Any]) -> Dict[str, int]:
    """Map step `id` values to array indexes. First occurrence wins."""
    mapping: Dict[str, int] = {}
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            continue
        sid = step.get("id")
        if sid is None or sid == "":
            continue
        key = str(sid)
        if key not in mapping:
            mapping[key] = index
    return mapping


def resolve_require(req: Any, num_steps: int, id_to_index: Dict[str, int]) -> Optional[int]:
    """Resolve a requires entry to an array index.

    Integers are always 0-based indexes (legacy). Strings match a step id
    first, then a numeric index.
    """
    if isinstance(req, bool):
        return None
    if isinstance(req, int):
        return req if 0 <= req < num_steps else None
    if isinstance(req, str):
        if req in id_to_index:
            return id_to_index[req]
        text = req.strip()
        if text.lstrip("-").isdigit():
            number = int(text)
            return number if 0 <= number < num_steps else None
    return None


def remap_step_requires_to_indices(recipe_data: dict) -> None:
    """Rewrite string step ids in ``requires`` to array indexes in place.

    Integer requires stay as indexes. Unknown values are left for later
    validation to reject.
    """
    steps = recipe_data.get("steps")
    if not isinstance(steps, list):
        return
    id_to_index = step_id_map(steps)
    num_steps = len(steps)
    for step in steps:
        if not isinstance(step, dict):
            continue
        requires = step.get("requires")
        if not isinstance(requires, list):
            continue
        remapped = []
        for req in requires:
            resolved = resolve_require(req, num_steps, id_to_index)
            remapped.append(req if resolved is None else resolved)
        step["requires"] = remapped


def validate_json_schema(recipe_data: dict) -> List[ValidationError]:
    """
    Validate recipe against JSON schema (per FR-004).

    Args:
        recipe_data: Recipe data as dictionary

    Returns:
        List of ValidationError objects (empty if valid)
    """
    try:
        schema = load_recipe_schema()
        jsonschema.validate(instance=recipe_data, schema=schema)
        logger.info("JSON schema validation passed")
        return []
    except JSONSchemaValidationError as e:
        error_path = ".".join(str(p) for p in e.path) if e.path else "root"
        error_message = f"JSON schema validation failed at {error_path}: {e.message}"
        logger.warning("JSON schema validation failed at %s: %s", error_path, e.message)
        return [
            ValidationError(
                type="JSON_SCHEMA_ERROR",
                message=error_message,
                details={"path": error_path, "schema_error": str(e)},
            )
        ]
    except Exception as e:
        error_message = f"Unexpected error during JSON schema validation: {str(e)}"
        logger.error("JSON schema validation error", extra={"error": str(e)})
        return [
            ValidationError(
                type="JSON_SCHEMA_ERROR",
                message=error_message,
                details={"error": str(e)},
            )
        ]


def validate_indices(recipe_data: dict) -> List[ValidationError]:
    """
    Validate that all requires indices are within bounds (per FR-006).

    Args:
        recipe_data: Recipe data as dictionary

    Returns:
        List of ValidationError objects (empty if valid)
    """
    errors = []
    steps = recipe_data.get("steps", [])

    if not steps:
        return errors

    num_steps = len(steps)

    id_to_index = step_id_map(steps)

    for step_idx, step in enumerate(steps):
        label = step_display_id(step, step_idx)
        requires = step.get("requires", [])
        for req_idx in requires:
            if isinstance(req_idx, bool):
                errors.append(
                    ValidationError(
                        type="INVALID_INDEX",
                        message=(
                            f"Step {label} has an invalid requires entry: {req_idx}. "
                            "requires must list other steps by their id."
                        ),
                        details={
                            "step_index": step_idx,
                            "step_id": label,
                            "invalid_index": req_idx,
                        },
                    )
                )
                continue
            if isinstance(req_idx, int):
                if req_idx < 0 or req_idx >= num_steps:
                    errors.append(
                        ValidationError(
                            type="INVALID_INDEX",
                            message=(
                                f"Step {label} requires unknown step {req_idx}. "
                                "requires must list other steps by their id, not array indexes."
                            ),
                            details={
                                "step_index": step_idx,
                                "step_id": label,
                                "invalid_index": req_idx,
                            },
                        )
                    )
                continue
            resolved = resolve_require(req_idx, num_steps, id_to_index)
            if resolved is None:
                errors.append(
                    ValidationError(
                        type="INVALID_INDEX",
                        message=(
                            f"Step {label} has unknown id in requires array: {req_idx}. "
                            "requires must list other steps by their id."
                        ),
                        details={
                            "step_index": step_idx,
                            "step_id": label,
                            "invalid_index": req_idx,
                        },
                    )
                )

    if errors:
        logger.warning("Index validation failed", extra={"error_count": len(errors)})
    else:
        logger.info("Index validation passed")

    return errors


def validate_tree_structure(recipe_data: dict) -> List[ValidationError]:
    """
    Validate tree structure: one final step, single parents, no cycles (per FR-005).

    The tree ends at the unique final step (the finished dish: nothing lists
    it in ``requires``). Empty ``requires`` marks a starting step that can
    begin immediately; several starts joining into one final step is valid.
    A step may appear in at most one other step's ``requires`` array.

    Args:
        recipe_data: Recipe data as dictionary

    Returns:
        List of ValidationError objects (empty if valid)
    """
    errors = []
    steps = recipe_data.get("steps", [])

    if not steps:
        return errors

    num_steps = len(steps)
    id_to_index = step_id_map(steps)

    # Edge: prerequisite -> dependent. The unique final step is the finished
    # dish: nothing requires it. Empty requires marks a starting step.
    adjacency_list = [[] for _ in range(num_steps)]
    used_by: List[List[int]] = [[] for _ in range(num_steps)]

    for step_idx, step in enumerate(steps):
        requires = step.get("requires", [])
        for req in requires:
            req_idx = resolve_require(req, num_steps, id_to_index)
            if req_idx is not None:
                adjacency_list[req_idx].append(step_idx)
                used_by[req_idx].append(step_idx)

    # 1. Exactly one final step: nothing else lists it in requires
    final_indices = [idx for idx, parents in enumerate(used_by) if not parents]
    if not final_indices:
        errors.append(
            ValidationError(
                type="NO_ROOT",
                message=(
                    "No final step found (every step is required by another). "
                    "The tree must end in exactly one finished dish: a step that "
                    "no other step lists in requires."
                ),
                details={},
            )
        )
    elif len(final_indices) > 1:
        final_ids = step_display_ids(steps, final_indices)
        errors.append(
            ValidationError(
                type="MULTIPLE_ROOTS",
                message=(
                    f"Multiple final steps found: {', '.join(final_ids)}. "
                    "These steps are not required by any later step, so they "
                    "never join into one dish. Exactly one step must be the "
                    "finished dish (a step that no other step lists in requires)."
                ),
                details={"root_indices": final_indices, "root_ids": final_ids},
            )
        )

    # 2. Single parent: each non-final step appears in exactly one requires array
    for step_idx, parents in enumerate(used_by):
        if len(parents) > 1:
            label = step_display_id(steps[step_idx], step_idx)
            parent_ids = step_display_ids(steps, parents)
            errors.append(
                ValidationError(
                    type="SHARED_PARENT",
                    message=(
                        f"Step {label} is required by more than one later step: "
                        f"{', '.join(parent_ids)}. "
                        "Each step may appear in only one other step's requires array."
                    ),
                    details={
                        "step_index": step_idx,
                        "step_id": label,
                        "referencing_steps": parents,
                        "referencing_step_ids": parent_ids,
                    },
                )
            )

    # 3. Cycle Detection: Use DFS with recursion stack
    visited = [False] * num_steps
    rec_stack = [False] * num_steps

    def has_cycle(node: int) -> bool:
        """DFS to detect cycles."""
        visited[node] = True
        rec_stack[node] = True

        for neighbor in adjacency_list[node]:
            if not visited[neighbor]:
                if has_cycle(neighbor):
                    return True
            elif rec_stack[neighbor]:
                # Found back edge = cycle
                return True

        rec_stack[node] = False
        return False

    # Check for cycles starting from each unvisited node
    for step_idx in range(num_steps):
        if not visited[step_idx]:
            if has_cycle(step_idx):
                # Find the cycle path for error details
                cycle_path = _find_cycle_path(step_idx, adjacency_list, num_steps)
                cycle_ids = step_display_ids(steps, cycle_path)
                errors.append(
                    ValidationError(
                        type="CYCLE_DETECTED",
                        message=("Dependency graph contains a cycle: " + " -> ".join(cycle_ids)),
                        details={"cycle_path": cycle_path, "cycle_ids": cycle_ids},
                    )
                )
                break  # One cycle error is enough

    if errors:
        logger.warning("Tree structure validation failed", extra={"error_count": len(errors)})
    else:
        logger.info("Tree structure validation passed")

    return errors


def _find_cycle_path(start_node: int, adjacency_list: List[List[int]], num_steps: int) -> List[int]:
    """
    Find a cycle path in the dependency graph (for error reporting).

    Args:
        start_node: Starting node for cycle detection
        adjacency_list: Adjacency list representation of graph
        num_steps: Total number of steps

    Returns:
        List of node indices forming a cycle
    """
    visited = [False] * num_steps
    path = []

    def dfs(node: int) -> bool:
        """DFS to find cycle path."""
        if visited[node]:
            if node in path:
                # Found cycle, extract cycle path from where node appears to end
                cycle_start_idx = path.index(node)
                path[:] = path[cycle_start_idx:] + [node]
                return True
            return False

        visited[node] = True
        path.append(node)

        for neighbor in adjacency_list[node]:
            if dfs(neighbor):
                return True

        path.pop()
        return False

    dfs(start_node)
    return path
