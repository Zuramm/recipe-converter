"""Unit tests for eval run comparison."""

from datetime import datetime, timezone

from src.eval.compare import compare_runs
from src.eval.models import (
    AutomaticScores,
    CaseInputSnapshot,
    CaseRecord,
    EvalRun,
    Metric,
    RunAggregates,
    RunConfiguration,
)


def _run(run_id: str, case_map: dict) -> EvalRun:
    now = datetime.now(timezone.utc)
    cases = []
    for case_id, f1 in case_map.items():
        cases.append(
            CaseRecord(
                case_id=case_id,
                status="success",
                started_at=now,
                ended_at=now,
                duration_ms=10,
                input=CaseInputSnapshot(language="en"),
                produced_recipe={"name": case_id},
                scores=AutomaticScores(ingredient_f1=Metric(value=f1)),
            )
        )
    run = EvalRun(
        run_id=run_id,
        status="complete",
        created_at=now,
        configuration=RunConfiguration(model="sonet", api_model="x"),
        cases=cases,
        aggregates=RunAggregates(),
    )
    from src.eval.aggregates import compute_aggregates

    run.aggregates = compute_aggregates(run.cases)
    return run


def test_overlap_only_averages_and_unmatched_listed():
    baseline = _run("run-a", {"pasta": 1.0, "soup": 0.5})
    candidate = _run("run-b", {"pasta": 0.5, "salad": 1.0})
    comparison = compare_runs([baseline, candidate])
    assert comparison["overlapCaseIds"] == ["pasta"]
    assert comparison["unmatchedByRun"]["run-a"] == ["soup"]
    assert comparison["unmatchedByRun"]["run-b"] == ["salad"]
    assert comparison["perRun"]["run-a"]["meanIngredientF1"] == 1.0
    assert comparison["perRun"]["run-b"]["meanIngredientF1"] == 0.5
    assert comparison["deltas"]["meanIngredientF1"] == -0.5


def test_empty_overlap_has_null_deltas():
    a = _run("run-a", {"pasta": 1.0})
    b = _run("run-b", {"soup": 1.0})
    comparison = compare_runs([a, b])
    assert comparison["overlapCaseIds"] == []
    assert comparison["deltas"]["meanIngredientF1"] is None
