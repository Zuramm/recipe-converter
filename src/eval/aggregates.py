"""Run-level aggregates. Nulls are omitted; skips are never treated as zero."""

from statistics import mean
from typing import Callable, Dict, List, Optional, Sequence

from src.eval.models import AutomaticScores, CaseRecord, EvalRun, Metric, RunAggregates


def _metric_values(
    cases: Sequence[CaseRecord], getter: Callable[[AutomaticScores], Metric]
) -> List[float]:
    values: List[float] = []
    for case in cases:
        metric = getter(case.scores)
        if metric.value is not None and metric.skipped_reason is None:
            values.append(metric.value)
    return values


def _mean_or_none(values: List[float]) -> Optional[float]:
    if not values:
        return None
    return float(mean(values))


def estimate_cost_usd(
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    prices: Optional[Dict[str, float]],
) -> Optional[float]:
    """USD from token counts and a {input, output} price per million tokens."""
    if not prices or input_tokens is None or output_tokens is None:
        return None
    return (
        input_tokens * float(prices.get("input", 0))
        + output_tokens * float(prices.get("output", 0))
    ) / 1_000_000


def prices_for_model(
    price_table: Dict[str, Dict[str, float]], *names: Optional[str]
) -> Optional[Dict[str, float]]:
    for name in names:
        if name and name in price_table:
            return price_table[name]
    return None


def cost_for_case(case: CaseRecord, prices: Optional[Dict[str, float]]) -> Optional[float]:
    stored = 0.0
    has_stored = False
    from_tokens = 0.0
    has_from_tokens = False
    for attempt in case.attempts:
        if attempt.usage.estimated_cost_usd is not None:
            stored += attempt.usage.estimated_cost_usd
            has_stored = True
            continue
        estimated = estimate_cost_usd(
            attempt.usage.input_tokens, attempt.usage.output_tokens, prices
        )
        if estimated is not None:
            from_tokens += estimated
            has_from_tokens = True
    if has_stored:
        return stored + (from_tokens if has_from_tokens else 0.0)
    if has_from_tokens:
        return from_tokens
    return None


def cost_for_run(run: EvalRun, price_table: Dict[str, Dict[str, float]]) -> Optional[float]:
    """Prefer cost stored on the run; otherwise price current token totals."""
    if run.aggregates.total_estimated_cost_usd is not None:
        return run.aggregates.total_estimated_cost_usd
    prices = prices_for_model(price_table, run.configuration.model, run.configuration.api_model)
    return estimate_cost_usd(
        run.aggregates.total_input_tokens, run.aggregates.total_output_tokens, prices
    )


def compute_aggregates(cases: Sequence[CaseRecord]) -> RunAggregates:
    """Compute aggregates over cases that have values. Never coerce skip to 0."""
    case_count = len(cases)
    success_count = sum(1 for case in cases if case.status == "success")
    failed_count = case_count - success_count

    produced = [case for case in cases if case.produced_recipe is not None]
    validity_values = [
        1.0 if case.scores.structural_validity.passed else 0.0
        for case in produced
        if case.scores.structural_validity.passed is not None
    ]

    total_input = 0
    total_output = 0
    has_input = False
    has_output = False
    total_cost = 0.0
    has_cost = False
    for case in cases:
        for attempt in case.attempts:
            if attempt.usage.input_tokens is not None:
                total_input += attempt.usage.input_tokens
                has_input = True
            if attempt.usage.output_tokens is not None:
                total_output += attempt.usage.output_tokens
                has_output = True
            if attempt.usage.estimated_cost_usd is not None:
                total_cost += attempt.usage.estimated_cost_usd
                has_cost = True

    retry_rate = None
    if case_count:
        retry_rate = sum(1 for case in cases if len(case.attempts) > 1) / case_count

    grades = [case.human_grade.score for case in cases if case.human_grade is not None]

    duration_values = [float(case.duration_ms) for case in cases]

    return RunAggregates(
        case_count=case_count,
        success_count=success_count,
        failed_count=failed_count,
        validity_rate=_mean_or_none(validity_values),
        mean_ingredient_f1=_mean_or_none(_metric_values(cases, lambda s: s.ingredient_f1)),
        mean_amount_mae=_mean_or_none(_metric_values(cases, lambda s: s.amount_mae)),
        mean_step_count_abs_delta=_mean_or_none(
            _metric_values(cases, lambda s: s.step_count_abs_delta)
        ),
        mean_dependency_jaccard=_mean_or_none(
            _metric_values(cases, lambda s: s.dependency_jaccard)
        ),
        mean_duration_similarity=_mean_or_none(
            _metric_values(cases, lambda s: s.duration_similarity)
        ),
        mean_duration_ms=_mean_or_none(duration_values),
        total_input_tokens=total_input if has_input else None,
        total_output_tokens=total_output if has_output else None,
        total_estimated_cost_usd=total_cost if has_cost else None,
        retry_rate=retry_rate,
        mean_human_grade=_mean_or_none([float(g) for g in grades]),
        graded_count=len(grades),
    )
