# Feature Specification: Recipe Conversion Eval Harness

**Feature Branch**: `006-eval-harness`  
**Created**: 2026-09-01  
**Status**: Draft  
**Input**: User description: "I want the custom scorer you suggested. There will need to be two parts. First data collection and second report creation. For data collection everything that might be interesting at some point should be recorded. I will provide a tool which renders recipe for human review into any format that fits best. reports should be saved as json and I should be able to see the report in html. Human review can happen here. Human can grade results and result should be saved. Also an overview comparison of collected data for each run should be available via terminal and html"

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Collect a Complete Eval Run (Priority: P1)

An operator wants to test a conversion configuration (model, prompt, and related settings) against a set of known recipes. They start a collection run. For every recipe in the set, the system runs the existing conversion process and records a complete case record: inputs, settings, timing, usage/cost, each conversion attempt, raw outputs, validation outcomes, final recipe or failure, and automatic quality scores against the expected recipe. One failed recipe must not discard the rest of the run.

**Why this priority**: Without a complete, durable run record, scoring, human review, and comparison cannot happen. Collection is the foundation of the feature.

**Independent Test**: Can be fully tested by running collection against a small set of recipes (including at least one that fails conversion) and inspecting the saved run record for every case, including the failure.

**Acceptance Scenarios**:

1. **Given** a dataset of recipes with expected structured output and a chosen conversion configuration, **When** the operator starts a collection run, **Then** every recipe produces a case record that includes input, settings, attempts, final result or error, timing, usage/cost, and automatic scores
2. **Given** conversion fails for one recipe in the set, **When** collection continues, **Then** the failed recipe is recorded with the error and remaining recipes are still processed and recorded
3. **Given** collection finishes, **When** the operator inspects the saved run, **Then** the run is identified (when it ran and which settings were used) and can be used later for reports and comparison without re-running conversion
4. **Given** a recipe has no expected output, **When** collection runs that case, **Then** conversion data is still recorded and automatic scores that require a golden recipe are omitted with an explicit reason

---

### User Story 2 - Automatic Quality Scores Without Exact Match (Priority: P1)

The operator needs to know whether quality changed when they swap models or prompts. Exact structured-recipe equality is not the signal. After collection, each case that produced a recipe is scored against the expected recipe using field-level checks with tolerance: structural validity, ingredient overlap, amount accuracy, missing and extra ingredients, step-count difference, step-dependency similarity, and duration similarity.

**Why this priority**: This is the custom scorer the operator asked for. It turns 15 non-identical outputs into a comparable quality signal.

**Independent Test**: Can be fully tested by scoring a produced recipe against a known expected recipe and verifying that a structurally valid but incomplete recipe gets a lower ingredient score, and that equivalent recipes with different wording or step index numbering do not fail solely because the full objects differ.

**Acceptance Scenarios**:

1. **Given** a produced recipe and an expected recipe that contain the same ingredients with slightly different names or amounts within tolerance, **When** automatic scoring runs, **Then** ingredient overlap is high and amount error stays within the documented tolerance instead of a full-object mismatch
2. **Given** a produced recipe that is structurally valid but missing an expected ingredient and adding an unexpected one, **When** automatic scoring runs, **Then** the report lists the missing and extra ingredients and the ingredient overlap score drops
3. **Given** two recipes whose step dependency relationships match but whose step index numbers differ, **When** automatic scoring compares dependency structure, **Then** similarity is based on the dependency graph, not raw index lists
4. **Given** a produced recipe that fails structural validation, **When** automatic scoring runs, **Then** structural validity is recorded as failed with the validation errors, and content scores that can still be computed are still recorded

---

### User Story 3 - Review a Run in JSON and HTML, Grade Results (Priority: P2)

The operator opens a completed run to inspect it. The run is saved as JSON. The same run is also viewable as an HTML report. In the HTML report, each converted recipe is shown using a recipe rendering tool the operator provides (the harness does not invent its own recipe layout). The operator can assign a grade and optional comment to each case. Those grades are saved with the run and still present when the report is opened again.

**Why this priority**: Automatic scores miss cookability and “does this feel right.” Human review is how the operator trusts a model or prompt change. It depends on a collected run, so it follows collection.

**Independent Test**: Can be fully tested on a previously saved run without re-running conversion: open JSON, open HTML, confirm the provided renderer is used for recipe display, submit a grade, reopen, and confirm the grade is still there.

**Acceptance Scenarios**:

1. **Given** a completed run, **When** the operator asks for the machine-readable report, **Then** the full run (settings, per-case records, automatic scores, and any human grades) is available as JSON
2. **Given** a completed run and a working recipe rendering tool, **When** the operator opens the HTML report, **Then** they can review each case’s source context, produced recipe (rendered by the provided tool), expected recipe (also rendered when present), automatic scores, and errors
3. **Given** the HTML report for a case, **When** the operator submits a grade and optional comment, **Then** the grade is saved with that case in the run and is visible the next time JSON or HTML is opened
4. **Given** a case that already has a human grade, **When** the operator submits a new grade, **Then** the new grade replaces the previous one and the update is saved
5. **Given** the recipe rendering tool is missing or fails for a case, **When** the HTML report is opened, **Then** the case is still reviewable with a clear rendering error and the rest of the report remains usable

---

### User Story 4 - Compare Runs in Terminal and HTML (Priority: P2)

The operator has two or more collected runs (for example current production settings vs a new model). They want an overview comparison of collected data without opening every case. The comparison is available in the terminal and as HTML, showing aggregate metrics per run and the differences between runs.

**Why this priority**: This is how the operator decides whether quality actually changed. It is valuable only after at least two runs exist.

**Independent Test**: Can be fully tested with two saved runs that share overlapping cases: produce the terminal overview and the HTML overview and verify both show the same aggregate metrics and deltas.

**Acceptance Scenarios**:

1. **Given** two or more saved runs, **When** the operator requests a comparison, **Then** an overview is shown in the terminal summarizing each run’s aggregate collected data (validity rate, automatic score averages, cost, duration, retry rate, human-grade averages when present) and the differences between runs
2. **Given** the same runs, **When** the operator opens the HTML comparison, **Then** the same overview is available in HTML, including per-run totals and deltas
3. **Given** two runs that do not contain exactly the same recipes, **When** comparison runs, **Then** aggregates are computed on the overlapping cases, and cases present in only one run are listed as unmatched rather than silently mixed into the averages
4. **Given** a single run, **When** the operator requests comparison, **Then** they are told that at least two runs are required, and a single-run summary of that run’s aggregates is still available

---

### Edge Cases

- Collection is interrupted before all recipes finish: already-completed cases remain saved; the run is marked incomplete; later reporting still works on the partial data
- A recipe in the dataset cannot be converted (bad source, conversion error, timeout): the case is recorded as a failure with the error; it does not stop the run
- Expected output is missing or itself invalid: conversion data is still recorded; scores that need a golden recipe are skipped with a reason
- Produced recipe is valid JSON but fails business rules (invalid step tree, bad indices, illegal units): structural failure is recorded and remaining content scores still run where possible
- Recipe rendering tool is not provided, crashes, or returns empty output: HTML review still opens; that case shows a rendering failure; grading remains possible
- Operator grades a failed conversion (no produced recipe): grade and comment are still allowed and saved
- Re-running collection with the same settings: a new run is created; previous runs and their human grades are not overwritten
- Comparison includes runs with different conversion settings: allowed; settings are shown so the operator can see what changed
- Comparison includes a run with no successful conversions: aggregates that cannot be computed are shown as unavailable, not as zero
- Human grade is submitted twice for the same case: the latest grade wins
- Dataset is empty: collection refuses to start with a clear explanation

## Requirements *(mandatory)*

### Functional Requirements

**Collection**

- **FR-001**: Operators MUST be able to start a collection run against a local dataset of eval cases. Each case includes a recipe source (URL and/or source text), conversion parameters needed by the existing converter (at least language), and optionally an expected structured recipe
- **FR-002**: Collection MUST process every case in the dataset using the existing recipe conversion process and the conversion configuration chosen for that run (model, prompt, and related settings)
- **FR-003**: Collection MUST record a complete case record for every case, including successes and failures. A failure in one case MUST NOT discard other cases or prevent the run from finishing
- **FR-004**: Each case record MUST include everything that could later explain quality, cost, or behavior, at least: case identity, source input, extracted source text when available, full conversion settings, start and end time, duration, usage/cost when the conversion process exposes it, every conversion attempt (raw output, validation errors, retry reason), final structured recipe or failure details, and automatic scores
- **FR-005**: Each run MUST be saved as a durable JSON artifact with run identity (when it ran, configuration used, completeness status) and all case records, so reports and comparison do not require re-running conversion
- **FR-006**: If collection is interrupted, already-recorded cases MUST remain in the saved run and the run MUST be marked incomplete

**Automatic scoring**

- **FR-007**: Automatic scoring MUST NOT require exact equality of the full produced recipe and the expected recipe
- **FR-008**: For each case with a produced recipe and an expected recipe, the system MUST record: structural validity (schema and business rules, with error details on failure); ingredient-name overlap after normalization (precision, recall, and combined overlap); missing ingredients; extra ingredients; amount accuracy for matched ingredients (same unit, numeric difference with documented tolerance); step-count difference; step-dependency similarity based on the dependency graph rather than raw index lists; and duration similarity with documented tolerance
- **FR-009**: Structural validity MUST reuse the same validation rules the converter already applies to production output (schema, step tree, index bounds, and related business rules)
- **FR-010**: When an expected recipe is missing, or a produced recipe is missing, the system MUST still save the case and MUST record which scores were skipped and why
- **FR-011**: Each run MUST include aggregate automatic metrics: validity rate, mean ingredient overlap, mean amount error, mean step-count difference, mean dependency similarity, mean duration similarity, mean duration, total usage/cost, and retry rate — computed only over cases where the underlying values exist

**Reports and human review**

- **FR-012**: Operators MUST be able to produce a JSON report of a saved run that contains the full run record, automatic scores, aggregates, and any human grades
- **FR-013**: Operators MUST be able to open an HTML report of a saved run that presents each case for human review: source context, automatic scores, errors, human grade if present, and both the produced and expected recipes
- **FR-014**: Recipe display in the HTML report MUST use a recipe rendering tool supplied by the operator. The harness MUST pass the structured recipe to that tool and MUST accept whatever output format the tool returns. The harness MUST NOT require a single built-in recipe layout
- **FR-015**: If the rendering tool is missing or fails for a case, the HTML report MUST still load, MUST show a clear rendering error for that case, and MUST leave grading and the rest of the report available
- **FR-016**: Operators MUST be able to assign a human grade and optional comment to a case from the HTML report. Grades MUST be saved with the run (not only shown on screen) and MUST appear again when JSON or HTML is reopened
- **FR-017**: Operators MUST be able to replace an existing human grade; the latest saved grade is the one that counts
- **FR-018**: Human grading MUST be allowed for failed conversions as well as successful ones

**Comparison**

- **FR-019**: Operators MUST be able to compare two or more saved runs and see an overview of collected aggregates and the differences between runs
- **FR-020**: The comparison overview MUST be available in the terminal and as HTML, and both views MUST show the same metrics
- **FR-021**: Comparison MUST include at least: validity rate, automatic score averages from FR-011, total usage/cost, mean duration, retry rate, and mean human grade when any grades exist
- **FR-022**: When compared runs do not share the exact same cases, aggregates MUST be based on overlapping cases, and unmatched cases MUST be listed rather than silently included
- **FR-023**: Requesting a comparison with fewer than two runs MUST explain that two runs are required and MUST still allow a single-run aggregate summary

### Key Entities *(include if feature involves data)*

- **Eval Case**: One recipe used for evaluation. Includes identity, source (URL and/or text), conversion parameters (such as language), and an optional expected structured recipe (the “golden” output).
- **Eval Run**: One execution of collection against the dataset with a specific conversion configuration. Includes when it ran, the configuration, completeness status, case records, automatic aggregates, and human grades.
- **Case Record**: Everything captured for one eval case inside a run: inputs, settings, attempts, raw outputs, validation results, final recipe or failure, timing, usage/cost, automatic scores, and optional human grade.
- **Conversion Attempt**: A single try inside a case, including raw output, validation errors, and why a retry happened when one did.
- **Automatic Scores**: Field-level quality measures vs the expected recipe (structural validity, ingredient overlap, amount error, missing/extra ingredients, step-count difference, dependency similarity, duration similarity). Not a full-object equality check.
- **Human Grade**: Operator-assigned quality judgment for a case (numeric grade plus optional comment), stored with the run.
- **Run Comparison**: An overview of two or more runs showing per-run aggregates and deltas, preferably on overlapping cases.
- **Recipe Renderer**: An operator-supplied tool that turns a structured recipe into a human-readable rendering for the HTML report. Output format is chosen by that tool.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: After a collection run over the operator’s eval set (about 15 recipes), every recipe has a saved case record, including recipes that failed conversion, with no manual copying of outputs
- **SC-002**: A completed run can be reopened as JSON and as HTML without running conversion again, and both views contain the same cases, scores, and grades
- **SC-003**: An operator can review one converted recipe in the HTML report, including a rendering produced by their own recipe tool, in under 30 seconds per case
- **SC-004**: An operator can assign a grade to a case from the HTML report and, after closing and reopening the report, still see that grade 100% of the time
- **SC-005**: Automatic scoring flags a missing expected ingredient as missing 100% of the time in a controlled fixture, and does not treat two equivalent recipes as a total failure solely because the full objects differ
- **SC-006**: An operator can compare two saved runs in the terminal and in HTML and identify, within one minute, whether validity rate, ingredient overlap, cost, and duration got better or worse
- **SC-007**: If one recipe fails during a 15-recipe run, the other 14 records are still saved; the operator does not lose the run
- **SC-008**: Comparison of two runs that share only a subset of recipes reports aggregates for the shared subset and lists unmatched recipes, rather than mixing different sets into one average

## Assumptions

- This is a local operator workflow for judging conversion quality. It is not a public API and is not part of the production conversion endpoint
- The operator already has a small golden set (about 15 recipes) with source material and expected structured output
- Collection uses the same conversion process that production uses, so scores reflect real behavior
- Exact full-recipe equality is not a useful pass/fail signal; field-level scores with tolerance are
- Default amount tolerance is 10% relative difference (or exact match for countable “piece” amounts). Default duration tolerance is 50% relative difference. These defaults can be documented and later adjusted
- Ingredient-name comparison uses simple normalization (case-folding and trivial punctuation/whitespace cleanup) rather than a large synonym dictionary in the first version
- Human grades use a 1–5 scale plus an optional free-text comment
- JSON is the source of truth for a run; HTML is a view of that data (plus a way to write grades back)
- HTML reports are opened in a browser by the operator; no hosted multi-user service is required
- The operator will supply the recipe rendering tool; the harness only needs a way to invoke it and embed its output in the review report
- Usage/cost is recorded when the conversion process exposes it; if it does not, the case records that usage was unavailable rather than inventing a number
- Re-running collection always creates a new run; historical runs and their human grades stay as they were

## Dependencies

- Existing recipe conversion process (source extraction, model call, validation, retries)
- Existing recipe validation rules (schema and business rules)
- Operator-provided eval dataset (sources + expected structured recipes)
- Operator-provided recipe rendering tool for HTML review

## Out of Scope

- Using exact full-recipe equality as the primary quality check
- A hosted evaluation platform, shared team workspace, or production traffic monitoring
- Automatic model-as-judge scoring (a second model rating the output)
- Building a first-party visual recipe layout; display uses the operator’s renderer
- Changing production conversion behavior, prompts, or model selection as part of this feature
- Dataset authoring UI for creating the 15 golden recipes (the dataset is an input)
- Statistical significance tests or automatic pass/fail merge gates
- Parallel large-scale benchmarking beyond the operator’s small golden set
