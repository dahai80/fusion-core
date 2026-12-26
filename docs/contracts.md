---
doc_id: fusion-core/contracts-reference
product: fusion-core
class: platform
entry: developer
doc_type: api-reference
title: {zh: "contracts 模块", en: "contracts module"}
audience: engineer
status: draft
version: 0.18.4
updated: 2026-12-14
owner: "@dahai"
source_of_truth:
  - contracts/v1
  - fusion_core/contracts
---

# contracts — Factory contracts v1 (issue #66)

Cross-repo data contracts for the factory pipeline (factory-research `factory-archi.md` is the
design source; the JSON Schema files are the single source of truth for the type mirrors).
Three artifacts per contract: JSON Schema (repo root `contracts/v1/*.schema.json`), Rust mirror
(`rust/src/contracts/v1/*.rs`, vendored verbatim by fusion-supervisor / fusion-cli), Pydantic v2
mirror (`fusion_core/contracts/v1/*.py`).

Import: `from fusion_core.contracts.v1 import TraceRecord, MemoryLeaseClient, DashboardEvent`.
The subpackage is opt-in — plain `import fusion_core` never imports it, so `import fusion_core`
stays I/O-free. Requires the `[contracts]` extra (`pydantic>=2.6`). JSON Schema validation in
tests needs the `[schema]` extra (`jsonschema`).

## Files

```
contracts/v1/
  trace_record.schema.json     # agent execution trace (training data eligibility)
  memory_lease.schema.json     # supervisor memory lease protocol ($defs per RPC)
  dashboard_event.schema.json  # typed SSE envelope for fusion-web-shell dashboards
rust/src/contracts/v1/
  trace_record.rs              # serde mirror, deny_unknown_fields on all structs
  memory_lease.rs              # serde mirror, SCREAMING_SNAKE_CASE for lease enums
fusion_core/contracts/v1/
  trace_record.py              # Pydantic v2, extra="forbid"
  memory_lease.py              # Pydantic v2, extra="forbid"
  dashboard_event.py           # Pydantic v2, extra="forbid"
  lease_client.py              # MemoryLeaseClient SDK (transport injectable)
```

## TraceRecord v1

One agent execution step stream plus verification / human feedback / training eligibility.
All models subclass `StrictModel` (`extra="forbid"`, aligned with Rust `deny_unknown_fields`).

Key invariants enforced by the schema: `trace_id` matches `^tr_[A-Za-z0-9]+$`,
`lease_id` matches `^ls_[A-Za-z0-9]+$` (no underscores after the prefix),
`spec_hash` matches `^sha256:[a-f0-9]{64}$`, `task_type` in
`bugfix|feature|test_gen|contract_sync|refactor`, `output_status` in
`ok|error|timeout|blocked_by_guard`, `pr_status` in `merged|closed|pending`,
`canary_group` in `stable|canary`, ratios bounded 0..1.

```python
from fusion_core.contracts.v1 import TraceRecord

record = TraceRecord.model_validate(payload)  # ValidationError on any unknown field
record.model_dump(mode="json")  # JSONL-ready; one record per line
```

Storage layout: JSONL — one `TraceRecord` per line, append-only, partitioned by
`space_id`/`created_at` date on the writer side (fusion-harness / fusion-trainer).

## MemoryLease protocol v1

Supervisor-owned memory arbitration on Apple Silicon unified memory. RPC surface (UDS
`/tmp/fusion-sv.sock`, JSON-RPC 2.0 newline-framed): `lease.acquire`, `lease.renew`,
`lease.release`, and supervisor-pushes `lease.revoke`. Schemas live in
`contracts/v1/memory_lease.schema.json` `$defs` (`LeaseAcquireParams`, `LeaseAcquireResult`,
`LeaseRenewParams`, `LeaseRevokeParams`, `LeaseReleaseParams`); modes
`FACTORY_MODE|TRAINING_MODE|BENCH_EXCLUSIVE` (issue #70), roles `trainer|inference|sandbox`, revoke reasons
`MODE_SWITCH|MEMORY_PRESSURE_CRITICAL|BUDGET_EXCEEDED|TTL_EXPIRED`.

Mode admission/exclusivity (mirrors the supervisor `lease.rs` state machine): FACTORY_MODE —
inference/sandbox share the per-role factory budget; TRAINING_MODE — trainer only, no new
factory leases while active; BENCH_EXCLUSIVE — benchmark runs hold inference/sandbox
exclusively: a switch from FACTORY_MODE revokes every memory-holding factory lease
(MODE_SWITCH) and returns QUEUED_DRAINING (the caller retries), new FACTORY_MODE acquires are
denied while a bench lease holds memory, TRAINING_MODE blocks the switch, and the mode falls
back to FACTORY_MODE once no bench lease holds memory anymore.

Protocol invariants: fencing tokens are strictly monotonic (a client that sees a grant with a
token ≤ its previous token treats the grantor as a zombie and raises); fail-closed — an
unreachable supervisor or 2 missed heartbeats marks the lease revoked and the holder must
unload; mode is mutually exclusive (switch broadcasts revoke to old-mode leases first).

### MemoryLeaseClient

Default transport (`transport=None`) is `SupervisorUdsTransport` — newline-framed JSON-RPC 2.0
over UDS to the fusion-supervisor lease face (issue #68; supervisor side shipped in
dahai80/fusion-supervisor#199/#203). Socket path resolved lazily at call time:
`FUSION_SV_SOCKET` env → `/tmp/fusion-sv.sock`. When `FUSION_SV_TOKEN` is set it is injected as
`params.token` on every request unless the caller set one explicitly (explicit beats implicit —
same rule as the supervisor's own client). An unreachable socket raises `LeaseClientError`
naming the path — no silent fake success. Error mapping: JSON-RPC error "stale fencing token"
→ `LeaseStaleTokenError`, "unknown lease" → `LeaseRevokedError`, anything else →
`LeaseClientError`. A `lease.renew` result with `status: "REJECTED"` maps `STALE_TOKEN` →
`LeaseStaleTokenError` and every other reason (UNKNOWN_LEASE / NOT_GRANTED / LEASE_EXPIRED /
BUDGET_EXCEEDED) → `LeaseRevokedError` + client marked revoked (fail-closed).

Tests inject a transport instead: an async callable `(method: str, params: dict) -> dict`.

```python
from fusion_core.contracts.v1 import MemoryLeaseClient, LeaseAcquireParams
from fusion_core.contracts.v1.lease_client import LeaseClientError, LeaseRevokedError, LeaseStaleTokenError


async def uds_transport(method: str, params: dict) -> dict: ...


client = MemoryLeaseClient(transport=uds_transport)
result = await client.acquire(
    LeaseAcquireParams(
        holder_id="trainer-1",
        role="trainer",
        requested_mode="TRAINING_MODE",
        memory_budget_mb=8192,
        ttl_ms=60000,
        priority=50,
    )
)  # -> LeaseAcquireResult (GRANTED | QUEUED_DRAINING | DENIED)
expires_at = await client.renew(actual_rss_mb=7000, actual_metal_mb=3000)  # -> int
await client.release()

client.on_revoke(my_revoke_handler)  # sync or async callback(LeaseRevokeParams)
await client.handle_revoke(raw_payload)  # supervisor-pushed lease.revoke entry point
```

- `acquire()` — validates the reply, stores `lease_id`/`fencing_token` on GRANTED; a
  non-monotonic token raises `LeaseStaleTokenError`.
- `renew(actual_rss_mb=, actual_metal_mb=)` — transport failure counts a missed heartbeat; at
  2 missed heartbeats the client marks itself revoked (`LeaseRevokedError`) and refuses further
  renews until re-acquire. Success resets the counter. A supervisor `REJECTED` renew result
  (stale token / expired / budget exceeded) maps to `LeaseStaleTokenError` or `LeaseRevokedError`
  as described above — rejection reasons other than STALE_TOKEN fail closed.
- `release()` — sends `lease.release` with the stored fencing token, clears state.
- `handle_revoke(raw)` — validates `LeaseRevokeParams`; a revoke for a lease the client is not
  holding is logged and ignored; a matching one marks `revoked=True` and invokes the registered
  callback (sync or async).

## DashboardEvent v1

Typed SSE envelope consumed by fusion-web-shell dashboards:
`{schema_version: "1.0.0", event_type: lease.state|eval.verdict|quote.calibration, ts: date-time, source: string, payload: object}` —
`additionalProperties: false`, `payload` stays an open object (per-event-type payload schemas
are a future contract version).

```python
from fusion_core.contracts.v1 import DashboardEvent

event = DashboardEvent(
    event_type="lease.state", ts="2026-12-14T10:00:00Z", source="fusion-supervisor", payload={"status": "GRANTED"}
)
event.model_dump(mode="json")  # SSE data: line
```

## Mirror-sync guarantee

`tests/test_contracts.py` keeps the three representations honest without a Rust toolchain:
Pydantic model dumps are validated against the JSON Schema (round-trip
model → dump → jsonschema → validate → equal), Rust struct field names are parsed out of the
`.rs` sources and diffed against schema properties, and Rust enum variants (after
snake_case/SCREAMING_SNAKE_CASE conversion) are diffed against schema enum values and the
Python Literals. CI job `contract_e2e` (`.github/workflows/contracts.yml`) runs the suite on
every change under `contracts/`, `rust/src/contracts/`, or `fusion_core/contracts/`.
