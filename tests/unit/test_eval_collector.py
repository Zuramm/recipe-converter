"""Unit tests for eval collection (stubbed converter, no Claude)."""

from pathlib import Path

import pytest

from src.eval.collector import collect_run
from src.eval.store import PromptLoadError
from src.models.recipe import Recipe
from src.models.response import ConversionResponse, ErrorResponse, ErrorInfo
from src.services.converter import ConversionTrace


def _write_case(directory: Path, case_id: str, source: str = "Boil pasta.") -> None:
    import json

    payload = {
        "caseId": case_id,
        "sourceText": source,
        "language": "en",
        "expectedRecipe": {
            "name": "Pasta",
            "description": "x",
            "preparationDuration": "PT10M",
            "cookingDuration": "PT20M",
            "sourceUrl": "https://example.com/recipes/pasta",
            "ingredients": [{"name": "pasta", "amount": {"value": 200, "unit": "Gram"}}],
            "steps": [
                {
                    "title": "Boil",
                    "note": "until done",
                    "ingredients": [{"name": "pasta", "amount": {"value": 200, "unit": "Gram"}}],
                    "utensils": ["pot"],
                    "requires": [],
                }
            ],
        },
    }
    (directory / f"{case_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def _ok_recipe() -> dict:
    return {
        "name": "Pasta",
        "description": "x",
        "preparationDuration": "PT10M",
        "cookingDuration": "PT20M",
        "sourceUrl": "https://example.com/recipes/pasta",
        "ingredients": [{"name": "pasta", "amount": {"value": 200, "unit": "Gram"}}],
        "steps": [
            {
                "title": "Boil",
                "note": "until done",
                "ingredients": [{"name": "pasta", "amount": {"value": 200, "unit": "Gram"}}],
                "utensils": ["pot"],
                "requires": [],
            }
        ],
        "images": [],
    }


def test_collect_continues_after_failed_case(tmp_path: Path):
    cases = tmp_path / "cases"
    cases.mkdir()
    _write_case(cases, "ok")
    _write_case(cases, "bad")

    def stub(request, recipe_text=None, prompt_template=None, **_kwargs):
        if "bad" in str(request.url):
            err = ErrorResponse(error=ErrorInfo(code="LLM_API_ERROR", message="boom"))
            return err, ConversionTrace()
        recipe = Recipe(**_ok_recipe())
        return ConversionResponse(recipe=recipe), ConversionTrace(extracted_text=recipe_text or "")

    run = collect_run(model="sonet", cases_directory=cases, root=tmp_path, convert_fn=stub)
    assert run.status == "complete"
    assert len(run.cases) == 2
    statuses = {c.case_id: c.status for c in run.cases}
    assert "failed" in statuses.values()
    assert "success" in statuses.values()
    failed = next(c for c in run.cases if c.status == "failed")
    assert failed.error is not None
    assert failed.error.code == "LLM_API_ERROR"


def test_collect_interrupt_marks_incomplete(tmp_path: Path):
    cases = tmp_path / "cases"
    cases.mkdir()
    _write_case(cases, "one")
    _write_case(cases, "two")

    def stub(request, recipe_text=None, prompt_template=None, **_kwargs):
        stub.calls += 1
        if stub.calls == 2:
            raise KeyboardInterrupt()
        recipe = Recipe(**_ok_recipe())
        return ConversionResponse(recipe=recipe), ConversionTrace(extracted_text=recipe_text or "")

    stub.calls = 0
    run = collect_run(model="haiku", cases_directory=cases, root=tmp_path, convert_fn=stub)
    assert run.status == "incomplete"
    assert len(run.cases) == 1
    assert run.cases[0].case_id == "one"


def test_collect_passes_prompt_template(tmp_path: Path):
    cases = tmp_path / "cases"
    cases.mkdir()
    _write_case(cases, "ok")
    prompt = tmp_path / "custom.txt"
    prompt.write_text("Convert {recipe} from {url} as {language}.", encoding="utf-8")
    seen = {}

    def stub(request, recipe_text=None, prompt_template=None, **_kwargs):
        seen["prompt_template"] = prompt_template
        recipe = Recipe(**_ok_recipe())
        return ConversionResponse(recipe=recipe), ConversionTrace(extracted_text=recipe_text or "")

    run = collect_run(
        model="sonet",
        cases_directory=cases,
        root=tmp_path,
        convert_fn=stub,
        prompt_file=prompt,
    )
    assert seen["prompt_template"] == "Convert {recipe} from {url} as {language}."
    assert run.configuration.prompt_text == seen["prompt_template"]
    assert run.configuration.prompt_file == str(prompt)


def test_collect_prompt_from_config(tmp_path: Path):
    cases = tmp_path / "cases"
    cases.mkdir()
    _write_case(cases, "ok")
    prompts = tmp_path / "evals" / "prompts"
    prompts.mkdir(parents=True)
    (prompts / "from-config.txt").write_text("Config {recipe}", encoding="utf-8")
    config_dir = tmp_path / "evals"
    (config_dir / "config.json").write_text(
        '{"promptFile": "evals/prompts/from-config.txt"}', encoding="utf-8"
    )
    seen = {}

    def stub(request, recipe_text=None, prompt_template=None, **_kwargs):
        seen["prompt_template"] = prompt_template
        recipe = Recipe(**_ok_recipe())
        return ConversionResponse(recipe=recipe), ConversionTrace()

    run = collect_run(model="sonet", cases_directory=cases, root=tmp_path, convert_fn=stub)
    assert seen["prompt_template"] == "Config {recipe}"
    assert run.configuration.prompt_text == "Config {recipe}"
    assert run.configuration.prompt_file.endswith("from-config.txt")


def test_collect_cli_prompt_overrides_config(tmp_path: Path):
    cases = tmp_path / "cases"
    cases.mkdir()
    _write_case(cases, "ok")
    (tmp_path / "evals").mkdir()
    (tmp_path / "evals" / "config.json").write_text(
        '{"promptFile": "evals/prompts/ignored.txt"}', encoding="utf-8"
    )
    cli_prompt = tmp_path / "cli.txt"
    cli_prompt.write_text("CLI {recipe}", encoding="utf-8")
    seen = {}

    def stub(request, recipe_text=None, prompt_template=None, **_kwargs):
        seen["prompt_template"] = prompt_template
        recipe = Recipe(**_ok_recipe())
        return ConversionResponse(recipe=recipe), ConversionTrace()

    collect_run(
        model="sonet",
        cases_directory=cases,
        root=tmp_path,
        convert_fn=stub,
        prompt_file=cli_prompt,
    )
    assert seen["prompt_template"] == "CLI {recipe}"


def test_collect_passes_system_prompt(tmp_path: Path):
    cases = tmp_path / "cases"
    cases.mkdir()
    _write_case(cases, "ok")
    prompt = tmp_path / "split.txt"
    prompt.write_text(
        "===SYSTEM===\nBe precise.\n===USER===\nConvert {recipe}\n",
        encoding="utf-8",
    )
    seen = {}

    def stub(request, recipe_text=None, prompt_template=None, system_prompt=None, **_kwargs):
        seen["prompt_template"] = prompt_template
        seen["system_prompt"] = system_prompt
        recipe = Recipe(**_ok_recipe())
        return ConversionResponse(recipe=recipe), ConversionTrace()

    run = collect_run(
        model="sonet",
        cases_directory=cases,
        root=tmp_path,
        convert_fn=stub,
        prompt_file=prompt,
    )
    assert seen["prompt_template"] == "Convert {recipe}"
    assert seen["system_prompt"] == "Be precise."
    assert run.configuration.prompt_text == "Convert {recipe}"
    assert run.configuration.system_prompt == "Be precise."


def test_collect_missing_prompt_file_fails_fast(tmp_path: Path):
    cases = tmp_path / "cases"
    cases.mkdir()
    _write_case(cases, "ok")

    with pytest.raises(PromptLoadError, match="not found"):
        collect_run(
            model="sonet",
            cases_directory=cases,
            root=tmp_path,
            convert_fn=lambda *a, **k: None,
            prompt_file=tmp_path / "missing.txt",
        )
