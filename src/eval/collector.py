"""Collect eval runs by tracing the production converter."""

from __future__ import annotations

import signal
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from src.eval.models import (
    CaseInputSnapshot,
    CaseRecord,
    ConversionAttempt,
    ErrorPayload,
    EvalCase,
    EvalConfig,
    EvalRun,
    RunConfiguration,
    TokenUsage,
    ValidationErrorRecord,
)
from src.eval.aggregates import estimate_cost_usd, prices_for_model
from src.eval.scorer import score_recipe
from src.eval.store import (
    PromptTemplate,
    allocate_run_id,
    current_git_commit,
    load_cases,
    load_config,
    load_prompt_template,
    repo_root,
    resolve_prompt_path,
    save_run,
)
from src.models.request import ConversionRequest
from src.models.response import ConversionResponse, ErrorResponse
from src.services.bedrock_client import resolve_max_tokens
from src.services.converter import ConversionTrace, convert_recipe_traced
from src.utils.model_selection import ModelSelection

ConvertFn = Callable[
    ...,
    Tuple[ConversionResponse | ErrorResponse, ConversionTrace],
]


class EmptyDatasetError(ValueError):
    """Raised when there are no eval cases to collect."""


def _estimate_cost(
    model: str, input_tokens: Optional[int], output_tokens: Optional[int], config: EvalConfig
) -> Optional[float]:
    prices = prices_for_model(config.model_prices_usd_per_m_tok, model)
    return estimate_cost_usd(input_tokens, output_tokens, prices)


def _attempts_from_trace(
    trace: ConversionTrace, model: str, config: EvalConfig
) -> List[ConversionAttempt]:
    attempts: List[ConversionAttempt] = []
    for item in trace.attempts:
        usage_raw = item.usage or {}
        input_tokens = usage_raw.get("input_tokens")
        output_tokens = usage_raw.get("output_tokens")
        usage = TokenUsage(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            usage_unavailable=bool(usage_raw.get("usage_unavailable", True)),
            estimated_cost_usd=_estimate_cost(model, input_tokens, output_tokens, config),
        )
        attempts.append(
            ConversionAttempt(
                attempt_number=item.attempt_number,
                started_at=item.started_at,
                duration_ms=item.duration_ms,
                raw_response=item.raw_response,
                parsed_recipe=item.parsed_recipe,
                validation_errors=[
                    ValidationErrorRecord.model_validate(err) if isinstance(err, dict) else err
                    for err in item.validation_errors
                ],
                retry_reason=item.retry_reason,
                usage=usage,
            )
        )
    return attempts


def _error_payload(result: ErrorResponse) -> ErrorPayload:
    details = None
    if result.error.details is not None:
        details = result.error.details.model_dump()
    return ErrorPayload(code=result.error.code, message=result.error.message, details=details)


def collect_case(
    case: EvalCase,
    model: str,
    config: EvalConfig,
    convert_fn: Optional[ConvertFn] = None,
    prompt_template: Optional[str] = None,
    system_prompt: Optional[str] = None,
) -> CaseRecord:
    """Run one eval case through the converter and score it."""
    convert_fn = convert_fn or convert_recipe_traced
    started = datetime.now(timezone.utc)
    url = case.url or f"https://eval.local/cases/{case.case_id}"
    request = ConversionRequest(url=url, language=case.language, model=model)  # type: ignore[arg-type]
    source_text = case.source_text
    result, trace = convert_fn(
        request,
        recipe_text=source_text,
        prompt_template=prompt_template,
        system_prompt=system_prompt,
    )

    ended = datetime.now(timezone.utc)
    produced = None
    error = None
    status: str = "failed"
    if isinstance(result, ConversionResponse):
        produced = result.recipe.model_dump(mode="json", exclude_none=True)
        status = "success"
    elif isinstance(result, ErrorResponse):
        error = _error_payload(result)

    scores = score_recipe(
        produced,
        case.expected_recipe,
        amount_relative_tolerance=config.amount_relative_tolerance,
        duration_relative_tolerance=config.duration_relative_tolerance,
    )
    return CaseRecord(
        case_id=case.case_id,
        status=status,  # type: ignore[arg-type]
        started_at=started,
        ended_at=ended,
        duration_ms=int((ended - started).total_seconds() * 1000),
        input=CaseInputSnapshot(
            url=case.url,
            language=case.language,
            used_provided_source_text=source_text is not None,
            extracted_text=trace.extracted_text,
            image_urls=list(trace.image_urls or []),
        ),
        attempts=_attempts_from_trace(trace, model, config),
        produced_recipe=produced,
        error=error,
        scores=scores,
        human_grade=None,
    )


def _resolved_prompt(
    prompt_file: Optional[Path], config: EvalConfig, root: Optional[Path]
) -> Tuple[Optional[str], Optional[str], Optional[str]]:
    """Return (user template, system prompt, resolved path). CLI path wins over config.promptFile."""
    template: Optional[PromptTemplate] = None
    resolved_str: Optional[str] = None
    if prompt_file is not None:
        resolved = resolve_prompt_path(prompt_file, base=Path.cwd())
        template = load_prompt_template(resolved)
        resolved_str = str(resolved)
    elif config.prompt_file:
        resolved = resolve_prompt_path(Path(config.prompt_file), base=root or repo_root())
        template = load_prompt_template(resolved)
        resolved_str = str(resolved)
    if template is None:
        return None, None, None
    return template.user, template.system, resolved_str


def collect_run(
    model: str = "sonet",
    cases_directory: Optional[Path] = None,
    root: Optional[Path] = None,
    convert_fn: Optional[ConvertFn] = None,
    prompt_file: Optional[Path] = None,
) -> EvalRun:
    """Collect a full eval run. Writes run.json after every case."""
    config = load_config(root)
    prompt_template, system_prompt, prompt_file_used = _resolved_prompt(prompt_file, config, root)
    cases = load_cases(cases_directory)
    if not cases:
        raise EmptyDatasetError("No eval cases found. Add JSON files under evals/cases/.")

    created = datetime.now(timezone.utc)
    run_id = allocate_run_id(model, when=created, root=root)
    run = EvalRun(
        run_id=run_id,
        status="running",
        created_at=created,
        completed_at=None,
        configuration=RunConfiguration(
            model=model,
            api_model=ModelSelection.get_api_model_name(model),
            prompt_text=prompt_template,
            system_prompt=system_prompt,
            prompt_file=prompt_file_used,
            temperature=1.0,
            max_tokens=resolve_max_tokens(model),
            amount_relative_tolerance=config.amount_relative_tolerance,
            duration_relative_tolerance=config.duration_relative_tolerance,
            git_commit=current_git_commit(root),
            harness_version="1",
        ),
        cases=[],
    )
    save_run(run, root)

    interrupted = {"flag": False}

    def _on_sigint(_signum, _frame):
        interrupted["flag"] = True

    previous = signal.getsignal(signal.SIGINT)
    signal.signal(signal.SIGINT, _on_sigint)
    try:
        for case in cases:
            if interrupted["flag"]:
                break
            try:
                record = collect_case(
                    case,
                    model,
                    config,
                    convert_fn=convert_fn,
                    prompt_template=prompt_template,
                    system_prompt=system_prompt,
                )
            except KeyboardInterrupt:
                interrupted["flag"] = True
                break
            except Exception as exc:  # noqa: BLE001 - case failures must not abort the run
                now = datetime.now(timezone.utc)
                record = CaseRecord(
                    case_id=case.case_id,
                    status="failed",
                    started_at=now,
                    ended_at=now,
                    duration_ms=0,
                    input=CaseInputSnapshot(
                        url=case.url,
                        language=case.language,
                        used_provided_source_text=case.source_text is not None,
                        extracted_text=case.source_text,
                        image_urls=[],
                    ),
                    attempts=[],
                    produced_recipe=None,
                    error=ErrorPayload(code="COLLECT_ERROR", message=str(exc), details={}),
                    scores=score_recipe(None, case.expected_recipe),
                    human_grade=None,
                )
            run.cases.append(record)
            save_run(run, root)
            if interrupted["flag"]:
                break
    finally:
        signal.signal(signal.SIGINT, previous)

    run.completed_at = datetime.now(timezone.utc)
    run.status = "incomplete" if interrupted["flag"] or len(run.cases) < len(cases) else "complete"
    if interrupted["flag"]:
        run.status = "incomplete"
    save_run(run, root)
    return run
