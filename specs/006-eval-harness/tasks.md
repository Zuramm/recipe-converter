# Tasks: Recipe Conversion Eval Harness

**Input**: Design documents from `/specs/006-eval-harness/`
**Prerequisites**: plan.md (required), spec.md (required for user stories), research.md, data-model.md, contracts/

**Tests**: Included for scorers, store, grades, and comparison using fixtures (no live Claude). Plan and quickstart name these test files.

**Organization**: Tasks are grouped by user story to enable independent implementation and testing of each story.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: Can run in parallel (different files, no dependencies)
- **[Story]**: Which user story this task belongs to (e.g., US1, US2, US3, US4)
- Include exact file paths in descriptions

## Path Conventions

- **Single project**: `src/`, `tests/`, `evals/` at repository root
- Paths below match `specs/006-eval-harness/plan.md`

---

## Phase 1: Setup (Shared Infrastructure)

**Purpose**: Package layout and operator data directories

- [x] T001 Create `src/eval/` package with `src/eval/__init__.py` and `src/eval/__main__.py` that calls `cli.main`
- [x] T002 Create `evals/cases/`, `evals/runs/`, and `tests/fixtures/eval/` directories
- [x] T003 [P] Add `evals/runs/` to `.gitignore`
- [x] T004 [P] Add `evals/config.json.example` with `rendererCommand`, `rendererTimeoutSeconds`, `amountRelativeTolerance`, `durationRelativeTolerance`, and empty `modelPricesUsdPerMTok`

---

## Phase 2: Foundational (Blocking Prerequisites)

**Purpose**: Shared models, persistence, conversion trace, and CLI dispatch. No user story work until this is done.

**⚠️ CRITICAL**: No user story work can begin until this phase is complete

- [x] T005 Create Pydantic eval entities (`EvalCase`, `EvalConfig`, `EvalRun`, `RunConfiguration`, `CaseRecord`, `CaseInputSnapshot`, `ConversionAttempt`, `TokenUsage`, `AutomaticScores`, `Metric`, `HumanGrade`, `RunAggregates`) in `src/eval/models.py` matching `specs/006-eval-harness/data-model.md` and `specs/006-eval-harness/contracts/eval-run.schema.json`
- [x] T006 Implement load/validate cases from `evals/cases/`, allocate unique `runId`, and atomic write of `evals/runs/<runId>/run.json` in `src/eval/store.py`
- [x] T007 Implement `RunAggregates` computation (nulls omitted, never coerce skip to 0) in `src/eval/aggregates.py`
- [x] T008 Capture `last_call_meta` (`input_tokens`, `output_tokens`, `api_model`, `prompt`) after `messages.create` without changing the `str` return type in `src/services/claude_client.py`
- [x] T009 Add `convert_recipe_traced(request, recipe_text=None)` that runs the existing retry loop and returns `(result, trace)` in `src/services/converter.py`; keep `convert_recipe()` as a wrapper so `src/api/handler.py` is unchanged
- [x] T010 Implement argparse CLI skeleton (`collect`, `report`, `review`, `compare`) dispatching to modules in `src/eval/cli.py`

**Checkpoint**: Foundation ready — `python -m src.eval --help` works; production conversion tests still pass

---

## Phase 3: User Story 1 - Collect a Complete Eval Run (Priority: P1) 🎯 MVP

**Goal**: Operator runs collection against the golden set. Every case (including failures) is saved in a durable run JSON with inputs, settings, attempts, raw outputs, validation, timing, usage, and automatic scores. One failure does not abort the run.

**Independent Test**: Run `python -m src.eval collect --model sonet` against two fixture cases (one that fails conversion via mock/stub). Open `evals/runs/<runId>/run.json` and confirm both case records exist, the failure has `error`, and the run has `configuration` plus `aggregates`. Interrupt mid-run and confirm completed cases remain with `status: incomplete`.

**Note**: Collection records automatic scores by calling `src/eval/scorer.py`. Implement User Story 2 scorers before T016 if working sequentially.

### Tests for User Story 1

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [x] T011 [P] [US1] Unit tests for case loading, run-id uniqueness, and incremental `run.json` rewrite in `tests/unit/test_eval_store.py`
- [x] T012 [P] [US1] Unit tests for collector continuing after a failed case and marking incomplete on interrupt, using a stubbed `convert_recipe_traced`, in `tests/unit/test_eval_collector.py`

### Implementation for User Story 1

- [x] T013 [US1] Implement per-case collection (prefer `sourceText` over URL fetch, snapshot input, copy attempts from trace, map success/failure) in `src/eval/collector.py`
- [x] T014 [US1] Rewrite `run.json` after every case with `status: running` and recompute aggregates in `src/eval/collector.py` using `src/eval/store.py` and `src/eval/aggregates.py`
- [x] T015 [US1] Handle SIGINT/KeyboardInterrupt: persist recorded cases, set `status: incomplete`, set `completedAt` in `src/eval/collector.py`
- [x] T016 [US1] Call `score_recipe` for each case (skip reasons `no_produced_recipe` / `no_expected_recipe`) in `src/eval/collector.py`
- [x] T017 [US1] Wire `collect --model haiku|sonet` (empty dataset error, new run directory every time) in `src/eval/cli.py`
- [x] T018 [US1] Add a sample eval case `evals/cases/pasta.json` (or `tests/fixtures/eval/pasta.json` copied into cases for local runs) matching `specs/006-eval-harness/contracts/eval-case.schema.json`

**Checkpoint**: Collection produces a complete (or incomplete) run JSON without the production API. Existing `tests/unit/test_converter.py` still pass.

---

## Phase 4: User Story 2 - Automatic Quality Scores Without Exact Match (Priority: P1)

**Goal**: Field-level scores vs the expected recipe: structural validity, ingredient overlap, missing/extra ingredients, amount accuracy, step-count delta, dependency-graph Jaccard, duration similarity. Exact full-object equality is not used.

**Independent Test**: `pytest tests/unit/test_eval_scorer.py` — missing ingredient lowers F1 and appears in `missingIngredients`; amount within 10% does not fail the pair; shuffled step indices with the same dependency titles keep high Jaccard; structurally invalid JSON still records content scores.

### Tests for User Story 2

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [x] T019 [P] [US2] Scorer fixtures (matched ingredients, missing/extra, amount within/outside tolerance, Piece exact, unit mismatch) in `tests/fixtures/eval/`
- [x] T020 [P] [US2] Unit tests for all scoring acceptance scenarios and skip reasons in `tests/unit/test_eval_scorer.py`
- [x] T021 [P] [US2] Unit tests for aggregate means omitting nulls (not treating skip as 0) in `tests/unit/test_eval_aggregates.py`

### Implementation for User Story 2

- [x] T022 [US2] Implement name normalization and greedy 1:1 ingredient matching (precision, recall, F1, missing, extra) in `src/eval/scorer.py`
- [x] T023 [US2] Implement amount MAE / relative error (Piece exact, Gram/Liter 10% default, unit mismatch excluded from MAE) in `src/eval/scorer.py`
- [x] T024 [US2] Implement step-count deltas and dependency Jaccard on `title#n` labeled edges (not raw index lists) in `src/eval/scorer.py`
- [x] T025 [US2] Implement ISO-8601 duration parse, relative error, and duration similarity (50% default band) in `src/eval/scorer.py`
- [x] T026 [US2] Implement structural validity via existing `validate_json_schema`, `validate_indices`, `validate_tree_structure` in `src/eval/scorer.py`; still compute content scores when structure fails
- [x] T027 [US2] Implement `score_recipe(produced, expected) -> AutomaticScores` with closed skip reasons in `src/eval/scorer.py`

**Checkpoint**: Scorer is independently testable with fixtures. Collection (US1) records real scores instead of stubs.

---

## Phase 5: User Story 3 - Review a Run in JSON and HTML, Grade Results (Priority: P2)

**Goal**: Open a saved run as JSON and as HTML. Recipes render through the operator’s command. Human grades 1–5 plus comment persist on `run.json` and survive reopen.

**Independent Test**: With a saved run (no Claude): `python -m src.eval report <runId>` prints aggregates; `python -m src.eval review <runId>` serves HTML; POST a grade; reopen JSON/HTML and see the same grade. Missing renderer still shows scores and the grade form.

### Tests for User Story 3

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [x] T028 [P] [US3] Unit tests for grade validation (1–5), last-write-wins, and failed-case grading in `tests/unit/test_eval_grades.py`
- [x] T029 [P] [US3] Unit tests for renderer timeout/non-zero exit leaving the report usable in `tests/unit/test_eval_renderer.py`

### Implementation for User Story 3

- [x] T030 [US3] Implement `report` subcommand: print run path, status, and aggregates; JSON remains `evals/runs/<runId>/run.json` in `src/eval/cli.py`
- [x] T031 [US3] Invoke `rendererCommand` with recipe JSON on stdin and capture stdout (timeout from config) in `src/eval/renderer.py`
- [x] T032 [US3] Generate HTML report (source context, scores, errors, produced/expected renderings or render error, grade form) in `src/eval/report_html.py`
- [x] T033 [US3] Implement stdlib localhost review server: `GET /`, `GET /run.json`, `POST /grades` per `specs/006-eval-harness/contracts/openapi.yaml` in `src/eval/review_server.py`
- [x] T034 [US3] Persist `HumanGrade` (`score`, `comment`, `gradedAt`) onto the case and refresh aggregates in `src/eval/store.py`
- [x] T035 [US3] Wire `review <runId> [--port 8765]` in `src/eval/cli.py`

**Checkpoint**: Human review and grading work entirely from a saved run JSON.

---

## Phase 6: User Story 4 - Compare Runs in Terminal and HTML (Priority: P2)

**Goal**: Compare two or more saved runs. Terminal and HTML show the same overlap-only aggregates and deltas. Unmatched case IDs are listed. One run prints that comparison needs two runs and still shows a single-run summary.

**Independent Test**: Two fixture `run.json` files sharing a subset of `caseId`s. `python -m src.eval compare A B` prints overlap averages and unmatched lists. `--html` (or review `/compare`) shows the same numbers. A third run with a disjoint set lists all cases unmatched and does not mix averages.

### Tests for User Story 4

> **NOTE: Write these tests FIRST, ensure they FAIL before implementation**

- [x] T036 [P] [US4] Unit tests for overlap intersection, unmatched listing, overlap-only aggregates, and pairwise deltas vs the first run in `tests/unit/test_eval_compare.py`

### Implementation for User Story 4

- [x] T037 [US4] Implement comparison object (`runIds`, `overlapCaseIds`, `unmatchedByRun`, `perRun`, `deltas`) in `src/eval/compare.py`
- [x] T038 [US4] Print terminal comparison table (validity, ingredient F1, amount MAE, dependency Jaccard, duration, cost, retries, human grade) in `src/eval/compare.py`
- [x] T039 [US4] Generate HTML comparison from the same comparison object in `src/eval/report_html.py`
- [x] T040 [US4] Wire `compare <runId> <runId> [... ] [--html]` and fewer-than-two-runs message plus `report` fallback in `src/eval/cli.py`
- [x] T041 [US4] Add `GET /compare` and `GET /compare.json` on the review server in `src/eval/review_server.py`

**Checkpoint**: Operator can tell whether quality, cost, and duration changed without opening individual cases.

---

## Phase 7: Polish & Cross-Cutting Concerns

**Purpose**: Docs, git hygiene, and regression against production conversion

- [x] T042 [P] Add a short “Eval harness” section pointing at `specs/006-eval-harness/quickstart.md` in `README.md`
- [x] T043 Confirm `convert_recipe()` behavior is unchanged (existing unit tests in `tests/unit/test_converter.py` and `tests/unit/test_claude_client.py` still pass)
- [x] T044 [P] Add `.gitkeep` or README stub under `evals/cases/` so the empty cases dir is documented
- [x] T045 Run `black .` and `flake8 .` on `src/eval/` and touched production files
- [x] T046 Walk through `specs/006-eval-harness/quickstart.md` (collect may be mocked; report/review/compare against fixture runs)

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (Phase 1)**: No dependencies — start immediately
- **Foundational (Phase 2)**: Depends on Setup — BLOCKS all user stories
- **User Story 2 (Phase 4)**: Depends on Foundational only — no Claude, no collection required
- **User Story 1 (Phase 3)**: Depends on Foundational; **T016 needs US2 `score_recipe`** — implement T022–T027 before T016 if sequential
- **User Story 3 (Phase 5)**: Depends on a saved `run.json` shape from US1 (fixture runs suffice)
- **User Story 4 (Phase 6)**: Depends on run JSON + aggregates; fixture runs suffice
- **Polish (Phase 7)**: After the stories you intend to ship

### User Story Dependencies

- **User Story 2 (P1)**: Independent after Foundational — fixture-only
- **User Story 1 (P1) 🎯 MVP**: Independent as a CLI once scorers exist; uses traced converter
- **User Story 3 (P2)**: Independent given any valid `run.json` (does not re-run conversion)
- **User Story 4 (P2)**: Independent given two `run.json` files

### Within Each User Story

- Tests (where listed) FIRST and failing before implementation
- Models/store (Phase 2) before collector/scorer
- Scorer before collector score wiring (T016)
- Report HTML before review server
- Comparison core before CLI and `/compare`

### Parallel Opportunities

- T003 and T004 in Setup
- T019–T021 US2 tests together
- T022 and T023 US2 amount vs ingredient matching (same file — do not parallel if one implementer; split only if careful)
- T028 and T029 US3 tests together
- T042 and T044 in Polish

---

## Parallel Example: User Story 2

```bash
# Tests together:
Task: "Scorer fixtures in tests/fixtures/eval/"
Task: "Unit tests for scoring acceptance in tests/unit/test_eval_scorer.py"
Task: "Unit tests for aggregates in tests/unit/test_eval_aggregates.py"

# After tests fail, implementation (same module — sequential for one implementer):
Task: "Ingredient matching in src/eval/scorer.py"
Task: "Amount accuracy in src/eval/scorer.py"
Task: "Graph Jaccard and durations in src/eval/scorer.py"
Task: "score_recipe() in src/eval/scorer.py"
```

---

## Parallel Example: User Story 3

```bash
Task: "Grade persistence tests in tests/unit/test_eval_grades.py"
Task: "Renderer failure tests in tests/unit/test_eval_renderer.py"
```

---

## Implementation Strategy

### MVP First (User Story 2 then User Story 1)

1. Complete Phase 1: Setup
2. Complete Phase 2: Foundational
3. Complete Phase 4: User Story 2 (scorer + unit tests) — no API spend
4. Complete Phase 3: User Story 1 (collect writes scored runs)
5. **STOP and VALIDATE**: Inspect one `run.json`; confirm failed cases and incremental save
6. Then US3 (HTML + grades) and US4 (compare)

### Incremental Delivery

1. Setup + Foundational → CLI help works, production tests still green
2. US2 → `pytest tests/unit/test_eval_scorer.py` green
3. US1 → `python -m src.eval collect` writes runs (MVP)
4. US3 → review and grade without re-running Claude
5. US4 → terminal/HTML comparison
6. Polish → quickstart walkthrough

### Parallel Team Strategy

With two people after Foundational:

1. A: US2 scorer + tests
2. B: US1 collector with a temporary skipped-score stub, then T016 when scorer lands
3. After US1: A on US4 compare, B on US3 review/grades

---

## Task Summary

**Total Tasks**: 46

**Breakdown by Phase**:
- Phase 1 (Setup): 4
- Phase 2 (Foundational): 6
- Phase 3 (User Story 1): 8 (2 tests + 6 implementation)
- Phase 4 (User Story 2): 9 (3 tests + 6 implementation)
- Phase 5 (User Story 3): 8 (2 tests + 6 implementation)
- Phase 6 (User Story 4): 6 (1 test + 5 implementation)
- Phase 7 (Polish): 5

**Breakdown by User Story**:
- User Story 1: 8 tasks
- User Story 2: 9 tasks
- User Story 3: 8 tasks
- User Story 4: 6 tasks

**Parallel Opportunities**:
- Setup: T003, T004
- US1 tests: T011, T012
- US2 tests: T019, T020, T021
- US3 tests: T028, T029
- Polish: T042, T044

**Independent Test Criteria**:
- **US1**: Collect two cases including one failure; run JSON has both records; interrupt keeps partial data
- **US2**: Fixture pytest — missing ingredient, amount tolerance, graph vs indices, structural fail still scores content
- **US3**: Report + review HTML; POST grade; reopen shows grade; renderer failure does not block grading
- **US4**: Compare two fixture runs; overlap-only averages; unmatched listed; one-run fallback message

**Suggested MVP Scope**: User Story 2 + User Story 1 — scored collection JSON. HTML review (US3) and comparison (US4) can wait.

---

## Notes

- [P] tasks = different files, no dependencies on incomplete work
- [Story] label maps the task to spec.md user stories
- Sequential implementers: finish US2 scorers before T016
- Do not change production conversion outcomes; only add `convert_recipe_traced` and `last_call_meta`
- Commit after each task or logical group (constitution: Commit Often)
- No live Claude required except a real `collect` smoke test
- Format: every task has checkbox, ID, optional [P]/[Story], description, and a file path
