# Research: Recipe Conversion Eval Harness

**Date**: 2026-09-01  
**Feature**: Recipe Conversion Eval Harness

## Research Questions

1. Should this use Promptfoo/Braintrust/DeepEval or a custom harness?
2. How can collection capture every conversion attempt without changing production results?
3. How should token usage and cost be recorded given the current Claude client?
4. What field-level scoring algorithms meet the spec without exact JSON match?
5. How can HTML human grades persist without a hosted app?
6. What interface should the operator-supplied recipe renderer use?
7. Where should cases and runs live, and how should interrupted collection be saved?
8. How should multi-run comparison treat non-identical case sets?

## Findings

### 1. Custom harness vs eval platforms

**Decision**: Build a small in-repo Python CLI. Do not adopt Promptfoo, Braintrust, DeepEval, or LangSmith for this feature.

**Rationale**:
- The spec requires recording *everything* the converter already knows (attempts, validation, retries, settings) and embedding an operator-owned recipe renderer. Platforms evaluate a prompt string; they do not sit inside this conversion loop.
- Constitution: Simplicity First, minimize external services, single-operator scale (~15 cases).
- JSON-on-disk plus pytest is enough to compare two models.

**Alternatives considered**:
- Promptfoo YAML + `is-json` + custom JS assertions
  - **Rejected**: Weak access to retry/validation internals; renderer and grade-save would still be custom
- Braintrust/LangSmith hosted datasets
  - **Rejected**: Extra account, cost, and network dependency for a personal workflow
- Duplicate conversion in a standalone script
  - **Rejected**: Drift from production behavior

### 2. Capturing conversion traces

**Decision**: Add `convert_recipe_traced(request, recipe_text=None)` in `converter.py` that runs the existing loop and returns `(result, trace)`. `convert_recipe()` becomes a thin wrapper that returns only `result`. The API handler keeps calling `convert_recipe()`.

**Rationale**:
- Spec forbids changing conversion behavior; it also requires attempt-level raw output and validation errors.
- One loop avoids a second, drifting retry implementation.
- Optional `recipe_text` lets eval cases skip URL extraction when source text is already in the dataset.

**Trace contents per case**:
- Extracted text, image URL list (or extraction error)
- Prompt text actually sent (from Claude client)
- Model identifier (user-facing and API id)
- Each attempt: raw response, parsed JSON if any, validation errors, retry reason, duration, token usage
- Final recipe or error payload
- Wall-clock start/end

**Alternatives considered**:
- Monkey-patch / subclass Claude client only in eval
  - **Rejected**: Misses validation/retry structure unless eval reimplements the loop
- Always-on logging to CloudWatch
  - **Rejected**: Not a durable per-run artifact; not comparable later
- Optional callback parameter on `convert_recipe`
  - **Rejected**: Messier call sites; traced helper is clearer

**Claude client change**: After each `messages.create`, store `last_call_meta` on the client (`input_tokens`, `output_tokens`, `api_model`, `prompt`). Return type of `convert_recipe` stays `str` so existing callers are unchanged.

### 3. Usage and cost

**Decision**: Record SDK `usage.input_tokens` and `usage.output_tokens` per attempt when present. Store `usage_unavailable: true` when missing. Optionally compute `estimated_cost_usd` from a small constant price table in eval config; if the table has no entry for the model, omit cost rather than inventing it.

**Rationale**: Spec says record usage/cost when exposed; do not invent numbers. The current client discards the Message object after taking `.content[0].text` — metadata must be captured before that.

**Alternatives considered**:
- Call Anthropic cost APIs
  - **Rejected**: Extra dependency, not needed for relative comparison
- Ignore tokens
  - **Rejected**: Spec lists usage/cost as collected data for comparison

### 4. Field-level scoring

**Decision**: Pure functions in `src/eval/scorer.py`. No embeddings, no synonym lists, no exact full-object equality.

| Score | Algorithm |
| ----- | --------- |
| Structural validity | Existing `validate_json_schema`, `validate_indices`, `validate_tree_structure`. `passed` if error list empty; always store errors. |
| Ingredient overlap | Normalize names (Unicode casefold, strip, collapse whitespace, drop punctuation except spaces). Greedy 1:1 match on exact normalized name. Precision = matches / produced count; recall = matches / expected count; F1 = harmonic mean. Empty produced → precision 0 if expected nonempty. |
| Missing / extra | Expected names with no match; produced names with no match (original strings, not only normalized). |
| Amount accuracy | For matched pairs where both amounts are non-null and units match: Piece → absolute difference (tolerance = 0); Gram/Liter → relative error `abs(p-e)/max(abs(e), 1e-9)` with default 10% tolerance. Record MAE in native units, mean relative error, unit-mismatch count (excluded from MAE). Null vs non-null amount is a mismatch, not MAE. |
| Step count | `produced_len - expected_len` (signed) and absolute difference. |
| Dependency similarity | Label each step `normalized_title#occurrence` to disambiguate duplicate titles. Edge set = `(prereq_label, step_label)` from `requires`. Jaccard of edge sets. Both empty → 1.0. |
| Duration similarity | Parse ISO-8601 (`PT#H#M#S`, `#H`/`#M`/`#S` optional) to seconds. Relative error vs expected; score `max(0, 1 - rel_error)`. Default “similar” band 50%. Prep and cook recorded separately; aggregate uses the mean of available duration scores. |

Skipped scores store `{ "metric": null, "skippedReason": "..." }` rather than 0.

**Alternatives considered**:
- Exact JSON equality
  - **Rejected**: Spec FR-007
- Embedding similarity on whole recipe
  - **Rejected**: Opaque, extra model calls, hard to debug
- LLM-as-judge
  - **Rejected**: Out of scope for this feature
- Ingredient synonym dictionary
  - **Rejected**: Spec assumption is simple normalization for v1

### 5. Persisting human grades from HTML

**Decision**: `python -m src.eval review <run-id>` starts a stdlib `http.server` on localhost, serves the HTML report, and accepts `POST /grades` that writes into `run.json`. Last write wins. No JavaScript framework; a plain form is enough.

**Rationale**: A file:// HTML page cannot reliably write the run JSON. Spec requires grades saved with the run, not only on screen.

**Alternatives considered**:
- Static HTML + download updated JSON
  - **Rejected**: Easy to lose; not “saved with the run”
- CLI-only `grade` command
  - **Rejected**: Spec says grading happens in the HTML report
- Flask/FastAPI app
  - **Rejected**: Unnecessary dependency for one POST

### 6. Recipe renderer interface

**Decision**: `evals/config.json` contains `rendererCommand` as an argv list (e.g. `["python", "path/to/render.py"]`). For each recipe, the harness writes JSON to stdin (UTF-8), captures stdout, timeout ~10s. If the command is missing or non-zero, show a rendering error for that recipe only. Stdout is inserted into the HTML as a trusted local fragment (operator’s own tool). If stdout is empty, treat as render failure.

**Rationale**: Spec: operator provides the tool; harness accepts whatever format it returns. Stdin/stdout is format-agnostic (HTML, SVG, Markdown-as-HTML).

**Alternatives considered**:
- Python plugin `def render(recipe: dict) -> str`
  - **Rejected**: Less flexible for a tool that already exists outside this repo
- Harness-built recipe layout
  - **Rejected**: Explicitly out of scope
- Pass a file path as argv
  - **Rejected**: Stdin is enough and avoids temp-file cleanup

### 7. Storage, run IDs, interrupts

**Decision**:
- Cases: `evals/cases/<case-id>.json` (one case per file; `case-id` is the filename stem)
- Runs: `evals/runs/<run-id>/run.json` with `run-id` = `YYYYMMDDTHHMMSSZ-<model>`
- Config: `evals/config.json` (renderer, optional tolerances, optional price table)
- `evals/runs/` gitignored; cases may be committed
- After each case (and on SIGINT), rewrite `run.json` with `status: "running"` or `"incomplete"`
- On clean finish, `status: "complete"`
- Never overwrite an existing run directory

**Rationale**: Incremental save satisfies FR-006. New directory per collection satisfies “re-run does not clobber grades.”

**Alternatives considered**:
- SQLite
  - **Rejected**: JSON is the required report format; a DB is another copy
- One giant JSONL log
  - **Rejected**: Harder to open as “the report”

### 8. Comparison overlap

**Decision**: Case identity is `caseId`. Comparison aggregates use the intersection of case IDs. Unmatched IDs listed per run. Metrics that are null on a case are omitted from that metric’s mean (do not treat as 0). Fewer than two run IDs: print the requirement, still print a single-run summary (`python -m src.eval report`).

**Rationale**: Spec FR-022 / FR-023. Mixing different menus into one average would fake a quality change.

**Alternatives considered**:
- Union of cases with missing-as-zero
  - **Rejected**: Punishes the run that has extra cases
- Require identical sets or abort
  - **Rejected**: Operator will grow the golden set over time

## Technical Decisions Summary

| Decision | Choice | Rationale |
| -------- | ------ | --------- |
| Platform | In-repo CLI | Fits converter internals + renderer + grades |
| Conversion hook | `convert_recipe_traced()` | Same loop, API unchanged |
| Storage | JSON files under `evals/` | Spec report format; simple |
| Scoring | Field-level pure functions | Debuggable quality signal |
| Review | stdlib localhost server | Grades can be written back |
| Renderer | argv + stdin/stdout | Operator-owned format |
| Comparison | Overlap-only averages | Honest deltas |

## Dependencies and Integration Points

- `src/services/converter.py`: traced helper; optional pre-extracted text
- `src/services/claude_client.py`: `last_call_meta` after each API call
- `src/services/validator.py`: reused as-is for structural scores
- `src/models/recipe.py`: produced/expected recipe shape
- Operator dataset and renderer (not in production API)

## Open Questions Resolved

- ✅ No eval SaaS
- ✅ Trace via additive helper, not a second converter
- ✅ Tokens from SDK usage; cost optional
- ✅ Scoring algorithms documented above
- ✅ Grades via local HTTP POST
- ✅ Renderer is an external command
- ✅ Incremental JSON runs
- ✅ Compare on overlapping `caseId`s

## References

- Feature spec: `specs/006-eval-harness/spec.md`
- Converter loop: `src/services/converter.py`
- Claude client: `src/services/claude_client.py` (currently returns text only; Message.usage unused)
- Validators: `src/services/validator.py`
- Anthropic Messages API usage fields on the Message object
