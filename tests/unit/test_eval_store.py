"""Unit tests for eval case/run persistence."""

import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from src.eval.models import (
    CaseInputSnapshot,
    CaseRecord,
    EvalRun,
    RunAggregates,
    RunConfiguration,
)
from src.eval.store import (
    PromptLoadError,
    allocate_run_id,
    get_public_file,
    load_cases,
    load_prompt_template,
    load_run,
    save_run,
)


def _write_case(directory: Path, case_id: str, **overrides) -> None:
    payload = {
        "caseId": case_id,
        "sourceText": "Boil pasta.",
        "language": "en",
        "expectedRecipe": None,
    }
    payload.update(overrides)
    (directory / f"{case_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_load_cases_validates_filename_stem(tmp_path: Path):
    cases = tmp_path / "cases"
    cases.mkdir()
    _write_case(cases, "alpha")
    loaded = load_cases(cases)
    assert [c.case_id for c in loaded] == ["alpha"]


def test_load_cases_rejects_mismatched_case_id(tmp_path: Path):
    cases = tmp_path / "cases"
    cases.mkdir()
    _write_case(cases, "alpha", **{})
    (cases / "alpha.json").write_text(
        json.dumps({"caseId": "beta", "sourceText": "x", "language": "en"}),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="does not match"):
        load_cases(cases)


def test_allocate_run_id_unique(tmp_path: Path):
    when = datetime(2026, 9, 1, 12, 0, 0, tzinfo=timezone.utc)
    first = allocate_run_id("sonet", when=when, root=tmp_path)
    second = allocate_run_id("sonet", when=when, root=tmp_path)
    assert first == "20260901T120000Z-sonet"
    assert second == "20260901T120000Z-sonet-2"
    assert (tmp_path / "evals" / "runs" / first).is_dir()
    assert (tmp_path / "evals" / "runs" / second).is_dir()


def test_save_and_load_run_roundtrip(tmp_path: Path):
    run_id = allocate_run_id("haiku", root=tmp_path)
    now = datetime.now(timezone.utc)
    record = CaseRecord(
        case_id="pasta",
        status="success",
        started_at=now,
        ended_at=now,
        duration_ms=10,
        input=CaseInputSnapshot(language="en", used_provided_source_text=True),
        attempts=[],
        produced_recipe={"name": "Pasta"},
        error=None,
        human_grade=None,
    )
    run = EvalRun(
        run_id=run_id,
        status="running",
        created_at=now,
        configuration=RunConfiguration(model="haiku", api_model="claude-haiku"),
        cases=[record],
        aggregates=RunAggregates(),
    )
    path = save_run(run, tmp_path)
    assert path.is_file()
    loaded = load_run(run_id, tmp_path)
    assert loaded.run_id == run_id
    assert loaded.cases[0].case_id == "pasta"
    assert loaded.aggregates.case_count == 1
    save_run(loaded, tmp_path)
    again = json.loads(path.read_text(encoding="utf-8"))
    assert again["aggregates"]["caseCount"] == 1


def test_load_prompt_template_requires_recipe(tmp_path: Path):
    path = tmp_path / "bad.txt"
    path.write_text("no placeholder here", encoding="utf-8")
    with pytest.raises(PromptLoadError, match="recipe"):
        load_prompt_template(path)


def test_load_prompt_template_rejects_unknown_placeholder(tmp_path: Path):
    path = tmp_path / "bad.txt"
    path.write_text("{recipe} and {unknown}", encoding="utf-8")
    with pytest.raises(PromptLoadError, match="unknown placeholder"):
        load_prompt_template(path)


def test_load_prompt_template_missing_file(tmp_path: Path):
    with pytest.raises(PromptLoadError, match="not found"):
        load_prompt_template(tmp_path / "nope.txt")


def test_production_prompt_dumps_and_reloads(tmp_path: Path):
    from src.services.bedrock_client import DEFAULT_CONVERSION_PROMPT

    path = tmp_path / "default.txt"
    path.write_text(DEFAULT_CONVERSION_PROMPT, encoding="utf-8")
    loaded = load_prompt_template(path)
    assert loaded.user == DEFAULT_CONVERSION_PROMPT
    assert loaded.system is None
    assert "{recipe}" in loaded.user


def test_load_prompt_template_splits_system_and_user(tmp_path: Path):
    path = tmp_path / "split.txt"
    path.write_text(
        "===SYSTEM===\nBe a converter.\n===USER===\nConvert {recipe} as {language}.\n",
        encoding="utf-8",
    )
    loaded = load_prompt_template(path)
    assert loaded.system == "Be a converter."
    assert loaded.user == "Convert {recipe} as {language}."


def test_load_prompt_template_system_allows_json_braces(tmp_path: Path):
    path = tmp_path / "json.txt"
    path.write_text(
        '===SYSTEM===\n{"name": string}\n===USER===\nConvert {recipe}\n',
        encoding="utf-8",
    )
    loaded = load_prompt_template(path)
    assert loaded.system == '{"name": string}'


def test_load_prompt_template_system_without_user(tmp_path: Path):
    path = tmp_path / "bad.txt"
    path.write_text("===SYSTEM===\nOnly system, no {recipe}.\n", encoding="utf-8")
    with pytest.raises(PromptLoadError, match="USER"):
        load_prompt_template(path)


def test_load_prompt_template_empty_system(tmp_path: Path):
    path = tmp_path / "bad.txt"
    path.write_text("===SYSTEM===\n\n===USER===\nConvert {recipe}\n", encoding="utf-8")
    with pytest.raises(PromptLoadError, match="system section is empty"):
        load_prompt_template(path)


def test_load_prompt_template_system_after_user(tmp_path: Path):
    path = tmp_path / "bad.txt"
    path.write_text(
        "===USER===\nConvert {recipe}\n===SYSTEM===\nBe a converter.\n",
        encoding="utf-8",
    )
    with pytest.raises(PromptLoadError, match="before"):
        load_prompt_template(path)


def test_load_v4_prompt():
    from src.eval.store import repo_root

    path = repo_root() / "evals" / "prompts" / "v4-clearer-instructions.txt"
    loaded = load_prompt_template(path)
    assert loaded.system is not None
    assert "<role>" in loaded.system
    assert "{recipe}" in loaded.user
    assert "{language}" in loaded.user
    assert "{url}" in loaded.user
    assert "===SYSTEM===" not in loaded.system
    assert "===USER===" not in loaded.user


def test_get_public_file_serves_nested_path(tmp_path: Path):
    public = tmp_path / "evals" / "public"
    public.mkdir(parents=True)
    target = public / "recipe_table.css"
    target.write_text("body {}", encoding="utf-8")
    assert get_public_file("/recipe_table.css", tmp_path) == target.resolve()
    assert get_public_file("recipe_table.css", tmp_path) == target.resolve()


def test_get_public_file_rejects_missing_and_traversal(tmp_path: Path):
    public = tmp_path / "evals" / "public"
    public.mkdir(parents=True)
    (tmp_path / "secret.txt").write_text("nope", encoding="utf-8")
    assert get_public_file("/missing.css", tmp_path) is None
    assert get_public_file("/../secret.txt", tmp_path) is None
    assert get_public_file("/%2e%2e/secret.txt", tmp_path) is None
