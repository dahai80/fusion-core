from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from typing import Any

from pydantic import ValidationError

from fusion_core.contracts.v1.memory_lease import (
    LeaseAcquireParams,
    LeaseAcquireResult,
    LeaseReleaseParams,
    LeaseRenewParams,
    LeaseRevokeParams,
)

logger = logging.getLogger(__name__)

Transport = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]

RevokeCallback = Callable[[LeaseRevokeParams], Any]

LEASE_RPC_NOT_SHIPPED = (
    "fusion-supervisor lease.* JSON-RPC is not shipped yet; inject a transport "
    "callable into MemoryLeaseClient(transport=...) for testing"
)

MAX_MISSED_HEARTBEATS = 2


class LeaseClientError(Exception):
    pass


class LeaseDeniedError(LeaseClientError):
    pass


class LeaseStaleTokenError(LeaseClientError):
    pass


class LeaseRevokedError(LeaseClientError):
    pass


class MemoryLeaseClient:
    def __init__(self, *, transport: Transport | None = None) -> None:
        self._transport = transport
        self._lease_id: str | None = None
        self._fencing_token: int | None = None
        self._missed_heartbeats = 0
        self._revoked = False
        self._revoke_callback: RevokeCallback | None = None
        logger.debug("MemoryLeaseClient initialized (transport=%s)", transport is not None)

    @property
    def lease_id(self) -> str | None:
        return self._lease_id

    @property
    def fencing_token(self) -> int | None:
        return self._fencing_token

    @property
    def revoked(self) -> bool:
        return self._revoked

    def _require_transport(self) -> Transport:
        if self._transport is None:
            raise LeaseClientError(LEASE_RPC_NOT_SHIPPED)
        return self._transport

    def _check_monotonic_token(self, result: LeaseAcquireResult) -> None:
        if result.fencing_token is None:
            return
        if self._fencing_token is not None and result.fencing_token <= self._fencing_token:
            raise LeaseStaleTokenError(
                f"non-monotonic fencing token {result.fencing_token} "
                f"(previous {self._fencing_token}) - possible zombie grantor"
            )

    async def acquire(self, params: LeaseAcquireParams) -> LeaseAcquireResult:
        transport = self._require_transport()
        logger.info(
            "lease.acquire holder=%s role=%s mode=%s budget_mb=%s ttl_ms=%s",
            params.holder_id,
            params.role,
            params.requested_mode,
            params.memory_budget_mb,
            params.ttl_ms,
        )
        raw = await transport("lease.acquire", params.model_dump())
        result = LeaseAcquireResult.model_validate(raw)
        if result.status == "GRANTED":
            self._check_monotonic_token(result)
            self._lease_id = result.lease_id
            self._fencing_token = result.fencing_token
            self._missed_heartbeats = 0
            self._revoked = False
        elif result.status == "DENIED":
            logger.warning("lease.acquire denied holder=%s", params.holder_id)
        return result

    async def renew(self, *, actual_rss_mb: int, actual_metal_mb: int) -> int:
        transport = self._require_transport()
        if self._revoked:
            raise LeaseRevokedError("lease already revoked; re-acquire required")
        if self._lease_id is None or self._fencing_token is None:
            raise LeaseClientError("no active lease; call acquire() first")
        params = LeaseRenewParams(
            lease_id=self._lease_id,
            fencing_token=self._fencing_token,
            actual_rss_mb=actual_rss_mb,
            actual_metal_mb=actual_metal_mb,
        )
        try:
            raw = await transport("lease.renew", params.model_dump())
        except Exception:
            self._missed_heartbeats += 1
            logger.warning(
                "lease.renew missed heartbeat %d/%d lease_id=%s",
                self._missed_heartbeats,
                MAX_MISSED_HEARTBEATS,
                self._lease_id,
            )
            if self._missed_heartbeats >= MAX_MISSED_HEARTBEATS:
                self._revoked = True
                logger.error(
                    "fail-closed: %d missed heartbeats, lease %s marked revoked",
                    self._missed_heartbeats,
                    self._lease_id,
                )
                raise LeaseRevokedError(f"fail-closed after {self._missed_heartbeats} missed heartbeats") from None
            raise
        if not isinstance(raw, dict) or "expires_at_ms" not in raw:
            raise LeaseClientError(f"invalid lease.renew response: {raw!r}")
        self._missed_heartbeats = 0
        logger.info("lease.renewed lease_id=%s expires_at_ms=%s", self._lease_id, raw["expires_at_ms"])
        return int(raw["expires_at_ms"])

    async def release(self) -> None:
        transport = self._require_transport()
        if self._lease_id is None or self._fencing_token is None:
            raise LeaseClientError("no active lease; call acquire() first")
        params = LeaseReleaseParams(lease_id=self._lease_id, fencing_token=self._fencing_token)
        await transport("lease.release", params.model_dump())
        logger.info("lease.released lease_id=%s", self._lease_id)
        self._lease_id = None
        self._fencing_token = None
        self._missed_heartbeats = 0

    def on_revoke(self, callback: RevokeCallback) -> None:
        self._revoke_callback = callback

    async def handle_revoke(self, raw: dict[str, Any]) -> None:
        try:
            params = LeaseRevokeParams.model_validate(raw)
        except ValidationError as exc:
            raise LeaseClientError(f"invalid lease.revoke payload: {exc}") from exc
        if params.lease_id != self._lease_id:
            logger.warning(
                "lease.revoke for foreign lease_id=%s (holding %s) - ignored",
                params.lease_id,
                self._lease_id,
            )
            return
        self._revoked = True
        logger.warning(
            "lease revoked lease_id=%s reason=%s drain_timeout_ms=%s",
            params.lease_id,
            params.reason,
            params.drain_timeout_ms,
        )
        if self._revoke_callback is not None:
            result = self._revoke_callback(params)
            if hasattr(result, "__await__"):
                await result
