// MemoryLease v1 contract mirror (single source of truth: contracts/v1/memory_lease.schema.json)
// Vendored verbatim from factory-research/docs/factory-archi.md by fusion-supervisor / fusion-cli.
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum LeaseMode {
    FactoryMode,
    TrainingMode,
    BenchExclusive,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum LeaseRole {
    Trainer,
    Inference,
    Sandbox,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct LeaseAcquireParams {
    pub holder_id: String,
    pub role: LeaseRole,
    pub requested_mode: LeaseMode,
    pub memory_budget_mb: u64,
    pub ttl_ms: u64,
    pub priority: u8,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum LeaseAcquireStatus {
    Granted,
    QueuedDraining,
    Denied,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct LeaseAcquireResult {
    pub status: LeaseAcquireStatus,
    pub lease_id: Option<String>,
    pub fencing_token: Option<u64>,
    pub granted_budget_mb: Option<u64>,
    pub expires_at_ms: Option<u64>,
    pub heartbeat_interval_ms: Option<u64>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct LeaseRenewParams {
    pub lease_id: String,
    pub fencing_token: u64,
    pub actual_rss_mb: u64,
    pub actual_metal_mb: u64,
}

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq)]
#[serde(rename_all = "SCREAMING_SNAKE_CASE")]
pub enum LeaseRevokeReason {
    ModeSwitch,
    MemoryPressureCritical,
    BudgetExceeded,
    TtlExpired,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct LeaseRevokeParams {
    pub lease_id: String,
    pub reason: LeaseRevokeReason,
    pub drain_timeout_ms: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct LeaseReleaseParams {
    pub lease_id: String,
    pub fencing_token: u64,
}
