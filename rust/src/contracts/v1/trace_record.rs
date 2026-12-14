// TraceRecord v1 contract mirror (single source of truth: contracts/v1/trace_record.schema.json)
// Vendored verbatim from factory-research/docs/factory-archi.md by fusion-supervisor / fusion-cli.
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct TraceRecord {
    pub schema_version: String,
    pub trace_id: String,
    pub space_id: String,
    pub created_at: String,
    pub task: TaskMeta,
    pub runtime: RuntimeMeta,
    pub steps: Vec<TraceStep>,
    pub token_metrics: TokenMetrics,
    pub verification: VerificationResult,
    pub human_feedback: HumanFeedback,
    pub training_eligibility: TrainingEligibility,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum TaskType {
    Bugfix,
    Feature,
    TestGen,
    ContractSync,
    Refactor,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct TaskMeta {
    pub repo: String,
    pub base_commit: String,
    pub issue_ref: String,
    pub task_type: TaskType,
    pub spec_hash: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum CanaryGroup {
    Stable,
    Canary,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct RuntimeMeta {
    pub harness_version: String,
    pub model_id: String,
    pub adapter_id: Option<String>,
    pub canary_group: CanaryGroup,
    pub lease_id: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum AgentRole {
    Architect,
    Coder,
    Reviewer,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum StepStatus {
    Ok,
    Error,
    Timeout,
    BlockedByGuard,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct StepTokens {
    pub prompt: u64,
    pub cached_prompt: u64,
    pub completion: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct TraceStep {
    pub step_index: u32,
    pub role: AgentRole,
    pub tool_name: String,
    pub input_summary: String,
    pub output_status: StepStatus,
    pub error_signature: Option<String>,
    pub latency_ms: u64,
    pub tokens: StepTokens,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
#[serde(deny_unknown_fields)]
pub struct TokenMetrics {
    pub total_prompt_tokens: u64,
    pub total_cached_tokens: u64,
    pub total_completion_tokens: u64,
    pub cache_hit_ratio: f64,
    pub wasted_tokens_on_retries: u64,
    pub context_utilization_ratio: f64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct VerificationCheck {
    pub name: String,
    pub passed: bool,
    pub duration_ms: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct VerificationResult {
    pub ci_passed: bool,
    pub first_pass_ci: bool,
    pub retry_count: u32,
    pub checks: Vec<VerificationCheck>,
    pub final_diff_ref: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum PrStatus {
    Merged,
    Closed,
    Pending,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct HumanFeedback {
    pub pr_status: PrStatus,
    pub human_touches: u32,
    pub human_override_diff_ref: Option<String>,
    pub rejection_reason: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct TrainingEligibility {
    pub sft_ready: bool,
    pub dpo_ready: bool,
    pub quarantined: bool,
}
