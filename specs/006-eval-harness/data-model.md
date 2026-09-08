# Data Model: Recipe Conversion Eval Harness

**Date**: 2026-09-01  
**Feature**: Recipe Conversion Eval Harness

## Overview

The harness persists two kinds of documents: **eval cases** (the golden dataset) and **eval runs** (one collection execution). Automatic scores and human grades live on the run, not on the case file. JSON on disk is the source of truth.

## Entities

### EvalCase

One recipe in the operator’s dataset. File: `evals/cases/<caseId>.json`.

| Field | Type | Required | Description |
| ----- | ---- | -------- | ----------- |
| `caseId` | string | yes | Stable identity; must match filename stem |
| `url` | string (URI) | no* | Source URL for extraction |
| `sourceText` | string | no* | Pre-extracted recipe text; if present, collection skips URL fetch |
| `language` | string | yes | ISO 639-1, same as conversion requests |
| `expectedRecipe` | object / null | no | Golden structured recipe (same shape as production `Recipe`) |
| `notes` | string | no | Operator notes, not sent to the model |

\* At least one of `url` or `sourceText` is required.

**Validation**:
- `caseId` non-empty, `[A-Za-z0-9._-]+`
- `language` matches `^[a-z]{2}$`
- Empty dataset (zero case files) → collection refuses to start
- Invalid `expectedRecipe` does not block collection; content scores that need a golden are skipped

**Relationships**: Referenced by `CaseRecord.caseId` inside runs.

---

### EvalConfig

File: `evals/config.json` (optional; defaults apply if missing).

| Field | Type | Default | Description |
| ----- | ---- | ------- | ----------- |
| `rendererCommand` | string[] / null | null | Argv for recipe renderer |
| `rendererTimeoutSeconds` | number | 10 | Renderer kill timeout |
| `amountRelativeTolerance` | number | 0.10 | Gram/Liter relative tolerance |
| `durationRelativeTolerance` | number | 0.50 | Duration “similar” band |
| `modelPricesUsdPerMTok` | object | {} | Optional `{ "haiku": { "input": n, "output": n }, ... }` |

---

### EvalRun

One collection. File: `evals/runs/<runId>/run.json`.

| Field | Type | Required | Description |
| ----- | ---- | -------- | ----------- |
| `runId` | string | yes | Directory name; unique |
| `status` | enum | yes | `running` \| `incomplete` \| `complete` |
| `createdAt` | datetime | yes | UTC start |
| `completedAt` | datetime / null | no | Set when status becomes `complete` or `incomplete` |
| `configuration` | RunConfiguration | yes | Settings used for every case |
| `cases` | CaseRecord[] | yes | One record per attempted case, in dataset order |
| `aggregates` | RunAggregates | yes | Recomputed after each case write and after a grade |

**Run ID format**: `YYYYMMDDTHHMMSSZ-<model>` (UTC). If the directory exists, append `-2`, `-3`, …

**State transitions**:

```text
(create dir, write empty run) → running
running + SIGINT / crash after ≥1 case → incomplete
running + all cases processed → complete
complete/incomplete + grade POST → same status (aggregates refresh)
```

Re-collection always creates a **new** run. Historical grades stay on the old run.

---

### RunConfiguration

| Field | Type | Description |
| ----- | ---- | ----------- |
| `model` | string | User-facing model (`haiku` / `sonet`) |
| `apiModel` | string | Anthropic model id actually used |
| `promptText` | string / null | User-message prompt template used for the run. Null means the production default in `ClaudeClient` |
| `systemPrompt` | string / null | System message used for the run. Null means no system message (production default) |
| `promptFile` | string / null | Path of the template file when an override was loaded |
| `temperature` | number | Value passed to the API |
| `maxTokens` | integer | Value passed to the API |
| `amountRelativeTolerance` | number | Copied from config at run start |
| `durationRelativeTolerance` | number | Copied from config at run start |
| `gitCommit` | string / null | `git rev-parse HEAD` when available |
| `harnessVersion` | string | Constant for this feature (e.g. `1`) |

---

### CaseRecord

Everything captured for one eval case inside a run.

| Field | Type | Description |
| ----- | ---- | ----------- |
| `caseId` | string | Links to EvalCase |
| `status` | enum | `success` \| `failed` |
| `startedAt` / `endedAt` | datetime | Wall clock |
| `durationMs` | integer | End − start |
| `input` | CaseInputSnapshot | Copy of url, language, whether sourceText was used, extracted text, image URLs |
| `attempts` | ConversionAttempt[] | Empty if extraction failed before any model call |
| `producedRecipe` | object / null | Final structured recipe |
| `error` | object / null | Structured error (`code`, `message`, `details`) when `status=failed` |
| `scores` | AutomaticScores | Always present; metrics may be skipped |
| `humanGrade` | HumanGrade / null | Latest grade |

**Rules**:
- Extraction failure → `status=failed`, no attempts, scores skipped with reason `no_produced_recipe`
- Model/validation exhaustion → `status=failed`, attempts recorded, `producedRecipe` null unless a last invalid JSON is useful (store last parsed object under the last attempt, not as produced)
- `producedRecipe` is set only when production validation would accept it (same rules as `convert_recipe` success)

---

### CaseInputSnapshot

| Field | Type | Description |
| ----- | ---- | ----------- |
| `url` | string / null | |
| `language` | string | |
| `usedProvidedSourceText` | boolean | |
| `extractedText` | string / null | Text actually sent (provided or fetched) |
| `imageUrls` | string[] | |

---

### ConversionAttempt

| Field | Type | Description |
| ----- | ---- | ----------- |
| `attemptNumber` | integer | 1-based |
| `startedAt` / `durationMs` | datetime / integer | |
| `rawResponse` | string | Full model text |
| `parsedRecipe` | object / null | JSON if parse succeeded |
| `validationErrors` | object[] | `{ type, message, details }` |
| `retryReason` | string / null | Null on success or last attempt with no further retry |
| `usage` | TokenUsage | |

---

### TokenUsage

| Field | Type | Description |
| ----- | ---- | ----------- |
| `inputTokens` | integer / null | |
| `outputTokens` | integer / null | |
| `usageUnavailable` | boolean | True if SDK did not expose usage |
| `estimatedCostUsd` | number / null | Null if no price table entry |

---

### AutomaticScores

| Field | Type | Description |
| ----- | ---- | ----------- |
| `structuralValidity` | `{ passed: boolean \| null, errors: object[], skippedReason?: string }` | |
| `ingredientPrecision` | Metric | |
| `ingredientRecall` | Metric | |
| `ingredientF1` | Metric | |
| `missingIngredients` | `{ value: string[] \| null, skippedReason?: string }` | |
| `extraIngredients` | `{ value: string[] \| null, skippedReason?: string }` | |
| `amountMae` | Metric | Mean absolute error in matched same-unit amounts |
| `amountMeanRelativeError` | Metric | |
| `amountUnitMismatches` | Metric | Count |
| `stepCountDelta` | Metric | Produced − expected |
| `stepCountAbsDelta` | Metric | |
| `dependencyJaccard` | Metric | 0–1 |
| `preparationDurationRelativeError` | Metric | |
| `cookingDurationRelativeError` | Metric | |
| `durationSimilarity` | Metric | Mean of available `max(0, 1 - rel_error)` |

**Metric**: `{ "value": number | null, "skippedReason": string | null }`

**Skip reasons** (closed set): `no_produced_recipe`, `no_expected_recipe`, `unparseable_duration`, `no_matched_amounts`.

**Scoring rules** (also in research.md):
- No full-object equality
- Name match: casefold + strip + collapse whitespace + drop punctuation except spaces; greedy 1:1
- Piece amounts: exact (tolerance 0); Gram/Liter: relative 10% default
- Dependency Jaccard on `(prereq_label, step_label)` with `title#n` labels
- Structural checks reuse production validators

---

### HumanGrade

| Field | Type | Description |
| ----- | ---- | ----------- |
| `score` | integer | 1–5 inclusive |
| `comment` | string | May be empty |
| `gradedAt` | datetime | UTC, last write |

**Validation**: Score outside 1–5 rejected by review API. Failed cases may still be graded. Replacing a grade overwrites the object.

---

### RunAggregates

Computed only over values that exist (nulls omitted). Never coerce skip → 0.

| Field | Description |
| ----- | ----------- |
| `caseCount` | Cases in the run |
| `successCount` / `failedCount` | |
| `validityRate` | Structural pass / cases with a produced recipe |
| `meanIngredientF1` | |
| `meanAmountMae` | |
| `meanStepCountAbsDelta` | |
| `meanDependencyJaccard` | |
| `meanDurationSimilarity` | |
| `meanDurationMs` | |
| `totalInputTokens` / `totalOutputTokens` | Sum; ignore unavailable |
| `totalEstimatedCostUsd` | Sum of non-null attempt costs |
| `retryRate` | Cases with `len(attempts) > 1` / caseCount |
| `meanHumanGrade` | Null if no grades |
| `gradedCount` | |

Each mean field is `number | null` (null if no contributing cases).

---

### RunComparison

Not stored; derived when the operator compares run IDs.

| Field | Description |
| ----- | ----------- |
| `runIds` | Ordered as requested |
| `overlapCaseIds` | Intersection |
| `unmatchedByRun` | `{ runId: caseId[] }` |
| `perRun` | Aggregates **recomputed on overlap only** (plus each run’s full-run aggregates labeled as `fullRun`) |
| `deltas` | Pairwise vs first run: metric_new − metric_baseline for each overlap aggregate |

If overlap is empty, deltas are all null and unmatched lists explain why.

---

### RecipeRenderer (interface, not stored)

- Input: UTF-8 JSON recipe object on stdin
- Output: UTF-8 document on stdout (HTML fragment preferred)
- Exit 0 = success; non-zero or timeout = per-recipe render error
- Missing command = all recipes show render error; report still loads

## Validation Summary

| Entity | Rules |
| ------ | ----- |
| EvalCase | `caseId` matches file stem; language ISO 639-1; url and/or sourceText |
| EvalRun | Unique `runId`; status enum; incremental valid JSON after each case |
| AutomaticScores | No exact recipe equality; skipped metrics use reasons, not zeros |
| HumanGrade | Integer 1–5; last write wins |
| RunComparison | Overlap-only averages; list unmatched |

## Data Flow

1. Operator adds `evals/cases/*.json` and optional `evals/config.json`
2. `collect --model haiku` creates `evals/runs/<runId>/`, status `running`
3. For each case: extract or use `sourceText` → traced convert → score → append CaseRecord → rewrite `run.json`
4. Finish or interrupt updates `status` and `aggregates`
5. `report` prints JSON path / copies JSON; `review` serves HTML and writes grades into the same file
6. `compare runA runB` reads two files, computes overlap aggregates, prints terminal table and optional HTML
