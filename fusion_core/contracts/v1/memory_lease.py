from __future__ import annotations

import logging
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

logger = logging.getLogger(__name__)

LeaseMode = Literal["FACTORY_MODE", "TRAINING_MODE", "BENCH_EXCLUSIVE"]
LeaseRole = Literal["trainer", "inference", "sandbox"]
LeaseAcquireStatus = Literal["GRANTED", "QUEUED_DRAINING", "DENIED"]
LeaseRevokeReason = Literal[
    "MODE_SWITCH",
    "MEMORY_PRESSURE_CRITICAL",
    "BUDGET_EXCEEDED",
    "TTL_EXPIRED",
]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LeaseAcquireParams(StrictModel):
    holder_id: str = Field(min_length=1)
    role: LeaseRole
    requested_mode: LeaseMode
    memory_budget_mb: int = Field(ge=256)
    ttl_ms: int = Field(ge=5000)
    priority: int = Field(ge=0, le=100)


class LeaseAcquireResult(StrictModel):
    status: LeaseAcquireStatus
    lease_id: str | None = Field(default=None, pattern=r"^ls_[A-Za-z0-9]+$")
    fencing_token: int | None = Field(default=None, ge=1)
    granted_budget_mb: int | None = Field(default=None, ge=0)
    expires_at_ms: int | None = Field(default=None, ge=0)
    heartbeat_interval_ms: int | None = Field(default=None, ge=1000)


class LeaseRenewParams(StrictModel):
    lease_id: str = Field(pattern=r"^ls_[A-Za-z0-9]+$")
    fencing_token: int = Field(ge=1)
    actual_rss_mb: int = Field(ge=0)
    actual_metal_mb: int = Field(ge=0)


class LeaseRevokeParams(StrictModel):
    lease_id: str = Field(pattern=r"^ls_[A-Za-z0-9]+$")
    reason: LeaseRevokeReason
    drain_timeout_ms: int = Field(ge=0)


class LeaseReleaseParams(StrictModel):
    lease_id: str = Field(pattern=r"^ls_[A-Za-z0-9]+$")
    fencing_token: int = Field(ge=1)
