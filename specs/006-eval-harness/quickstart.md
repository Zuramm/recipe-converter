# Quickstart: Recipe Conversion Eval Harness

**Feature**: Recipe Conversion Eval Harness  
**Date**: 2026-09-01

## Overview

Local CLI to **collect** conversion traces against a golden set, then **report**, **review** (HTML + human grades), and **compare** runs. JSON under `evals/runs/` is the source of truth. This is not a production API.

Automatic scores compare field-by-field (ingredient overlap, amounts, step graph, durations, schema/business rules). They do **not** require the full JSON objects to be equal.

## Prerequisites

- Python 3.14 venv with project deps (`source .venv/bin/activate`)
- `AWS` credentials configured for `eu-central-1` with Bedrock model access (collection only; reports/review/compare/scorer tests do not call Bedrock)
- Golden cases in `evals/cases/`
- Optional recipe renderer command in `evals/config.json`

## 1. Add eval cases

One JSON file per recipe. `caseId` must match the filename stem. Provide `url` and/or `sourceText`.

`evals/cases/pasta.json`:

```json
{
  "caseId": "pasta",
  "url": "https://example.com/recipes/pasta",
  "language": "en",
  "expectedRecipe": {
    "name": "Simple Pasta",
    "description": "A simple pasta recipe",
    "preparationDuration": "PT10M",
    "cookingDuration": "PT20M",
    "sourceUrl": "https://example.com/recipes/pasta",
    "ingredients": [
      { "name": "pasta", "amount": { "value": 200, "unit": "Gram" } },
      { "name": "salt", "amount": null }
    ],
    "steps": [
      {
        "title": "Boil",
        "note": "until al dente",
        "ingredients": [
          { "name": "pasta", "amount": { "value": 200, "unit": "Gram" } },
          { "name": "salt", "amount": null }
        ],
        "utensils": ["pot"],
        "requires": []
      }
    ]
  }
}
```

Cases with only `sourceText` skip URL fetching (useful for offline fixtures).

## 2. Optional config

`evals/config.json`:

```json
{
  "rendererCommand": ["python", "path/to/your_recipe_renderer.py"],
  "rendererTimeoutSeconds": 10,
  "amountRelativeTolerance": 0.1,
  "durationRelativeTolerance": 0.5,
  "promptFile": "evals/prompts/v2.txt"
}
```

Renderer contract: structured recipe JSON on stdin, human-readable document on stdout (HTML fragment preferred). Non-zero exit or timeout → that case shows a render error; the rest of the report still works.

`promptFile` is optional. Omit it (or set `null`) to use the production conversion prompt. Relative paths are resolved from the repo root. `--prompt` on collect overrides this.

## 3. Collect a run

```bash
source .venv/bin/activate
python -m src.eval collect --model sonet
python -m src.eval collect --model haiku
python -m src.eval collect --model sonet --prompt evals/prompts/v2.txt
```

Dump the current production template to edit a copy:

```bash
python -m src.eval dump-prompt -o evals/prompts/v2.txt
```

The template must include `{recipe}` in the user message. Optional: `{url}`, `{language}`. To send a separate system message, split the file with `===SYSTEM===` / `===USER===` (see [evals/prompts/README.md](../../evals/prompts/README.md)). Literal braces in JSON examples in the **user** section must be doubled (`{{` / `}}`).

- Writes `evals/runs/<timestamp>-<model>/run.json` after **each** case
- One failed recipe does not stop the run
- Ctrl-C marks the run `incomplete`; finished cases stay on disk
- Each collect creates a **new** run directory (old grades are untouched)

## 4. Inspect JSON / terminal summary

```bash
python -m src.eval report 20260901T090000Z-sonet
```

Prints the run path, status, and aggregates (validity rate, mean ingredient F1, cost, duration, retries, human grades if any). The full document is `evals/runs/<runId>/run.json`.

## 5. Human review in HTML

```bash
python -m src.eval review 20260901T090000Z-sonet
```

Opens a localhost server (default port 8765). In the browser:

- Source context, automatic scores, errors
- Produced and expected recipes via **your** renderer
- Grade 1–5 + optional comment → saved on the run JSON

Refresh to confirm the grade persisted. Re-submitting a grade replaces the previous one. Failed conversions can still be graded.

## 6. Compare runs

```bash
python -m src.eval compare 20260901T090000Z-sonet 20260901T100000Z-haiku
```

Terminal table of overlap-only aggregates and deltas (second minus first). Unmatched case IDs are listed. HTML:

```bash
python -m src.eval compare 20260901T090000Z-sonet 20260901T100000Z-haiku --html
```

Fewer than two run IDs prints that comparison needs two runs, then falls back to a single-run `report` summary.

## What “quality changed” looks like

Example terminal excerpt:

```text
metric                    sonet     haiku     delta
validityRate              1.00      0.87      -0.13
meanIngredientF1          0.91      0.74      -0.17
meanAmountMae             4.2       18.0      +13.8
meanDependencyJaccard     0.80      0.61      -0.19
meanDurationMs            8200      3100      -5100
totalEstimatedCostUsd     0.42      0.08      -0.34
retryRate                 0.13      0.40      +0.27
meanHumanGrade            4.2       —         —
overlap cases             15
unmatched                 (none)
```

A drop in ingredient F1 with a valid schema is a real regression even though no two recipe JSONs matched exactly.

## Testing without Claude

```bash
source .venv/bin/activate
pytest tests/unit/test_eval_scorer.py tests/unit/test_eval_compare.py tests/unit/test_eval_store.py tests/unit/test_eval_grades.py
```

Scorer tests use fixture recipes (missing ingredient, shuffled step indices, amount within/outside 10%). Grade tests write a temp `run.json` and POST to the review handler.

## Troubleshooting

| Symptom | What to check |
| ------- | ------------- |
| Collection refuses to start | `evals/cases/` empty or files fail the case schema |
| Scores all skipped | Case has no `expectedRecipe`, or conversion produced no recipe |
| HTML recipes blank | `rendererCommand` missing/failing; case still shows scores and grade form |
| Grade disappears | Review server must be the one serving that `runId`; confirm `run.json` `humanGrade` |
| Comparison looks unfair | Different case sets — read unmatched lists; averages are overlap-only |
| Interrupted run | Open it anyway; status is `incomplete`; collect again to start a new run |
