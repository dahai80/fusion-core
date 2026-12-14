from __future__ import annotations

import logging
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TaskMeta(StrictModel):
    repo: str = Field(min_length=1)
    base_commit: str = Field(min_length=7)
    issue_ref: str = Field(min_length=1)
    task_type: Literal["bugfix", "feature", "test_gen", "contract_sync", "refactor"]
    spec_hash: str = Field(pattern=r"^sha256:[a-f0-9]{64}$")


class RuntimeMeta(StrictModel):
    harness_version: str
    model_id: str
    adapter_id: str | None = None
    canary_group: Literal["stable", "canary"]
    lease_id: str = Field(pattern=r"^ls_[A-Za-z0-9]+$")


class StepTokens(StrictModel):
    prompt: int = Field(ge=0)
    cached_prompt: int = Field(ge=0)
    completion: int = Field(ge=0)


class TraceStep(StrictModel):
    step_index: int = Field(ge=1)
    role: Literal["architect", "coder", "reviewer"]
    tool_name: str
    input_summary: str
    output_status: Literal["ok", "error", "timeout", "blocked_by_guard"]
    error_signature: str | None = None
    latency_ms: int = Field(ge=0)
    tokens: StepTokens


class TokenMetrics(StrictModel):
    total_prompt_tokens: int = Field(ge=0)
    total_cached_tokens: int = Field(ge=0)
    total_completion_tokens: int = Field(ge=0)
    cache_hit_ratio: float = Field(ge=0.0, le=1.0)
    wasted_tokens_on_retries: int = Field(ge=0)
    context_utilization_ratio: float = Field(ge=0.0, le=1.0)


class VerificationCheck(StrictModel):
    name: str
    passed: bool
    duration_ms: int = Field(ge=0)


class VerificationResult(StrictModel):
    ci_passed: bool
    first_pass_ci: bool
    retry_count: int = Field(ge=0)
    checks: list[VerificationCheck]
    final_diff_ref: str | None = None


class HumanFeedback(StrictModel):
    pr_status: Literal["merged", "closed", "pending"]
    human_touches: int = Field(ge=0)
    human_override_diff_ref: str | None = None
    rejection_reason: str | None = None


class TrainingEligibility(StrictModel):
    sft_ready: bool
    dpo_ready: bool
    quarantined: bool


class TraceRecord(StrictModel):
    schema_version: Literal["1.0.0"] = "1.0.0"
    trace_id: str = Field(pattern=r"^tr_[A-Za-z0-9]+$")
    space_id: str = Field(min_length=1)
    created_at: datetime
    task: TaskMeta
    runtime: RuntimeMeta
    steps: list[TraceStep]
    token_metrics: TokenMetrics
    verification: VerificationResult
    human_feedback: HumanFeedback
    training_eligibility: TrainingEligibility
