"""Pydantic models for the local eval harness."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SkipReason = Literal[
    "no_produced_recipe",
    "no_expected_recipe",
    "unparseable_duration",
    "no_matched_amounts",
]

RunStatus = Literal["running", "incomplete", "complete"]
CaseStatus = Literal["success", "failed"]


class CamelModel(BaseModel):
    """Base model that accepts camelCase aliases and dumps them by default."""

    model_config = ConfigDict(populate_by_name=True, extra="ignore")


class Metric(CamelModel):
    """Numeric metric that may be skipped."""

    value: Optional[float] = None
    skipped_reason: Optional[SkipReason] = Field(None, alias="skippedReason")


class StringListMetric(CamelModel):
    """String-list metric that may be skipped."""

    value: Optional[List[str]] = None
    skipped_reason: Optional[SkipReason] = Field(None, alias="skippedReason")


class StructuralValidity(CamelModel):
    """Schema and business-rule validity."""

    passed: Optional[bool] = None
    errors: List[Dict[str, Any]] = Field(default_factory=list)
    skipped_reason: Optional[SkipReason] = Field(None, alias="skippedReason")


class AutomaticScores(CamelModel):
    """Field-level scores vs an expected recipe. Not full-object equality."""

    structural_validity: StructuralValidity = Field(
        default_factory=lambda: StructuralValidity(passed=None, errors=[]),
        alias="structuralValidity",
    )
    ingredient_precision: Metric = Field(default_factory=Metric, alias="ingredientPrecision")
    ingredient_recall: Metric = Field(default_factory=Metric, alias="ingredientRecall")
    ingredient_f1: Metric = Field(default_factory=Metric, alias="ingredientF1")
    missing_ingredients: StringListMetric = Field(
        default_factory=StringListMetric, alias="missingIngredients"
    )
    extra_ingredients: StringListMetric = Field(
        default_factory=StringListMetric, alias="extraIngredients"
    )
    amount_mae: Metric = Field(default_factory=Metric, alias="amountMae")
    amount_mean_relative_error: Metric = Field(
        default_factory=Metric, alias="amountMeanRelativeError"
    )
    amount_unit_mismatches: Metric = Field(default_factory=Metric, alias="amountUnitMismatches")
    step_count_delta: Metric = Field(default_factory=Metric, alias="stepCountDelta")
    step_count_abs_delta: Metric = Field(default_factory=Metric, alias="stepCountAbsDelta")
    dependency_jaccard: Metric = Field(default_factory=Metric, alias="dependencyJaccard")
    preparation_duration_relative_error: Metric = Field(
        default_factory=Metric, alias="preparationDurationRelativeError"
    )
    cooking_duration_relative_error: Metric = Field(
        default_factory=Metric, alias="cookingDurationRelativeError"
    )
    duration_similarity: Metric = Field(default_factory=Metric, alias="durationSimilarity")


class HumanGrade(CamelModel):
    """Operator-assigned 1-5 grade."""

    score: int
    comment: str = ""
    graded_at: datetime = Field(alias="gradedAt")

    @field_validator("score")
    @classmethod
    def score_range(cls, value: int) -> int:
        if value < 1 or value > 5:
            raise ValueError("score must be an integer from 1 to 5")
        return value


class TokenUsage(CamelModel):
    """Token usage for one conversion attempt."""

    input_tokens: Optional[int] = Field(None, alias="inputTokens")
    output_tokens: Optional[int] = Field(None, alias="outputTokens")
    usage_unavailable: bool = Field(False, alias="usageUnavailable")
    estimated_cost_usd: Optional[float] = Field(None, alias="estimatedCostUsd")


class ValidationErrorRecord(CamelModel):
    """Serialized validation error from a conversion attempt."""

    type: str
    message: str
    details: Optional[Dict[str, Any]] = None


class ConversionAttempt(CamelModel):
    """One LLM attempt inside a case."""

    attempt_number: int = Field(alias="attemptNumber")
    started_at: Optional[datetime] = Field(None, alias="startedAt")
    duration_ms: Optional[int] = Field(None, alias="durationMs")
    raw_response: str = Field("", alias="rawResponse")
    parsed_recipe: Optional[Dict[str, Any]] = Field(None, alias="parsedRecipe")
    validation_errors: List[ValidationErrorRecord] = Field(
        default_factory=list, alias="validationErrors"
    )
    retry_reason: Optional[str] = Field(None, alias="retryReason")
    usage: TokenUsage = Field(default_factory=TokenUsage)


class CaseInputSnapshot(CamelModel):
    """Inputs actually used for a case."""

    url: Optional[str] = None
    language: str
    used_provided_source_text: bool = Field(False, alias="usedProvidedSourceText")
    extracted_text: Optional[str] = Field(None, alias="extractedText")
    image_urls: List[str] = Field(default_factory=list, alias="imageUrls")


class ErrorPayload(CamelModel):
    """Structured conversion error."""

    code: str
    message: str
    details: Optional[Dict[str, Any]] = None


class CaseRecord(CamelModel):
    """Everything captured for one eval case in a run."""

    case_id: str = Field(alias="caseId")
    status: CaseStatus
    started_at: datetime = Field(alias="startedAt")
    ended_at: datetime = Field(alias="endedAt")
    duration_ms: int = Field(alias="durationMs")
    input: CaseInputSnapshot
    attempts: List[ConversionAttempt] = Field(default_factory=list)
    produced_recipe: Optional[Dict[str, Any]] = Field(None, alias="producedRecipe")
    error: Optional[ErrorPayload] = None
    scores: AutomaticScores = Field(default_factory=AutomaticScores)
    human_grade: Optional[HumanGrade] = Field(None, alias="humanGrade")


class RunConfiguration(CamelModel):
    """Settings used for an entire eval run."""

    model: str
    api_model: str = Field(alias="apiModel")
    prompt_text: Optional[str] = Field(None, alias="promptText")
    system_prompt: Optional[str] = Field(None, alias="systemPrompt")
    temperature: float = 1.0
    max_tokens: int = Field(20000, alias="maxTokens")
    amount_relative_tolerance: float = Field(0.1, alias="amountRelativeTolerance")
    duration_relative_tolerance: float = Field(0.5, alias="durationRelativeTolerance")
    git_commit: Optional[str] = Field(None, alias="gitCommit")
    harness_version: str = Field("1", alias="harnessVersion")
    prompt_file: Optional[str] = Field(None, alias="promptFile")


class RunAggregates(CamelModel):
    """Run-level aggregates. Null means no contributing values."""

    case_count: int = Field(0, alias="caseCount")
    success_count: int = Field(0, alias="successCount")
    failed_count: int = Field(0, alias="failedCount")
    validity_rate: Optional[float] = Field(None, alias="validityRate")
    mean_ingredient_f1: Optional[float] = Field(None, alias="meanIngredientF1")
    mean_amount_mae: Optional[float] = Field(None, alias="meanAmountMae")
    mean_step_count_abs_delta: Optional[float] = Field(None, alias="meanStepCountAbsDelta")
    mean_dependency_jaccard: Optional[float] = Field(None, alias="meanDependencyJaccard")
    mean_duration_similarity: Optional[float] = Field(None, alias="meanDurationSimilarity")
    mean_duration_ms: Optional[float] = Field(None, alias="meanDurationMs")
    total_input_tokens: Optional[int] = Field(None, alias="totalInputTokens")
    total_output_tokens: Optional[int] = Field(None, alias="totalOutputTokens")
    total_estimated_cost_usd: Optional[float] = Field(None, alias="totalEstimatedCostUsd")
    retry_rate: Optional[float] = Field(None, alias="retryRate")
    mean_human_grade: Optional[float] = Field(None, alias="meanHumanGrade")
    graded_count: int = Field(0, alias="gradedCount")


class EvalRun(CamelModel):
    """One collection execution. Source of truth on disk."""

    run_id: str = Field(alias="runId")
    status: RunStatus
    created_at: datetime = Field(alias="createdAt")
    completed_at: Optional[datetime] = Field(None, alias="completedAt")
    configuration: RunConfiguration
    cases: List[CaseRecord] = Field(default_factory=list)
    aggregates: RunAggregates = Field(default_factory=RunAggregates)


class EvalCase(CamelModel):
    """One golden dataset case."""

    case_id: str = Field(alias="caseId")
    url: Optional[str] = None
    source_text: Optional[str] = Field(None, alias="sourceText")
    language: str
    expected_recipe: Optional[Dict[str, Any]] = Field(None, alias="expectedRecipe")
    notes: Optional[str] = None

    @field_validator("case_id")
    @classmethod
    def case_id_pattern(cls, value: str) -> str:
        import re

        if not re.fullmatch(r"[A-Za-z0-9._-]+", value):
            raise ValueError("caseId must match [A-Za-z0-9._-]+")
        return value

    @field_validator("language")
    @classmethod
    def language_code(cls, value: str) -> str:
        import re

        if not re.fullmatch(r"[a-z]{2}", value):
            raise ValueError("language must be an ISO 639-1 code")
        return value

    @model_validator(mode="after")
    def require_source(self) -> "EvalCase":
        if not self.url and not self.source_text:
            raise ValueError("at least one of url or sourceText is required")
        return self


class EvalConfig(CamelModel):
    """Optional evals/config.json."""

    renderer_command: Optional[List[str]] = Field(None, alias="rendererCommand")
    renderer_timeout_seconds: float = Field(10, alias="rendererTimeoutSeconds")
    amount_relative_tolerance: float = Field(0.1, alias="amountRelativeTolerance")
    duration_relative_tolerance: float = Field(0.5, alias="durationRelativeTolerance")
    model_prices_usd_per_m_tok: Dict[str, Dict[str, float]] = Field(
        default_factory=dict, alias="modelPricesUsdPerMTok"
    )
    prompt_file: Optional[str] = Field(None, alias="promptFile")


def skipped_scores(reason: SkipReason) -> AutomaticScores:
    """Build an AutomaticScores object with every metric skipped."""
    metric = Metric(value=None, skipped_reason=reason)
    listed = StringListMetric(value=None, skipped_reason=reason)
    return AutomaticScores(
        structural_validity=StructuralValidity(passed=None, errors=[], skipped_reason=reason),
        ingredient_precision=metric,
        ingredient_recall=metric,
        ingredient_f1=metric,
        missing_ingredients=listed,
        extra_ingredients=listed,
        amount_mae=metric,
        amount_mean_relative_error=metric,
        amount_unit_mismatches=metric,
        step_count_delta=metric,
        step_count_abs_delta=metric,
        dependency_jaccard=metric,
        preparation_duration_relative_error=metric,
        cooking_duration_relative_error=metric,
        duration_similarity=metric,
    )
