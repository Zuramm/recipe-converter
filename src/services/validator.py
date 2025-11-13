"""Recipe validation service for JSON schema and business rules."""

from typing import List

import jsonschema
from jsonschema import ValidationError as JSONSchemaValidationError

from src.models.validation import ValidationError
from src.utils.schema import load_recipe_schema
from src.utils.logging import get_logger

logger = get_logger(__name__)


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
        logger.warning(
            "JSON schema validation failed", extra={"error": error_message, "path": error_path}
        )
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

    for step_idx, step in enumerate(steps):
        requires = step.get("requires", [])
        for req_idx in requires:
            if not isinstance(req_idx, int):
                errors.append(
                    ValidationError(
                        type="INVALID_INDEX",
                        message=f"Step {step_idx} has non-integer index in requires array: {req_idx}",
                        details={"step_index": step_idx, "invalid_index": req_idx},
                    )
                )
            elif req_idx < 0 or req_idx >= num_steps:
                errors.append(
                    ValidationError(
                        type="INVALID_INDEX",
                        message=f"Step {step_idx} references invalid index {req_idx} (valid range: 0-{num_steps - 1})",
                        details={
                            "step_index": step_idx,
                            "invalid_index": req_idx,
                            "valid_range": [0, num_steps - 1],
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
    Validate tree structure: single root, single parents, no cycles (per FR-005).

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

    # Build dependency graph and track in-degree
    adjacency_list = [[] for _ in range(num_steps)]
    in_degree = [0] * num_steps

    for step_idx, step in enumerate(steps):
        requires = step.get("requires", [])
        for req_idx in requires:
            if isinstance(req_idx, int) and 0 <= req_idx < num_steps:
                adjacency_list[req_idx].append(step_idx)  # req_idx -> step_idx edge
                in_degree[step_idx] += 1

    # 1. Root Validation: Count steps with empty requires array (must be exactly 1)
    root_count = sum(1 for step in steps if not step.get("requires", []))
    if root_count == 0:
        errors.append(
            ValidationError(
                type="NO_ROOT",
                message="No root step found (no step has empty requires array)",
                details={},
            )
        )
    elif root_count > 1:
        root_indices = [idx for idx, step in enumerate(steps) if not step.get("requires", [])]
        errors.append(
            ValidationError(
                type="MULTIPLE_ROOTS",
                message=f"Multiple root steps found: {root_indices}. Must have exactly one root.",
                details={"root_indices": root_indices},
            )
        )

    # 2. Parent Validation: Each step must appear in at most one requires array
    # (This ensures a linear chain structure, not a branching tree)
    for step_idx in range(num_steps):
        # Count how many steps reference this step in their requires array
        reference_count = sum(1 for step in steps if step_idx in step.get("requires", []))
        is_root = not steps[step_idx].get("requires", [])
        
        if reference_count > 1:
            # Multiple references = shared parent (not allowed)
            referencing_steps = [
                idx for idx, step in enumerate(steps) if step_idx in step.get("requires", [])
            ]
            errors.append(
                ValidationError(
                    type="SHARED_PARENT",
                    message=f"Step {step_idx} appears in multiple requires arrays: {referencing_steps}. Each step must have a single parent.",
                    details={
                        "step_index": step_idx,
                        "referencing_steps": referencing_steps,
                    },
                )
            )
        elif not is_root and reference_count == 0:
            # This step is not referenced by any other step, but it's not a root
            # This means it's disconnected (handled by root validation or cycle detection)
            pass
        elif not is_root and reference_count != 1:
            # Non-root step should have exactly one parent
            referencing_steps = [
                idx for idx, step in enumerate(steps) if step_idx in step.get("requires", [])
            ]
            errors.append(
                ValidationError(
                    type="SHARED_PARENT",
                    message=f"Step {step_idx} appears in {reference_count} requires arrays: {referencing_steps}. Each step must have a single parent.",
                    details={
                        "step_index": step_idx,
                        "referencing_steps": referencing_steps,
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
                errors.append(
                    ValidationError(
                        type="CYCLE_DETECTED",
                        message=f"Dependency graph contains a cycle: {cycle_path}",
                        details={"cycle_path": cycle_path},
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
