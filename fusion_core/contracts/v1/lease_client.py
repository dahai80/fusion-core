from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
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

DEFAULT_SV_SOCKET = "/tmp/fusion-sv.sock"

MAX_MISSED_HEARTBEATS = 2


class LeaseClientError(Exception):
    pass


class LeaseDeniedError(LeaseClientError):
    pass


class LeaseStaleTokenError(LeaseClientError):
    pass


class LeaseRevokedError(LeaseClientError):
    pass


_REJECTED_REASON_TO_ERROR = {
    "STALE_TOKEN": LeaseStaleTokenError,
    "UNKNOWN_LEASE": LeaseRevokedError,
    "NOT_GRANTED": LeaseRevokedError,
    "LEASE_EXPIRED": LeaseRevokedError,
    "BUDGET_EXCEEDED": LeaseRevokedError,
}


class SupervisorUdsTransport:
    def __init__(
        self,
        *,
        socket_path: str | None = None,
        token: str | None = None,
    ) -> None:
        self._socket_path = socket_path
        self._token = token
        self._request_id = 0

    def _resolve_socket_path(self) -> str:
        if self._socket_path is not None:
            return self._socket_path
        env_path = os.environ.get("FUSION_SV_SOCKET", "").strip()
        return env_path or DEFAULT_SV_SOCKET

    def _inject_token(self, params: dict[str, Any]) -> dict[str, Any]:
        token = self._token if self._token is not None else (os.environ.get("FUSION_SV_TOKEN", "").strip() or None)
        if token is None:
            return params
        merged = dict(params)
        merged.setdefault("token", token)
        return merged

    async def __call__(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        path = self._resolve_socket_path()
        self._request_id += 1
        request = {
            "jsonrpc": "2.0",
            "method": method,
            "params": self._inject_token(params),
            "id": self._request_id,
        }
        try:
            reader, writer = await asyncio.open_unix_connection(path)
        except (FileNotFoundError, ConnectionRefusedError, OSError) as exc:
            raise LeaseClientError(f"cannot reach fusion-supervisor lease RPC at {path}: {exc}") from exc
        try:
            writer.write((json.dumps(request, separators=(",", ":")) + "\n").encode())
            await writer.drain()
            line = await asyncio.wait_for(reader.readline(), timeout=30.0)
        except TimeoutError as exc:
            raise LeaseClientError(f"timeout waiting for lease RPC reply from {path}") from exc
        finally:
            writer.close()
            with contextlib.suppress(ConnectionError, OSError):
                await writer.wait_closed()
        if not line:
            raise LeaseClientError(f"empty reply from fusion-supervisor at {path}")
        try:
            response = json.loads(line)
        except ValueError as exc:
            raise LeaseClientError(f"invalid JSON-RPC reply from {path}: {line[:200]!r}") from exc
        if not isinstance(response, dict) or response.get("jsonrpc") != "2.0":
            raise LeaseClientError(f"invalid JSON-RPC reply from {path}: {line[:200]!r}")
        if "error" in response and response["error"] is not None:
            error = response["error"]
            raise _map_rpc_error(error.get("code"), str(error.get("message", "")), path)
        result = response.get("result")
        if not isinstance(result, dict):
            raise LeaseClientError(f"lease RPC reply has no object result: {line[:200]!r}")
        return result


def _map_rpc_error(code: Any, message: str, path: str) -> LeaseClientError:
    lowered = message.lower()
    if "stale fencing token" in lowered:
        return LeaseStaleTokenError(f"fusion-supervisor rejected request: {message}")
    if "unknown lease" in lowered:
        return LeaseRevokedError(f"fusion-supervisor rejected request: {message}")
    detail = f"fusion-supervisor lease RPC error {code}: {message} (socket {path})"
    logger.error(detail)
    return LeaseClientError(detail)


class MemoryLeaseClient:
    def __init__(self, *, transport: Transport | None = None) -> None:
        self._transport = transport if transport is not None else SupervisorUdsTransport()
        self._lease_id: str | None = None
        self._fencing_token: int | None = None
        self._missed_heartbeats = 0
        self._revoked = False
        self._revoke_callback: RevokeCallback | None = None
        logger.debug("MemoryLeaseClient initialized (injected_transport=%s)", transport is not None)

    @property
    def lease_id(self) -> str | None:
        return self._lease_id

    @property
    def fencing_token(self) -> int | None:
        return self._fencing_token

    @property
    def revoked(self) -> bool:
        return self._revoked

    def _check_monotonic_token(self, result: LeaseAcquireResult) -> None:
        if result.fencing_token is None:
            return
        if self._fencing_token is not None and result.fencing_token <= self._fencing_token:
            raise LeaseStaleTokenError(
                f"non-monotonic fencing token {result.fencing_token} "
                f"(previous {self._fencing_token}) - possible zombie grantor"
            )

    async def acquire(self, params: LeaseAcquireParams) -> LeaseAcquireResult:
        logger.info(
            "lease.acquire holder=%s role=%s mode=%s budget_mb=%s ttl_ms=%s",
            params.holder_id,
            params.role,
            params.requested_mode,
            params.memory_budget_mb,
            params.ttl_ms,
        )
        raw = await self._transport("lease.acquire", params.model_dump())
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
            raw = await self._transport("lease.renew", params.model_dump())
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
        raw = self._parse_renew_result(raw)
        self._missed_heartbeats = 0
        logger.info("lease.renewed lease_id=%s expires_at_ms=%s", self._lease_id, raw)
        return raw

    def _parse_renew_result(self, raw: Any) -> int:
        if not isinstance(raw, dict):
            raise LeaseClientError(f"invalid lease.renew response: {raw!r}")
        status = raw.get("status")
        if status == "RENEWED" and raw.get("expires_at_ms") is not None:
            return int(raw["expires_at_ms"])
        if status is None and raw.get("expires_at_ms") is not None:
            return int(raw["expires_at_ms"])
        if status == "REJECTED":
            reason = str(raw.get("reason", ""))
            exc_type = _REJECTED_REASON_TO_ERROR.get(reason, LeaseRevokedError)
            if exc_type is LeaseRevokedError:
                self._revoked = True
                logger.error(
                    "lease.renew rejected reason=%s lease_id=%s - marked revoked",
                    reason,
                    self._lease_id,
                )
            raise exc_type(f"lease.renew rejected: {reason or 'UNKNOWN_REASON'}")
        raise LeaseClientError(f"invalid lease.renew response: {raw!r}")

    async def release(self) -> None:
        if self._lease_id is None or self._fencing_token is None:
            raise LeaseClientError("no active lease; call acquire() first")
        params = LeaseReleaseParams(lease_id=self._lease_id, fencing_token=self._fencing_token)
        await self._transport("lease.release", params.model_dump())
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
