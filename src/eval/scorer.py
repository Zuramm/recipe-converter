"""Field-level recipe quality scores. Not full-object equality."""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from src.eval.models import (
    AutomaticScores,
    Metric,
    SkipReason,
    StringListMetric,
    StructuralValidity,
    skipped_scores,
)
from src.services.validator import (
    resolve_require,
    step_id_map,
    validate_indices,
    validate_json_schema,
    validate_tree_structure,
)

_PUNCT_RE = re.compile(r"[^\w\s]", flags=re.UNICODE)
_SPACE_RE = re.compile(r"\s+")
_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?"
    r"(?:(?P<seconds>\d+(?:\.\d+)?)S)?)?$"
)


def normalize_name(name: str) -> str:
    """Casefold, strip, drop punctuation except spaces, collapse whitespace."""
    text = unicodedata.normalize("NFKC", name).casefold().strip()
    text = _PUNCT_RE.sub(" ", text)
    text = _SPACE_RE.sub(" ", text).strip()
    return text


def _ingredients(recipe: Dict[str, Any]) -> List[Dict[str, Any]]:
    items = recipe.get("ingredients") or []
    return [item for item in items if isinstance(item, dict)]


def _steps(recipe: Dict[str, Any]) -> List[Dict[str, Any]]:
    items = recipe.get("steps") or []
    return [item for item in items if isinstance(item, dict)]


def match_ingredients(
    produced: Sequence[Dict[str, Any]], expected: Sequence[Dict[str, Any]]
) -> Tuple[List[Tuple[int, int]], List[int], List[int]]:
    """Greedy 1:1 match on normalized names. Returns (pairs, missing_idx, extra_idx)."""
    produced_names = [normalize_name(str(item.get("name", ""))) for item in produced]
    expected_names = [normalize_name(str(item.get("name", ""))) for item in expected]
    used_produced: Set[int] = set()
    pairs: List[Tuple[int, int]] = []
    missing: List[int] = []
    for exp_i, exp_name in enumerate(expected_names):
        found = None
        for prod_i, prod_name in enumerate(produced_names):
            if prod_i in used_produced:
                continue
            if prod_name == exp_name and exp_name:
                found = prod_i
                break
        if found is None:
            missing.append(exp_i)
        else:
            used_produced.add(found)
            pairs.append((found, exp_i))
    extra = [i for i in range(len(produced)) if i not in used_produced]
    return pairs, missing, extra


def _f1(precision: float, recall: float) -> float:
    if precision + recall == 0:
        return 0.0
    return 2 * precision * recall / (precision + recall)


def score_ingredients(
    produced: Dict[str, Any], expected: Dict[str, Any]
) -> Tuple[Metric, Metric, Metric, StringListMetric, StringListMetric]:
    prod_ings = _ingredients(produced)
    exp_ings = _ingredients(expected)
    pairs, missing_idx, extra_idx = match_ingredients(prod_ings, exp_ings)
    n_prod = len(prod_ings)
    n_exp = len(exp_ings)
    precision = (len(pairs) / n_prod) if n_prod else (1.0 if n_exp == 0 else 0.0)
    recall = (len(pairs) / n_exp) if n_exp else (1.0 if n_prod == 0 else 0.0)
    missing_names = [str(exp_ings[i].get("name", "")) for i in missing_idx]
    extra_names = [str(prod_ings[i].get("name", "")) for i in extra_idx]
    return (
        Metric(value=precision),
        Metric(value=recall),
        Metric(value=_f1(precision, recall)),
        StringListMetric(value=missing_names),
        StringListMetric(value=extra_names),
    )


def _amount_tuple(ingredient: Dict[str, Any]) -> Optional[Tuple[float, str]]:
    amount = ingredient.get("amount")
    if amount is None:
        return None
    if not isinstance(amount, dict):
        return None
    value = amount.get("value")
    unit = amount.get("unit")
    if value is None or unit is None:
        return None
    try:
        return (float(value), str(unit))
    except (TypeError, ValueError):
        return None


def score_amounts(
    produced: Dict[str, Any],
    expected: Dict[str, Any],
    relative_tolerance: float = 0.10,
) -> Tuple[Metric, Metric, Metric]:
    prod_ings = _ingredients(produced)
    exp_ings = _ingredients(expected)
    pairs, _, _ = match_ingredients(prod_ings, exp_ings)
    abs_errors: List[float] = []
    rel_errors: List[float] = []
    unit_mismatches = 0
    compared = 0
    for prod_i, exp_i in pairs:
        prod_amt = _amount_tuple(prod_ings[prod_i])
        exp_amt = _amount_tuple(exp_ings[exp_i])
        if prod_amt is None and exp_amt is None:
            continue
        if prod_amt is None or exp_amt is None:
            unit_mismatches += 1
            continue
        prod_val, prod_unit = prod_amt
        exp_val, exp_unit = exp_amt
        if prod_unit != exp_unit:
            unit_mismatches += 1
            continue
        compared += 1
        abs_errors.append(abs(prod_val - exp_val))
        denom = max(abs(exp_val), 1e-9)
        rel_errors.append(abs(prod_val - exp_val) / denom)
        _ = relative_tolerance  # documented; MAE is reported regardless of band
    if compared == 0:
        reason: SkipReason = "no_matched_amounts"
        return (
            Metric(value=None, skipped_reason=reason),
            Metric(value=None, skipped_reason=reason),
            Metric(value=float(unit_mismatches)),
        )
    mae = sum(abs_errors) / compared
    mean_rel = sum(rel_errors) / compared
    return (
        Metric(value=mae),
        Metric(value=mean_rel),
        Metric(value=float(unit_mismatches)),
    )


def _step_labels(steps: Sequence[Dict[str, Any]]) -> List[str]:
    counts: Dict[str, int] = {}
    labels: List[str] = []
    for step in steps:
        title = normalize_name(str(step.get("title", "")))
        n = counts.get(title, 0)
        counts[title] = n + 1
        labels.append(f"{title}#{n}")
    return labels


def _require_index(
    req: Any, steps: Sequence[Dict[str, Any]], id_to_index: Dict[str, int]
) -> Optional[int]:
    return resolve_require(req, len(steps), id_to_index)


def dependency_edges(steps: Sequence[Dict[str, Any]]) -> Set[Tuple[str, str]]:
    labels = _step_labels(steps)
    id_to_index = step_id_map(list(steps))
    edges: Set[Tuple[str, str]] = set()
    for index, step in enumerate(steps):
        requires = step.get("requires") or []
        for req in requires:
            req_index = _require_index(req, steps, id_to_index)
            if req_index is not None:
                edges.add((labels[req_index], labels[index]))
    return edges


def jaccard(a: Set[Any], b: Set[Any]) -> float:
    if not a and not b:
        return 1.0
    union = a | b
    if not union:
        return 1.0
    return len(a & b) / len(union)


def score_steps(
    produced: Dict[str, Any], expected: Dict[str, Any]
) -> Tuple[Metric, Metric, Metric]:
    prod_steps = _steps(produced)
    exp_steps = _steps(expected)
    delta = float(len(prod_steps) - len(exp_steps))
    abs_delta = abs(delta)
    jac = jaccard(dependency_edges(prod_steps), dependency_edges(exp_steps))
    return Metric(value=delta), Metric(value=abs_delta), Metric(value=jac)


def parse_iso8601_duration_seconds(value: str) -> Optional[float]:
    if not value or not isinstance(value, str):
        return None
    match = _DURATION_RE.fullmatch(value.strip())
    if not match:
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = float(match.group("seconds") or 0)
    total = days * 86400 + hours * 3600 + minutes * 60 + seconds
    if total == 0 and value.strip() not in {"PT0S", "P0D", "PT0M", "PT0H"}:
        # Completely empty duration like "P" or "PT"
        if value.strip() in {"P", "PT"}:
            return None
    return total


def _duration_relative_error(produced_value: Any, expected_value: Any) -> Metric:
    prod_secs = parse_iso8601_duration_seconds(str(produced_value) if produced_value else "")
    exp_secs = parse_iso8601_duration_seconds(str(expected_value) if expected_value else "")
    if prod_secs is None or exp_secs is None:
        return Metric(value=None, skipped_reason="unparseable_duration")
    denom = max(abs(exp_secs), 1e-9)
    return Metric(value=abs(prod_secs - exp_secs) / denom)


def score_durations(
    produced: Dict[str, Any], expected: Dict[str, Any]
) -> Tuple[Metric, Metric, Metric]:
    prep = _duration_relative_error(
        produced.get("preparationDuration"), expected.get("preparationDuration")
    )
    cook = _duration_relative_error(
        produced.get("cookingDuration"), expected.get("cookingDuration")
    )
    values = [m.value for m in (prep, cook) if m.value is not None]
    if not values:
        return prep, cook, Metric(value=None, skipped_reason="unparseable_duration")
    similarity = sum(max(0.0, 1.0 - v) for v in values) / len(values)
    return prep, cook, Metric(value=similarity)


def _error_to_dict(error: Any) -> Dict[str, Any]:
    return {
        "type": getattr(error, "type", "UNKNOWN"),
        "message": getattr(error, "message", str(error)),
        "details": getattr(error, "details", None),
    }


def score_structure(recipe: Dict[str, Any]) -> StructuralValidity:
    errors = []
    errors.extend(validate_json_schema(recipe))
    if not errors:
        errors.extend(validate_indices(recipe))
    if not errors:
        errors.extend(validate_tree_structure(recipe))
    return StructuralValidity(
        passed=len(errors) == 0,
        errors=[_error_to_dict(e) for e in errors],
    )


def score_recipe(
    produced: Optional[Dict[str, Any]],
    expected: Optional[Dict[str, Any]],
    amount_relative_tolerance: float = 0.10,
    duration_relative_tolerance: float = 0.50,
) -> AutomaticScores:
    """Score a produced recipe against an expected golden recipe."""
    if produced is None:
        return skipped_scores("no_produced_recipe")
    if expected is None:
        scores = skipped_scores("no_expected_recipe")
        scores.structural_validity = score_structure(produced)
        return scores

    precision, recall, f1, missing, extra = score_ingredients(produced, expected)
    amount_mae, amount_rel, unit_mm = score_amounts(
        produced, expected, relative_tolerance=amount_relative_tolerance
    )
    step_delta, step_abs, dep = score_steps(produced, expected)
    prep, cook, dur_sim = score_durations(produced, expected)
    _ = duration_relative_tolerance  # stored on the run; used by reports as the "similar" band

    return AutomaticScores(
        structural_validity=score_structure(produced),
        ingredient_precision=precision,
        ingredient_recall=recall,
        ingredient_f1=f1,
        missing_ingredients=missing,
        extra_ingredients=extra,
        amount_mae=amount_mae,
        amount_mean_relative_error=amount_rel,
        amount_unit_mismatches=unit_mm,
        step_count_delta=step_delta,
        step_count_abs_delta=step_abs,
        dependency_jaccard=dep,
        preparation_duration_relative_error=prep,
        cooking_duration_relative_error=cook,
        duration_similarity=dur_sim,
    )
