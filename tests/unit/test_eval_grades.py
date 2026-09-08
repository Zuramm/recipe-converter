"""Unit tests for human grade persistence."""

from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import ValidationError

from src.eval.models import (
    CaseInputSnapshot,
    CaseRecord,
    EvalRun,
    HumanGrade,
    RunConfiguration,
)
from src.eval.store import allocate_run_id, save_human_grade, save_run


def _run_with_cases(tmp_path: Path, case_ids, statuses=None) -> str:
    run_id = allocate_run_id("sonet", root=tmp_path)
    now = datetime.now(timezone.utc)
    statuses = statuses or ["success"] * len(case_ids)
    cases = []
    for case_id, status in zip(case_ids, statuses):
        cases.append(
            CaseRecord(
                case_id=case_id,
                status=status,
                started_at=now,
                ended_at=now,
                duration_ms=1,
                input=CaseInputSnapshot(language="en"),
                produced_recipe={"name": "x"} if status == "success" else None,
            )
        )
    run = EvalRun(
        run_id=run_id,
        status="complete",
        created_at=now,
        configuration=RunConfiguration(model="sonet", api_model="x"),
        cases=cases,
    )
    save_run(run, tmp_path)
    return run_id


def test_grade_must_be_one_to_five():
    with pytest.raises(ValidationError):
        HumanGrade(score=0, comment="", graded_at=datetime.now(timezone.utc))
    with pytest.raises(ValidationError):
        HumanGrade(score=6, comment="", graded_at=datetime.now(timezone.utc))
    grade = HumanGrade(score=3, comment="ok", graded_at=datetime.now(timezone.utc))
    assert grade.score == 3


def test_last_write_wins(tmp_path: Path):
    run_id = _run_with_cases(tmp_path, ["pasta"])
    save_human_grade(run_id, "pasta", 2, "first", root=tmp_path)
    run = save_human_grade(run_id, "pasta", 5, "second", root=tmp_path)
    assert run.cases[0].human_grade.score == 5
    assert run.cases[0].human_grade.comment == "second"
    assert run.aggregates.mean_human_grade == 5
    assert run.aggregates.graded_count == 1


def test_failed_case_can_be_graded(tmp_path: Path):
    run_id = _run_with_cases(tmp_path, ["broken"], statuses=["failed"])
    run = save_human_grade(run_id, "broken", 1, "unusable", root=tmp_path)
    assert run.cases[0].status == "failed"
    assert run.cases[0].human_grade.score == 1
