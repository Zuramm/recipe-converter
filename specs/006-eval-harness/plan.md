# Implementation Plan: Recipe Conversion Eval Harness

**Branch**: `006-eval-harness` | **Date**: 2026-09-01 | **Spec**: [spec.md](./spec.md)
**Input**: Feature specification from `/specs/006-eval-harness/spec.md`

**Note**: This template is filled in by the `/speckit.plan` command. See `.specify/templates/commands/plan.md` for the execution workflow.

## Summary

Add a local eval harness so the operator can judge conversion quality when swapping models or prompts. Collection runs the existing converter against a golden set (~15 recipes) and writes a complete JSON run (inputs, settings, attempts, raw outputs, validation, timing, token usage/cost, automatic field-level scores). Report creation turns saved runs into JSON and HTML. HTML review uses an operator-supplied recipe renderer and a tiny local server so 1–5 human grades persist on the run. Terminal and HTML comparison show aggregate deltas across runs. Exact full-recipe equality is not the quality signal.

## Technical Context

**Language/Version**: Python 3.11  
**Primary Dependencies**: Pydantic 2.0+, existing converter/validator/Claude client, pytest; stdlib `argparse`, `http.server`, `json`, `subprocess` (no new hosted eval platform)  
**Storage**: Local JSON files under `evals/` (cases, runs, optional config). No DynamoDB, no new cloud store  
**Testing**: pytest unit tests for scorers, run I/O, comparison, and grade persistence; fixture recipes (no live Claude required for scorer tests)  
**Target Platform**: Local operator machine (macOS/Linux CLI + browser). Not deployed to Lambda  
**Project Type**: single (Python API repo + local CLI tooling)  
**Performance Goals**: Score a case in under 1 second; HTML review of one case usable in under 30 seconds; 15-recipe collection is bounded by Claude latency (minutes, acceptable)  
**Constraints**: Must not change production conversion behavior; record everything the converter can expose; incremental save after each case; no Promptfoo/Braintrust; renderer is an external command  
**Scale/Scope**: One operator, ~15 golden cases, small number of saved runs, sequential collection

## Constitution Check

_GATE: Must pass before Phase 0 research. Re-check after Phase 1 design._

Verify compliance with Recipe Converter API Constitution principles:

-   **Simplicity First**: ✅ Local CLI + JSON files + stdlib HTTP server. No eval SaaS, no database, no frontend framework. Complexity (field-level scorers + trace) is the feature; each scorer is a pure function.
-   **AI-Native Development**: ✅ Pydantic models, JSON schemas, pytest fixtures, and isolated scorer functions are straightforward for Claude to implement and extend.
-   **Fail Fast**: ✅ Scorers and comparison can be tested with fixtures before any paid Claude call. Collection can be tried on one case first.
-   **Observable**: ✅ The run JSON *is* the debug log: every attempt, validation error, duration, and token count is stored. Collection logs progress per case.
-   **Type Safety**: ✅ Pydantic models for eval case, run, scores, and grades. No TypeScript/Zod (Python project uses Pydantic, same as prior features).
-   **Commit Often**: ✅ Natural commit slices: trace hook, scorers, collector I/O, HTML/report, review server, comparison, tests.
-   **Technical Constraints**: ✅ No new monthly infrastructure. Production API stays serverless. Eval is local tooling because a 15-recipe Claude run cannot fit a 30s Lambda timeout. Operator controls API spend.
-   **Decision Framework**: ✅ Works for single-user testing, debuggable from one JSON file, AI-assistable, zero infra cost, no deploy step for the harness.
-   **Non-Goals**: ✅ No multi-tenancy, no hosted workspace, no LLM-as-judge, no production API change beyond an additive trace return that the API handler ignores.

**Violations**: None. Local CLI is not a new production service; constitution “serverless only” applies to the deployed API.

**Post-Phase 1 Re-check**: ✅ Design stays file-based and local. The only production touch is an additive traced conversion helper that does not change conversion outcomes. Review HTTP API is operator-started and ephemeral.

## Project Structure

### Documentation (this feature)

```text
specs/006-eval-harness/
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── eval-case.schema.json
│   ├── eval-run.schema.json
│   └── openapi.yaml
└── tasks.md                 # created later by /speckit.tasks
```

### Source Code (repository root)

```text
src/
├── services/
│   ├── converter.py         # Additive traced conversion helper (API path unchanged)
│   └── claude_client.py     # Record last-call usage/prompt metadata
├── eval/
│   ├── __init__.py
│   ├── __main__.py          # python -m src.eval
│   ├── cli.py               # collect / report / review / compare
│   ├── collector.py
│   ├── scorer.py
│   ├── aggregates.py
│   ├── compare.py
│   ├── report_html.py
│   ├── renderer.py          # invoke operator renderer command
│   ├── review_server.py     # stdlib HTTP server for HTML + grade POST
│   ├── store.py             # load/save cases and runs
│   └── models.py            # Pydantic eval entities
evals/
├── cases/                   # operator golden set (gitignored or committed as they choose)
├── runs/                    # collection output (gitignored)
└── config.json              # renderer command, optional scoring tolerances
tests/
├── unit/
│   ├── test_eval_scorer.py
│   ├── test_eval_aggregates.py
│   ├── test_eval_compare.py
│   ├── test_eval_store.py
│   └── test_eval_grades.py
└── fixtures/
    └── eval/                # tiny golden pairs for scorer tests
```

**Structure Decision**: Keep the production API layout. Add `src/eval/` for harness code and `evals/` for operator data. Do not put eval JSON in DynamoDB or behind `/convert`. Minimal production change: converter/claude_client expose trace and usage without altering conversion results.

## Phase 0: Research Complete

**Status**: ✅ Complete

**Research Document**: [research.md](./research.md)

**Key Decisions**:
1. **Custom harness, not Promptfoo/Braintrust** — matches “record everything” and the operator-supplied renderer
2. **Additive `convert_recipe_traced()`** — same conversion loop, returns a trace the API handler ignores
3. **Claude client last-call metadata** — input/output tokens recorded when the SDK provides them; estimated USD optional
4. **Filesystem JSON** — `evals/cases/`, `evals/runs/<run-id>/run.json`, incremental write after each case
5. **Field-level scorers** — ingredient F1, amount MAE with 10% / exact Piece, Jaccard on title-labeled dependency edges, duration relative error with 50% band
6. **Renderer = argv command** — recipe JSON on stdin, stdout embedded in HTML
7. **Review = stdlib HTTP server** — static HTML cannot persist grades
8. **Comparison on overlapping case IDs** — unmatched cases listed, never mixed into averages

**All NEEDS CLARIFICATION markers resolved**: ✅

## Phase 1: Design Complete

**Status**: ✅ Complete

**Design Artifacts Generated**:
- ✅ [data-model.md](./data-model.md) — entities, scoring rules, run states
- ✅ [contracts/eval-case.schema.json](./contracts/eval-case.schema.json) — dataset case contract
- ✅ [contracts/eval-run.schema.json](./contracts/eval-run.schema.json) — run artifact contract
- ✅ [contracts/openapi.yaml](./contracts/openapi.yaml) — local review HTTP API
- ✅ [quickstart.md](./quickstart.md) — operator workflow
- ✅ Agent context updated — Cursor rules via `update-agent-context.sh cursor-agent`

**Design Decisions**:
1. CLI entry: `python -m src.eval {collect|report|review|compare}`
2. JSON run file is the source of truth; HTML is a view; grades PATCH that file
3. Cases may supply `sourceText` (skip URL fetch) and/or `url`
4. Human grade: integer 1–5 plus optional comment and timestamp; last write wins
5. Collection creates a new run ID every time; never overwrites an old run

## Complexity Tracking

> **Fill ONLY if Constitution Check has violations that must be justified**

| Violation | Why Needed | Simpler Alternative Rejected Because |
| --------- | ---------- | ------------------------------------ |
| N/A       | N/A        | N/A                                  |
