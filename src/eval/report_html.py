"""HTML reports for eval runs and comparisons."""

from __future__ import annotations

import html
import json
from typing import Any, Dict, Optional

from src.eval.aggregates import cost_for_case, cost_for_run, prices_for_model
from src.eval.models import AutomaticScores, CaseRecord, EvalRun, Metric
from src.eval.renderer import render_recipe
from src.eval.store import load_config


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _metric_cell(metric: Metric) -> str:
    if metric.skipped_reason:
        return f"<span class='skip'>skipped ({_esc(metric.skipped_reason)})</span>"
    if metric.value is None:
        return "<span class='skip'>—</span>"
    if isinstance(metric.value, float):
        return _esc(f"{metric.value:.4g}")
    return _esc(metric.value)


def _scores_table(scores: AutomaticScores) -> str:
    rows = [
        ("Structural validity", scores.structural_validity.passed),
        ("Ingredient precision", scores.ingredient_precision),
        ("Ingredient recall", scores.ingredient_recall),
        ("Ingredient F1", scores.ingredient_f1),
        ("Amount MAE", scores.amount_mae),
        ("Amount mean rel. error", scores.amount_mean_relative_error),
        ("Unit mismatches", scores.amount_unit_mismatches),
        ("Step count delta", scores.step_count_delta),
        ("Dependency Jaccard", scores.dependency_jaccard),
        ("Duration similarity", scores.duration_similarity),
    ]
    body = []
    for label, value in rows:
        cell = _metric_cell(value) if isinstance(value, Metric) else _esc(value)
        body.append(f"<tr><th>{_esc(label)}</th><td>{cell}</td></tr>")
    missing = scores.missing_ingredients.value or []
    extra = scores.extra_ingredients.value or []
    body.append(f"<tr><th>Missing ingredients</th><td>{_esc(', '.join(missing) or '—')}</td></tr>")
    body.append(f"<tr><th>Extra ingredients</th><td>{_esc(', '.join(extra) or '—')}</td></tr>")
    errors = scores.structural_validity.errors
    if errors:
        err_html = "<br>".join(_esc(err.get("message", err)) for err in errors)
        body.append(f"<tr><th>Validation errors</th><td>{err_html}</td></tr>")
    return "<table class='scores'>" + "".join(body) + "</table>"


def _format_usd(value: Optional[float]) -> str:
    if value is None:
        return "—"
    return f"${value:.4f}"


def _rendered_recipe(recipe: Optional[Dict[str, Any]], config) -> str:
    if recipe is None:
        return "<p class='error'>None</p>"
    result = render_recipe(
        recipe, config.renderer_command, timeout_seconds=config.renderer_timeout_seconds
    )
    if not result.ok:
        fallback = (
            f"<pre class='json'>{_esc(json.dumps(recipe, indent=2, ensure_ascii=False))}</pre>"
        )
        return f"<p class='error'>Render error: {_esc(result.error)}</p>{fallback}"
    return f"<div class='render'>{result.output}</div>"


def _recipe_panel(title: str, recipe: Optional[Dict[str, Any]], config) -> str:
    return (
        f"<section class='recipe'><h3>{_esc(title)}</h3>"
        f"{_rendered_recipe(recipe, config)}</section>"
    )


def _attempt_meta(attempt) -> str:
    usage = attempt.usage
    bits = [f"{attempt.duration_ms} ms" if attempt.duration_ms is not None else None]
    if usage.input_tokens is not None or usage.output_tokens is not None:
        bits.append(f"{usage.input_tokens or 0} in / {usage.output_tokens or 0} out")
    if usage.estimated_cost_usd is not None:
        bits.append(_format_usd(usage.estimated_cost_usd))
    line = " · ".join(b for b in bits if b)
    errors = "".join(f"<li>{_esc(err.message)}</li>" for err in (attempt.validation_errors or []))
    retry = (
        f"<p class='error'>Retry: {_esc(attempt.retry_reason)}</p>" if attempt.retry_reason else ""
    )
    err_block = f"<ul class='error'>{errors}</ul>" if errors else ""
    return f"<p class='attempt-meta'>{_esc(line)}</p>{retry}{err_block}"


def _produced_cycle(case: CaseRecord, config) -> str:
    """Rendered produced recipes for every attempt, with prev/next controls."""
    if not case.attempts:
        return _recipe_panel("Produced", case.produced_recipe, config)
    slides = []
    last_index = len(case.attempts) - 1
    for index, attempt in enumerate(case.attempts):
        recipe = attempt.parsed_recipe
        if recipe is None and index == last_index:
            recipe = case.produced_recipe
        hidden_attr = "" if index == last_index else "hidden"
        slides.append(
            f"<div class='slide' data-slide {hidden_attr} data-index='{index}'>"
            f"<h4>Attempt {attempt.attempt_number}</h4>"
            f"{_attempt_meta(attempt)}"
            f"{_rendered_recipe(recipe, config)}"
            "</div>"
        )
    total = len(slides)
    return f"""
<section class="recipe" data-cycle>
  <h3>Produced</h3>
  <div class="cycle-nav">
    <button type="button" data-prev aria-label="Previous attempt">←</button>
    <span data-cycle-label>Attempt {total} / {total}</span>
    <button type="button" data-next aria-label="Next attempt">→</button>
  </div>
  {"".join(slides)}
</section>
"""


def _grade_options(current: Optional[int]) -> str:
    parts = ['<option value="">—</option>']
    for number in range(1, 6):
        selected = " selected" if current == number else ""
        parts.append(f'<option value="{number}"{selected}>{number}</option>')
    return "".join(parts)


def _grade_form(case: CaseRecord) -> str:
    current = case.human_grade.score if case.human_grade else None
    comment = case.human_grade.comment if case.human_grade else ""
    return f"""
<form class="grade" method="post" action="/grades">
  <input type="hidden" name="caseId" value="{_esc(case.case_id)}" />
  <label>Grade
    <select name="score" required>{_grade_options(current)}</select>
  </label>
  <label>Comment <input type="text" name="comment" value="{_esc(comment)}" /></label>
  <button type="submit">Save grade</button>
</form>
"""


def _case_html(case: CaseRecord, expected: Optional[Dict[str, Any]], config, prices=None) -> str:
    source = _esc((case.input.extracted_text or "")[:2000])
    error = ""
    if case.error:
        reason = ""
        if case.attempts:
            last = case.attempts[-1].retry_reason
            if last:
                reason = f" — {_esc(last)}"
        error = f"<p class='error'>{_esc(case.error.code)}: {_esc(case.error.message)}{reason}</p>"
    grade = ""
    if case.human_grade:
        grade = (
            f"<p>Human grade: <strong>{case.human_grade.score}</strong> — "
            f"{_esc(case.human_grade.comment)}</p>"
        )
    case_cost = cost_for_case(case, prices)
    input_tokens = sum(a.usage.input_tokens or 0 for a in case.attempts)
    output_tokens = sum(a.usage.output_tokens or 0 for a in case.attempts)
    return f"""
<article class="case" id="case-{_esc(case.case_id)}">
  <h2>{_esc(case.case_id)} <span class="status {case.status}">{case.status}</span></h2>
  <p>Language: {_esc(case.input.language)} · Duration: {case.duration_ms} ms ·
     Attempts: {len(case.attempts)} · Tokens: {input_tokens} in / {output_tokens} out ·
     Cost: {_esc(_format_usd(case_cost))}</p>
  {error}
  {grade}
  {_grade_form(case)}
  <details><summary>Source text</summary><pre>{source}</pre></details>
  {_scores_table(case.scores)}
  <div class="recipes">
    {_produced_cycle(case, config)}
    {_recipe_panel("Expected", expected, config)}
  </div>
</article>
"""


def render_run_html(run: EvalRun, expected_by_case: Optional[Dict[str, Any]] = None) -> str:
    config = load_config()
    prices = prices_for_model(
        config.model_prices_usd_per_m_tok,
        run.configuration.model,
        run.configuration.api_model,
    )
    run_cost = cost_for_run(run, config.model_prices_usd_per_m_tok)
    expected_by_case = expected_by_case or {}
    cases_html = "".join(
        _case_html(case, expected_by_case.get(case.case_id), config, prices) for case in run.cases
    )
    agg = run.aggregates
    prompt_file = run.configuration.prompt_file or "(production default)"
    prompt_block = ""
    if run.configuration.system_prompt:
        prompt_block += (
            "<details><summary>System prompt</summary>"
            f"<pre>{_esc(run.configuration.system_prompt)}</pre></details>"
        )
    if run.configuration.prompt_text:
        prompt_block += (
            "<details><summary>User prompt template</summary>"
            f"<pre>{_esc(run.configuration.prompt_text)}</pre></details>"
        )
    summary = f"""
<table class="summary">
  <tr><th>Run</th><td>{_esc(run.run_id)}</td></tr>
  <tr><th>Status</th><td>{_esc(run.status)}</td></tr>
  <tr><th>Model</th><td>{_esc(run.configuration.model)} ({_esc(run.configuration.api_model)})</td></tr>
  <tr><th>Prompt file</th><td>{_esc(prompt_file)}</td></tr>
  <tr><th>Cases</th><td>{agg.case_count} ({agg.success_count} ok / {agg.failed_count} failed)</td></tr>
  <tr><th>Validity rate</th><td>{_esc(agg.validity_rate)}</td></tr>
  <tr><th>Mean ingredient F1</th><td>{_esc(agg.mean_ingredient_f1)}</td></tr>
  <tr><th>Mean amount MAE</th><td>{_esc(agg.mean_amount_mae)}</td></tr>
  <tr><th>Mean duration ms</th><td>{_esc(agg.mean_duration_ms)}</td></tr>
  <tr><th>Retry rate</th><td>{_esc(agg.retry_rate)}</td></tr>
  <tr><th>Tokens</th><td>{_esc(agg.total_input_tokens)} in / {_esc(agg.total_output_tokens)} out</td></tr>
  <tr><th>Estimated cost USD</th><td>{_esc(_format_usd(run_cost))}</td></tr>
  <tr><th>Mean human grade</th><td>{_esc(agg.mean_human_grade)}</td></tr>
</table>
{prompt_block}
"""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/>
<title>Eval run {_esc(run.run_id)}</title>
<style>
 body {{ font-family: sans-serif; margin: 1.5rem; color: #111; }}
 table {{ border-collapse: collapse; margin: 0.5rem 0 1rem; }}
 th, td {{ border: 1px solid #ccc; padding: 0.3rem 0.6rem; text-align: left; vertical-align: top; }}
 .status.failed {{ color: #a00; }} .status.success {{ color: #060; }}
 .error {{ color: #a00; }} .skip {{ color: #666; }}
 .recipes {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; }}
 article.case {{ border-top: 2px solid #222; padding-top: 1rem; margin-top: 1.5rem; }}
 pre {{ white-space: pre-wrap; }}
 .cycle-nav {{ display: flex; align-items: center; gap: 0.6rem; margin: 0.4rem 0; }}
 .cycle-nav button {{ min-width: 2rem; }}
 .attempt-meta {{ color: #555; font-size: 0.9rem; }}
 img {{ max-width: 100%; }}
</style><link rel="stylesheet" href="/recipe_table.css" /></head><body>
<h1>Eval run {_esc(run.run_id)}</h1>
{summary}
{cases_html}
<script>
document.querySelectorAll("[data-cycle]").forEach(function (root) {{
  var slides = Array.prototype.slice.call(root.querySelectorAll("[data-slide]"));
  if (!slides.length) return;
  var label = root.querySelector("[data-cycle-label]");
  var i = slides.length - 1;
  function show() {{
    slides.forEach(function (slide, n) {{ slide.hidden = n !== i; }});
    if (label) label.textContent = "Attempt " + (i + 1) + " / " + slides.length;
  }}
  var prev = root.querySelector("[data-prev]");
  var next = root.querySelector("[data-next]");
  if (prev) prev.addEventListener("click", function () {{
    i = (i - 1 + slides.length) % slides.length;
    show();
  }});
  if (next) next.addEventListener("click", function () {{
    i = (i + 1) % slides.length;
    show();
  }});
  show();
}});
</script>
<script src="/recipe_table.js"></script>
</body></html>
"""


def render_comparison_html(comparison: Dict[str, Any]) -> str:
    run_ids = comparison.get("runIds") or []
    overlap = comparison.get("overlapCaseIds") or []
    unmatched = comparison.get("unmatchedByRun") or {}
    per_run = comparison.get("perRun") or {}
    deltas = comparison.get("deltas") or {}
    metric_names = [
        "validityRate",
        "meanIngredientF1",
        "meanAmountMae",
        "meanStepCountAbsDelta",
        "meanDependencyJaccard",
        "meanDurationSimilarity",
        "meanDurationMs",
        "totalEstimatedCostUsd",
        "retryRate",
        "meanHumanGrade",
    ]
    header = "".join(f"<th>{_esc(rid)}</th>" for rid in run_ids)
    rows = []
    for metric in metric_names:
        cells = "".join(f"<td>{_esc((per_run.get(rid) or {}).get(metric))}</td>" for rid in run_ids)
        rows.append(f"<tr><th>{_esc(metric)}</th>{cells}<td>{_esc(deltas.get(metric))}</td></tr>")
    unmatched_html = "".join(
        f"<li>{_esc(rid)}: {_esc(', '.join(ids) or '(none)')}</li>"
        for rid, ids in unmatched.items()
    )
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"/>
<title>Eval comparison</title>
<style>
 body {{ font-family: sans-serif; margin: 1.5rem; }}
 table {{ border-collapse: collapse; }}
 th, td {{ border: 1px solid #ccc; padding: 0.3rem 0.6rem; }}
</style></head><body>
<h1>Run comparison</h1>
<p>Overlap cases ({len(overlap)}): {_esc(', '.join(overlap) or '(none)')}</p>
<ul>{unmatched_html}</ul>
<table>
<tr><th>Metric</th>{header}<th>Delta vs first</th></tr>
{"".join(rows)}
</table>
</body></html>
"""
