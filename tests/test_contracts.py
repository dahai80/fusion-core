from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest

pydantic = pytest.importorskip("pydantic")
jsonschema = pytest.importorskip("jsonschema")

from fusion_core.contracts.v1.dashboard_event import DashboardEvent  # noqa: E402
from fusion_core.contracts.v1.lease_client import (  # noqa: E402
    LeaseClientError,
    LeaseRevokedError,
    LeaseStaleTokenError,
    MemoryLeaseClient,
)
from fusion_core.contracts.v1.memory_lease import (  # noqa: E402
    LeaseAcquireParams,
    LeaseAcquireResult,
    LeaseRevokeParams,
)
from fusion_core.contracts.v1.trace_record import TraceRecord  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parent.parent
SCHEMA_DIR = REPO_ROOT / "contracts" / "v1"
RUST_DIR = REPO_ROOT / "rust" / "src" / "contracts" / "v1"


def _load_schema(name: str) -> dict:
    return json.loads((SCHEMA_DIR / f"{name}.schema.json").read_text())


def _validate_against(name: str, payload: dict) -> None:
    schema = _load_schema(name)
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(payload)


def _trace_record_dict() -> dict[str, Any]:
    return {
        "schema_version": "1.0.0",
        "trace_id": "tr_abc123",
        "space_id": "space-1",
        "created_at": "2026-12-14T10:00:00Z",
        "task": {
            "repo": "fusion-core",
            "base_commit": "abc1234def0",
            "issue_ref": "#66",
            "task_type": "feature",
            "spec_hash": "sha256:" + "a" * 64,
        },
        "runtime": {
            "harness_version": "harness-1.0",
            "model_id": "qwen3-8b",
            "canary_group": "stable",
            "lease_id": "ls_abc12345",
        },
        "steps": [
            {
                "step_index": 1,
                "role": "coder",
                "tool_name": "edit_file",
                "input_summary": "edit trace_record.py",
                "output_status": "ok",
                "latency_ms": 120,
                "tokens": {"prompt": 100, "cached_prompt": 40, "completion": 60},
            }
        ],
        "token_metrics": {
            "total_prompt_tokens": 100,
            "total_cached_tokens": 40,
            "total_completion_tokens": 60,
            "cache_hit_ratio": 0.4,
            "wasted_tokens_on_retries": 0,
            "context_utilization_ratio": 0.5,
        },
        "verification": {
            "ci_passed": True,
            "first_pass_ci": True,
            "retry_count": 0,
            "checks": [{"name": "pytest", "passed": True, "duration_ms": 90000}],
        },
        "human_feedback": {"pr_status": "merged", "human_touches": 0},
        "training_eligibility": {"sft_ready": True, "dpo_ready": False, "quarantined": False},
    }


def _acquire_result_dict() -> dict[str, Any]:
    return {
        "status": "GRANTED",
        "lease_id": "ls_abc12345",
        "fencing_token": 1,
        "granted_budget_mb": 8192,
        "expires_at_ms": 1765713600000,
        "heartbeat_interval_ms": 10000,
    }


class TestSchemaFiles:
    def test_schema_files_exist_and_are_valid_draft_2020_12(self):
        for name in ("trace_record", "memory_lease", "dashboard_event"):
            schema = _load_schema(name)
            assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
            jsonschema.Draft202012Validator.check_schema(schema)

    def test_trace_record_schema_additional_properties_false(self):
        schema = _load_schema("trace_record")
        assert schema["additionalProperties"] is False
        assert len(schema["required"]) == 11


class TestTraceRecordRoundTrip:
    def test_model_dump_validates_against_schema(self):
        record = TraceRecord.model_validate(_trace_record_dict())
        payload = record.model_dump(mode="json")
        _validate_against("trace_record", payload)

    def test_round_trip_preserves_data(self):
        record = TraceRecord.model_validate(_trace_record_dict())
        payload = record.model_dump(mode="json")
        again = TraceRecord.model_validate(payload)
        assert again.model_dump(mode="json") == payload

    def test_unknown_field_rejected(self):
        data = _trace_record_dict()
        data["unexpected"] = 1
        with pytest.raises(pydantic.ValidationError):
            TraceRecord.model_validate(data)

    def test_bad_trace_id_rejected(self):
        data = _trace_record_dict()
        data["trace_id"] = "no_prefix"
        with pytest.raises(pydantic.ValidationError):
            TraceRecord.model_validate(data)

    def test_bad_spec_hash_rejected(self):
        data = _trace_record_dict()
        data["task"]["spec_hash"] = "sha256:xyz"
        with pytest.raises(pydantic.ValidationError):
            TraceRecord.model_validate(data)


class TestMemoryLeaseRoundTrip:
    def test_acquire_result_validates_against_schema(self):
        result = LeaseAcquireResult.model_validate(_acquire_result_dict())
        _validate_against("memory_lease", {"LeaseAcquireResult": result.model_dump(mode="json")})

    def test_acquire_params_validates_against_schema(self):
        params = LeaseAcquireParams(
            holder_id="trainer-1",
            role="trainer",
            requested_mode="TRAINING_MODE",
            memory_budget_mb=8192,
            ttl_ms=60000,
            priority=50,
        )
        _validate_against("memory_lease", {"LeaseAcquireParams": params.model_dump(mode="json")})

    def test_acquire_params_budget_floor(self):
        with pytest.raises(pydantic.ValidationError):
            LeaseAcquireParams(
                holder_id="t",
                role="trainer",
                requested_mode="TRAINING_MODE",
                memory_budget_mb=100,
                ttl_ms=60000,
                priority=50,
            )

    def test_revoke_params_round_trip(self):
        params = LeaseRevokeParams(lease_id="ls_abc12345", reason="BUDGET_EXCEEDED", drain_timeout_ms=5000)
        _validate_against("memory_lease", {"LeaseRevokeParams": params.model_dump(mode="json")})
        assert params.model_dump(mode="json")["reason"] == "BUDGET_EXCEEDED"

    def test_acquire_result_minimal_queued(self):
        result = LeaseAcquireResult.model_validate({"status": "QUEUED_DRAINING"})
        _validate_against("memory_lease", {"LeaseAcquireResult": result.model_dump(mode="json")})


class TestDashboardEvent:
    def test_event_round_trip(self):
        event = DashboardEvent(
            event_type="lease.state",
            ts="2026-12-14T10:00:00Z",
            source="fusion-supervisor",
            payload={"status": "GRANTED"},
        )
        payload = event.model_dump(mode="json")
        _validate_against("dashboard_event", payload)
        assert DashboardEvent.model_validate(payload) == event

    def test_unknown_event_type_rejected(self):
        with pytest.raises(pydantic.ValidationError):
            DashboardEvent(
                event_type="other.thing",
                ts="2026-12-14T10:00:00Z",
                source="x",
                payload={},
            )

    def test_unknown_field_rejected(self):
        with pytest.raises(pydantic.ValidationError):
            DashboardEvent.model_validate(
                {
                    "schema_version": "1.0.0",
                    "event_type": "lease.state",
                    "ts": "2026-12-14T10:00:00Z",
                    "source": "x",
                    "payload": {},
                    "extra": True,
                }
            )


def _snake(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def _screaming(name: str) -> str:
    return _snake(name).upper()


RUST_ENUMS = {
    "LeaseMode": ("SCREAMING_SNAKE_CASE", ["FactoryMode", "TrainingMode"]),
    "LeaseRole": ("snake_case", ["Trainer", "Inference", "Sandbox"]),
    "LeaseAcquireStatus": ("SCREAMING_SNAKE_CASE", ["Granted", "QueuedDraining", "Denied"]),
    "LeaseRevokeReason": (
        "SCREAMING_SNAKE_CASE",
        ["ModeSwitch", "MemoryPressureCritical", "BudgetExceeded", "TtlExpired"],
    ),
}


def _parse_rust_struct_fields(text: str, struct_name: str) -> set[str]:
    match = re.search(rf"pub struct {struct_name} \{{(.*?)\}}", text, re.DOTALL)
    if match is None:
        raise AssertionError(f"struct {struct_name} not found in rust mirror")
    return set(re.findall(r"pub (\w+):", match.group(1)))


def _rust_enum_variant_names(text: str, enum_name: str) -> list[str]:
    match = re.search(rf"pub enum {enum_name} \{{(.*?)\}}", text, re.DOTALL)
    if match is None:
        raise AssertionError(f"enum {enum_name} not found in rust mirror")
    return re.findall(r"^\s+(\w+),", match.group(1), re.MULTILINE)


class TestRustMirrorSync:
    def test_trace_record_structs_match_schema(self):
        schema = _load_schema("trace_record")
        text = (RUST_DIR / "trace_record.rs").read_text()
        struct_to_prop = {
            "TraceRecord": None,
            "TaskMeta": "task",
            "RuntimeMeta": "runtime",
            "TraceStep": ("steps", "items"),
            "TokenMetrics": "token_metrics",
            "VerificationResult": "verification",
        }
        for struct_name, prop in struct_to_prop.items():
            rust_fields = _parse_rust_struct_fields(text, struct_name)
            if prop is None:
                schema_fields = set(schema["properties"])
            elif isinstance(prop, tuple):
                schema_fields = set(schema["properties"][prop[0]]["items"]["properties"])
            else:
                schema_fields = set(schema["properties"][prop]["properties"])
            assert rust_fields == schema_fields, f"{struct_name} field drift: {rust_fields ^ schema_fields}"

    def test_memory_lease_structs_match_schema(self):
        schema = _load_schema("memory_lease")
        text = (RUST_DIR / "memory_lease.rs").read_text()
        for struct_name in (
            "LeaseAcquireParams",
            "LeaseAcquireResult",
            "LeaseRenewParams",
            "LeaseRevokeParams",
            "LeaseReleaseParams",
        ):
            rust_fields = _parse_rust_struct_fields(text, struct_name)
            schema_fields = set(schema["$defs"][struct_name]["properties"])
            assert rust_fields == schema_fields, f"{struct_name} field drift: {rust_fields ^ schema_fields}"

    def test_memory_lease_enum_variants_match_schema(self):
        schema = _load_schema("memory_lease")
        text = (RUST_DIR / "memory_lease.rs").read_text()
        schema_enums = {
            "LeaseMode": schema["$defs"]["LeaseMode"]["enum"],
            "LeaseRole": schema["$defs"]["LeaseRole"]["enum"],
            "LeaseAcquireStatus": schema["$defs"]["LeaseAcquireResult"]["properties"]["status"]["enum"],
            "LeaseRevokeReason": schema["$defs"]["LeaseRevokeParams"]["properties"]["reason"]["enum"],
        }
        for enum_name, (rename_rule, _variants) in RUST_ENUMS.items():
            convert = _screaming if rename_rule == "SCREAMING_SNAKE_CASE" else _snake
            rust_names = {convert(v) for v in _rust_enum_variant_names(text, enum_name)}
            assert rust_names == set(schema_enums[enum_name]), f"{enum_name} variant drift"

    def test_python_memory_lease_enums_match_rust(self):
        import typing

        import fusion_core.contracts.v1.memory_lease as py_mod

        text = (RUST_DIR / "memory_lease.rs").read_text()
        for enum_name, (rename_rule, _variants) in RUST_ENUMS.items():
            convert = _screaming if rename_rule == "SCREAMING_SNAKE_CASE" else _snake
            rust_names = {convert(v) for v in _rust_enum_variant_names(text, enum_name)}
            py_values = set(typing.get_args(getattr(py_mod, enum_name)))
            assert py_values == rust_names, f"{enum_name} python/rust drift"


def _transport_ok(method: str, params: dict) -> dict:
    if method == "lease.acquire":
        return _acquire_result_dict() | {"fencing_token": 1}
    if method == "lease.renew":
        return {"expires_at_ms": 1765713600000}
    if method == "lease.release":
        return {"ok": True}
    raise AssertionError(f"unexpected method {method}")


class TestMemoryLeaseClient:
    async def test_acquire_stores_lease_and_token(self):
        calls = []

        async def transport(method, params):
            calls.append((method, params))
            return _acquire_result_dict()

        client = MemoryLeaseClient(transport=transport)
        params = LeaseAcquireParams(
            holder_id="t1",
            role="trainer",
            requested_mode="TRAINING_MODE",
            memory_budget_mb=4096,
            ttl_ms=60000,
            priority=10,
        )
        result = await client.acquire(params)
        assert result.status == "GRANTED"
        assert client.lease_id == "ls_abc12345"
        assert client.fencing_token == 1
        assert calls == [("lease.acquire", params.model_dump())]

    async def test_acquire_denied_does_not_store_lease(self):
        async def transport(method, params):
            return {"status": "DENIED"}

        client = MemoryLeaseClient(transport=transport)
        params = LeaseAcquireParams(
            holder_id="t1",
            role="trainer",
            requested_mode="TRAINING_MODE",
            memory_budget_mb=4096,
            ttl_ms=60000,
            priority=10,
        )
        result = await client.acquire(params)
        assert result.status == "DENIED"
        assert client.lease_id is None

    async def test_non_monotonic_fencing_token_raises(self):
        async def transport(method, params):
            return _acquire_result_dict()

        client = MemoryLeaseClient(transport=transport)
        params = LeaseAcquireParams(
            holder_id="t1",
            role="trainer",
            requested_mode="TRAINING_MODE",
            memory_budget_mb=4096,
            ttl_ms=60000,
            priority=10,
        )
        await client.acquire(params)
        with pytest.raises(LeaseStaleTokenError):
            await client.acquire(params)

    async def test_no_transport_raises_clear_error(self):
        client = MemoryLeaseClient()
        params = LeaseAcquireParams(
            holder_id="t1",
            role="trainer",
            requested_mode="TRAINING_MODE",
            memory_budget_mb=4096,
            ttl_ms=60000,
            priority=10,
        )
        with pytest.raises(LeaseClientError, match="not shipped"):
            await client.acquire(params)

    async def test_renew_success_resets_missed_counter(self):
        async def transport(method, params):
            return {"expires_at_ms": 42}

        client = MemoryLeaseClient(transport=transport)
        client._lease_id = "ls_1"
        client._fencing_token = 1
        client._missed_heartbeats = 1
        assert await client.renew(actual_rss_mb=100, actual_metal_mb=50) == 42
        assert client._missed_heartbeats == 0

    async def test_renew_fail_closed_after_two_misses(self):
        attempts = []

        async def transport(method, params):
            attempts.append(method)
            raise ConnectionError("uds down")

        client = MemoryLeaseClient(transport=transport)
        client._lease_id = "ls_1"
        client._fencing_token = 1
        with pytest.raises(ConnectionError):
            await client.renew(actual_rss_mb=1, actual_metal_mb=1)
        assert not client.revoked
        with pytest.raises(LeaseRevokedError):
            await client.renew(actual_rss_mb=1, actual_metal_mb=1)
        assert client.revoked
        assert attempts == ["lease.renew", "lease.renew"]
        with pytest.raises(LeaseRevokedError):
            await client.renew(actual_rss_mb=1, actual_metal_mb=1)
        assert len(attempts) == 2

    async def test_renew_without_lease_raises(self):
        async def transport(method, params):
            return {}

        client = MemoryLeaseClient(transport=transport)
        with pytest.raises(LeaseClientError, match="no active lease"):
            await client.renew(actual_rss_mb=1, actual_metal_mb=1)

    async def test_release_clears_state(self):
        seen = []

        async def transport(method, params):
            seen.append((method, params))
            return _acquire_result_dict() if method == "lease.acquire" else {"ok": True}

        client = MemoryLeaseClient(transport=transport)
        params = LeaseAcquireParams(
            holder_id="t1",
            role="trainer",
            requested_mode="TRAINING_MODE",
            memory_budget_mb=4096,
            ttl_ms=60000,
            priority=10,
        )
        await client.acquire(params)
        await client.release()
        assert client.lease_id is None
        assert client.fencing_token is None
        assert seen[-1] == ("lease.release", {"lease_id": "ls_abc12345", "fencing_token": 1})

    async def test_handle_revoke_invokes_async_callback(self):
        got = []

        async def cb(params):
            got.append(params)

        client = MemoryLeaseClient()
        client._lease_id = "ls_1"
        client.on_revoke(cb)
        await client.handle_revoke({"lease_id": "ls_1", "reason": "MODE_SWITCH", "drain_timeout_ms": 15000})
        assert client.revoked
        assert got[0].reason == "MODE_SWITCH"

    async def test_handle_revoke_invokes_sync_callback(self):
        got = []

        def cb(params):
            got.append(params)

        client = MemoryLeaseClient()
        client._lease_id = "ls_1"
        client.on_revoke(cb)
        await client.handle_revoke({"lease_id": "ls_1", "reason": "TTL_EXPIRED", "drain_timeout_ms": 0})
        assert got[0].reason == "TTL_EXPIRED"

    async def test_handle_revoke_invalid_payload_raises(self):
        client = MemoryLeaseClient()
        with pytest.raises(LeaseClientError, match="invalid lease.revoke"):
            await client.handle_revoke({"lease_id": "ls_1"})

    async def test_handle_revoke_foreign_lease_ignored(self):
        got = []
        client = MemoryLeaseClient()
        client._lease_id = "ls_mine"
        client.on_revoke(lambda p: got.append(p))
        await client.handle_revoke({"lease_id": "ls_other", "reason": "TTL_EXPIRED", "drain_timeout_ms": 0})
        assert not client.revoked
        assert not got
