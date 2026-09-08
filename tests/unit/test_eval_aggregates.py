"""Unit tests for eval aggregates (nulls omitted, skips not zeros)."""

from datetime import datetime, timezone

from src.eval.aggregates import compute_aggregates
from src.eval.models import (
    AutomaticScores,
    CaseInputSnapshot,
    CaseRecord,
    Metric,
    StructuralValidity,
)


def _case(case_id: str, f1=None, skipped=None, duration_ms=100, grade=None, produced=True):
    scores = AutomaticScores(
        structural_validity=StructuralValidity(passed=True, errors=[]),
        ingredient_f1=Metric(value=f1, skipped_reason=skipped),
    )
    now = datetime.now(timezone.utc)
    return CaseRecord(
        case_id=case_id,
        status="success" if produced else "failed",
        started_at=now,
        ended_at=now,
        duration_ms=duration_ms,
        input=CaseInputSnapshot(language="en"),
        produced_recipe={"name": "x"} if produced else None,
        scores=scores,
        human_grade=grade,
    )


def test_mean_omits_skipped_metrics():
    cases = [
        _case("a", f1=1.0),
        _case("b", f1=None, skipped="no_expected_recipe"),
        _case("c", f1=0.0),
    ]
    agg = compute_aggregates(cases)
    assert agg.mean_ingredient_f1 == 0.5
    assert agg.case_count == 3


def test_validity_rate_only_over_produced_recipes():
    cases = [
        _case("ok", f1=1.0, produced=True),
        _case("fail", f1=None, skipped="no_produced_recipe", produced=False),
    ]
    cases[1].scores.structural_validity = StructuralValidity(
        passed=None, errors=[], skipped_reason="no_produced_recipe"
    )
    agg = compute_aggregates(cases)
    assert agg.validity_rate == 1.0
    assert agg.success_count == 1
    assert agg.failed_count == 1


def test_estimate_cost_usd_from_prices():
    from src.eval.aggregates import estimate_cost_usd

    assert estimate_cost_usd(1_000_000, 1_000_000, {"input": 3, "output": 15}) == 18.0
    assert estimate_cost_usd(100, 50, None) is None


def test_cost_for_run_uses_tokens_when_stored_cost_missing():
    from src.eval.aggregates import cost_for_run
    from src.eval.models import EvalRun, RunAggregates, RunConfiguration

    now = datetime.now(timezone.utc)
    run = EvalRun(
        run_id="x",
        status="complete",
        created_at=now,
        configuration=RunConfiguration(model="sonet", api_model="claude-sonnet-4-6"),
        aggregates=RunAggregates(total_input_tokens=1_000_000, total_output_tokens=0),
    )
    assert cost_for_run(run, {"sonet": {"input": 3.0, "output": 15.0}}) == 3.0
