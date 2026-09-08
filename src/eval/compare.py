"""Compare saved eval runs on overlapping case IDs."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from src.eval.aggregates import compute_aggregates
from src.eval.models import CaseRecord, EvalRun, RunAggregates
from src.eval.store import load_run

METRIC_FIELDS = [
    "validity_rate",
    "mean_ingredient_f1",
    "mean_amount_mae",
    "mean_step_count_abs_delta",
    "mean_dependency_jaccard",
    "mean_duration_similarity",
    "mean_duration_ms",
    "total_estimated_cost_usd",
    "retry_rate",
    "mean_human_grade",
]

METRIC_ALIASES = {
    "validity_rate": "validityRate",
    "mean_ingredient_f1": "meanIngredientF1",
    "mean_amount_mae": "meanAmountMae",
    "mean_step_count_abs_delta": "meanStepCountAbsDelta",
    "mean_dependency_jaccard": "meanDependencyJaccard",
    "mean_duration_similarity": "meanDurationSimilarity",
    "mean_duration_ms": "meanDurationMs",
    "total_estimated_cost_usd": "totalEstimatedCostUsd",
    "retry_rate": "retryRate",
    "mean_human_grade": "meanHumanGrade",
}


def _aggregates_dict(agg: RunAggregates) -> Dict[str, Any]:
    dumped = agg.model_dump(by_alias=True)
    return dumped


def compare_runs(runs: Sequence[EvalRun]) -> Dict[str, Any]:
    """Build a comparison object. Aggregates for deltas use overlapping cases only."""
    run_ids = [run.run_id for run in runs]
    case_sets = [{case.case_id for case in run.cases} for run in runs]
    overlap = set.intersection(*case_sets) if case_sets else set()
    unmatched: Dict[str, List[str]] = {}
    for run, ids in zip(runs, case_sets):
        unmatched[run.run_id] = sorted(ids - overlap)

    per_run: Dict[str, Dict[str, Any]] = {}
    overlap_aggs: List[RunAggregates] = []
    for run in runs:
        overlap_cases: List[CaseRecord] = [c for c in run.cases if c.case_id in overlap]
        overlap_agg = compute_aggregates(overlap_cases)
        overlap_aggs.append(overlap_agg)
        per_run[run.run_id] = {
            "overlap": _aggregates_dict(overlap_agg),
            "fullRun": _aggregates_dict(run.aggregates),
            **_aggregates_dict(overlap_agg),
        }

    deltas: Dict[str, Optional[float]] = {}
    if overlap_aggs:
        baseline = overlap_aggs[0]
        last = overlap_aggs[-1]
        for field, alias in METRIC_ALIASES.items():
            left = getattr(baseline, field)
            right = getattr(last, field)
            if left is None or right is None:
                deltas[alias] = None
            else:
                deltas[alias] = float(right) - float(left)

    return {
        "runIds": run_ids,
        "overlapCaseIds": sorted(overlap),
        "unmatchedByRun": unmatched,
        "perRun": per_run,
        "deltas": deltas,
    }


def compare_run_ids(run_ids: Sequence[str], root=None) -> Dict[str, Any]:
    runs = [load_run(run_id, root) for run_id in run_ids]
    return compare_runs(runs)


def format_comparison_table(comparison: Dict[str, Any]) -> str:
    """Plain-text terminal table."""
    run_ids = comparison["runIds"]
    overlap = comparison["overlapCaseIds"]
    unmatched = comparison["unmatchedByRun"]
    per_run = comparison["perRun"]
    deltas = comparison["deltas"]
    headers = ["metric"] + list(run_ids) + ["delta"]
    lines = ["  ".join(headers)]
    for field, alias in METRIC_ALIASES.items():
        row = [alias]
        for run_id in run_ids:
            value = per_run.get(run_id, {}).get(alias)
            row.append(
                "—" if value is None else f"{value:.4g}" if isinstance(value, float) else str(value)
            )
        delta = deltas.get(alias)
        row.append("—" if delta is None else f"{delta:+.4g}")
        lines.append("  ".join(f"{cell:<22}" for cell in row))
    lines.append(f"overlap cases             {len(overlap)} ({', '.join(overlap) or 'none'})")
    for run_id, ids in unmatched.items():
        lines.append(f"unmatched {run_id}        {', '.join(ids) or '(none)'}")
    return "\n".join(lines)
