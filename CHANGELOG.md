---
doc_id: fusion-core/changelog
product: fusion-core
class: platform
entry: developer
doc_type: changelog
title: {zh: "Fusion-Core 变更日志", en: "Fusion-Core Changelog"}
audience: engineer
status: draft
version: 0.19.0
updated: 2026-12-30
owner: "@dahai"
source_of_truth:
  - pyproject.toml
---

# Changelog

All notable changes are documented here. Format follows Keep a Changelog; versioning is semver.

## [0.19.0] - 2026-12-30

### Changed
- **BREAKING-ish (default behavior)**: `config.default_mlx_base_url()` now returns `gateway_base_url() + "/v1"` (default `http://127.0.0.1:11432/v1`) instead of `http://localhost:11434/v1` (issue #80). The gateway is the declared single inference entry point (routing, admission, auth, telemetry); the old default let consumers bypass it on localhost. Migration: consumers relying on the old default now traverse the gateway — start fusion-gateway, or set `FUSION_MLX_URL` to keep direct-connect. `FUSION_MLX_URL` set → returned verbatim as the explicit direct-connect escape hatch, with a warn-once log nudging toward `FUSION_GATEWAY_BASE_URL`. `FUSION_GATEWAY_BASE_URL` / legacy `FUSION_GATEWAY_URL` override the gateway base as before. Minor bump, not patch — default resolution changed.

## [0.18.4] - 2026-12-26

### Fixed
- `http_client` / `mlx_client`: loopback base URLs (`127.0.0.1`, `localhost`, `::1`, `*.localhost`) now build clients with `trust_env=False` (issue #76). On macOS with a system-level HTTP proxy (e.g. Clash), httpx honored system proxies via `urllib.request.getproxies()` even with no proxy env vars, routing `http://127.0.0.1:11434` inference traffic through the proxy and killing it with 502/ReadTimeout while curl succeeded. Applies to `get_async_client`, `gateway_circuit_breaker_ok`, and all three `FusionMLXClient` clients (`client` / `probe_client` / `/stats`). Non-loopback URLs keep default env behavior — external callers relying on proxies are unaffected. New helper `http_client.trust_env_for(base_url)` is the single decision point.

## [0.18.3] - 2026-12-23

### Fixed
- `mlx_client`: an empty resolved API key (legitimate anonymous development mode via `client_key()`) no longer constructs a literal `Authorization: Bearer ` header, which raised `httpx.LocalProtocolError: Illegal header value b'Bearer '` before the request left the process (issue #74). `FusionMLXClient.client`, `probe_client`, and the `/stats` client now omit the `Authorization` header entirely when the key is empty; unauthenticated upstreams still answer with their normal 401. Key resolution unchanged, no fallback env vars added.

## [0.18.2] - 2026-12-16

### Added
- `http_client.with_retry`: opt-in parse-level transients via `parse_retryable=(json.JSONDecodeError,)` + `response_validator=callable` (issue #72). A 2xx response whose body the validator rejects (e.g. 200-empty-body when a proxied backend drops mid-request) is retried with the standard backoff; exhaustion re-raises the validator exception, not `RetryExhaustedError`. Default `None` keeps transport-only behavior — fully backward compatible. Metrics emit `error="parse_transient:<ExcName>"`.

## [0.18.1] - 2026-12-16

### Added
- contracts: `BENCH_EXCLUSIVE` lease mode added to `memory_lease.schema.json` `LeaseMode` (issue #70) — the supervisor already implements it (`lease.rs`), so producers using the schema could not represent bench leases without violating the contract. Admission/exclusivity semantics documented in the schema and docs: a switch from FACTORY_MODE revokes all memory-holding factory leases (QUEUED_DRAINING, caller retries), new FACTORY_MODE acquires denied while a bench lease holds memory, TRAINING_MODE blocks the switch. Rust mirror (`BenchExclusive` variant), Pydantic `LeaseMode` Literal, and mirror-sync test expectations updated.

## [0.18.0] - 2026-12-15

### Added
- contracts: `MemoryLeaseClient` default transport now speaks the real fusion-supervisor lease face (issue #68; supervisor side shipped in dahai80/fusion-supervisor#199/#203). `SupervisorUdsTransport` — newline-framed JSON-RPC 2.0 over UDS, socket path lazily resolved from `FUSION_SV_SOCKET` env → `/tmp/fusion-sv.sock`, `FUSION_SV_TOKEN` injected as `params.token` (explicit caller token always wins). Unreachable socket raises `LeaseClientError` naming the path. Error mapping: "stale fencing token" → `LeaseStaleTokenError`, "unknown lease" → `LeaseRevokedError`, other JSON-RPC errors → `LeaseClientError`; supervisor `REJECTED` renew results map `STALE_TOKEN` → `LeaseStaleTokenError` and all other reasons → `LeaseRevokedError` + fail-closed revoked mark. Injectable transport kept for tests; integration test runs against a live supervisor socket (skipped when socket absent or `[lease] enabled = false`). New exports: `SupervisorUdsTransport`, `LeaseDeniedError`, `LeaseRevokedError`, `LeaseStaleTokenError`, `DEFAULT_SV_SOCKET`.

## [0.17.0] - 2026-12-14

### Added
- contracts: Factory contracts v1 layer (issue #66). JSON Schema single source of truth at `contracts/v1/` — `trace_record.schema.json` (agent execution trace + training eligibility), `memory_lease.schema.json` (supervisor memory lease protocol: acquire/renew/revoke/release with modes, roles, revoke reasons), `dashboard_event.schema.json` (typed SSE envelope for fusion-web-shell: `lease.state` / `eval.verdict` / `quote.calibration`). New opt-in `fusion_core/contracts` subpackage — plain `import fusion_core` never imports it, so the library stays I/O-free. Requires the new `[contracts]` extra (`pydantic>=2.6`).
- contracts: Rust mirrors vendored at `rust/src/contracts/v1/trace_record.rs` + `memory_lease.rs` (serde, `deny_unknown_fields` on every struct) for fusion-supervisor / fusion-cli to consume; no Cargo build in this repo.
- contracts: `MemoryLeaseClient` SDK (`fusion_core/contracts/v1/lease_client.py`) — injectable async transport (default raises a clear "supervisor lease RPC not shipped" error), monotonic fencing-token check (`LeaseStaleTokenError`), fail-closed renew with 2-missed-heartbeats revocation (`LeaseRevokedError`), release, and `handle_revoke` dispatching a registered sync/async callback (foreign lease_id ignored).
- contracts: `contract_e2e` CI job (`.github/workflows/contracts.yml`) + `tests/test_contracts.py` (31 tests) — Pydantic↔JSON-Schema round-trip validation and toolchain-free Rust mirror sync (struct fields + enum variants diffed against schema).

## [0.16.1] - 2026-12-14

### Fixed
- mlx_client: non-JSON 2xx error bodies no longer surface as a bare `JSONDecodeError` (#64). `chat` / `embed` / `list_models` / `get_server_stats` now raise `RuntimeError` carrying the status code and the first 200 chars of the response body (e.g. a gateway `cloud_models` allowlist / auth plain-text error), chained from the original decode failure. `http_client.gateway_circuit_breaker_ok` logs the body preview when the `/readyz` body is unparseable.

## [0.16.0] - 2026-11-30

### Added
- mlx_client: `FusionMLXClient.chat_json(messages)` — response-level retry helper for JSON-extraction calls (PR #61). Retries only unusable replies (empty content, or content failing `parse_llm_json_lenient`); success path is a single call with zero overhead. Budget = `attempts=` param or `FUSION_CORE_CHAT_JSON_RETRIES` env (default 2 retries, `0` disables, invalid value warns + falls back). Exhaustion raises `ParseError` — fail visibly, no silent fallback. HTTP-level retry stays exclusively with `with_retry`.

## [0.15.0] - 2026-11-19

### Changed
- ops: emitter retargeted to schema v1 `public.ops_events` (issue #58, dahai80/fusion-ops migrations 0001+0002) — no longer writes the legacy `fusion_ops` schema. `status` is INTEGER (numeric strings coerced, junk → NULL + warning), `tenant_hash` defaults to `""` (NOT NULL), `source` is CHECK-validated (`gateway`/`identity`/`commerce`/`cowork`/`autotest`/`support`/`ops`) — invalid constructor source raises `ValueError`, invalid per-event override warns and falls back. Emitter never self-provisions DDL; provisioning is owned by fusion-ops.

### Added
- ops: backpressure drops (queue-full + flush-failure) are reported into schema-v1 `drop_counters` (`source`, `bucket_day`, `dropped` upsert) after the next successful flush — best-effort, failed reports stay pending — so the fusion-ops monthly rollup sees silent losses.

## [0.14.0] - 2026-11-19

### Added
- ops: new module — `OpsEmitter`, the shared async batched writer to PG `fusion_ops.ops_events` (flywheel Loop A, issue #56). `emit()` never blocks the caller: full queue = drop + throttled drop-counter; flush failure = batch drop + reconnect with jittered exponential backoff. Batch size / flush interval / queue cap configurable. `asyncpg` lazy-imported via the new `[ops]` extra (import stays I/O-free).
- desensitize: new module — masking toolkit v1 (issue #56). Email/phone/idcard/secret (jwt, `sk-`, hex/base64 ≥32)/credit-card (Luhn-validated)/IP masks; credential-bearing URL stripping; username/tenant → 8-char sha256 hash tokens; `pii_classes()` detection consistent with masks; hard-deny list (raw password/session-token/captcha values) fails the whole sample.

## [0.13.0] - 2026-11-18

### Added
- mlx_client: `chat(..., code_mode=True)` / `stream_chat(..., code_mode=True)` — passes the fusion-mlx M10 `code_mode` request field through (server renders tools as Python stubs in the system message). Pure passthrough — no code-mode logic in fusion-core; unset means identical requests as before (#54).

## [0.12.1] - 2026-11-14

### Changed
- CI: `release.yml` now publishes stable tags to **PyPI** via Trusted Publisher (tokenless OIDC) — `pip install fusion-core` works outside the monorepo (#52). Prerelease tags (rc/alpha/beta) only ship as GitHub prereleases. No code change.

## [0.12.0] - 2026-11-12

### Added
- mlx_client: `chat(..., extra_body=)` / `stream_chat(..., extra_body=)` — engine-specific payload fields (e.g. `chat_template_kwargs` for GBNF grammar constraints) merged into the request verbatim; shallow merge, explicit params win on collision (conflicting keys warn-and-drop); the unknown-kwarg drop warning stays for typo protection (#49). Unblocks the BNUP K12 training path.
- logging: `extra={}` fields rendered by both formatters — any non-standard `LogRecord` attribute is treated as an extra field (JSON: merged top-level; text: `key=value` suffix, sorted) (#50). Existing `logger.info(..., extra={...})` calls keep their fields.
- logging: `setup_logging(root=True)` — attaches handlers to the root logger for business apps migrating from root-logger (`basicConfig`-style) patterns; idempotent via the same already-configured guard (#50).

## [0.11.0] - 2026-11-12

### Added
- config: `load_dotenv()` — stdlib dotenv loader (zero new deps) with `ENV_FILE` resolution and standard `override=False` semantics (#47). Replaces per-app env-file loaders.
- errors: new `FusionError` base class — stable `code`, operator-facing `remediation`, structured `context` (copied), `to_http()` sanitized API-error payload (#47). Replaces private per-app error trees.
- logging: `setup_logging(max_bytes=, backup_count=)` — size-based `RotatingFileHandler` when `log_file` is set (e.g. 10MB x 3) (#47). Existing 0.10.x API unchanged.

## [0.10.1] - 2026-11-07

### Fixed
- mlx_client: skip null-choice terminator chunks (`{"choices": [null]}` / `delta: null`) in `stream_chat` instead of raising `AttributeError` (#44, #45).

## [0.10.0]

### Added
- mcp_client: thin stdio JSON-RPC client for MCP tool servers, paired with mcp_registry (#42, #43). `isError` is a result, not an error; `env:VAR` prefixed credential values resolve from the operator environment at call time.
- mcp_registry: MCP server approval registry mirroring `architecture/mcp-server-registry-1029.md` (#40, #41). Longest-prefix `check_approval`, `RegistryIntegrityError` on malformed registry, `FUSION_MCP_REGISTRY` path resolution with bundled sidecar fallback.

## [0.9.0]

### Added
- config: `gateway_admin_key()` resolving `FUSION_GATEWAY_API_KEY` -> settings `shell.gateway_admin_key` (#35); `service_port()` / `service_data_dir()` with `fusion-` prefix stripping (#34, #36).
- tenant: `TenantContext.authenticated` flag (#37) — true only for verified-JWT-derived claims.
- proc: `set_process_title` helper, fail-open behind the `[proc]` extra (#30).
- config: config-conventions single-point resolution `client_key()` / `admin_key()` / `profile()` (#31, #32, #33).

## [0.8.0]

### Added
- prompt_registry: immutable content-addressed prompt versioning + replay (#28, #29).

## [0.7.0]

### Added
- dsl_schema: Socratic DSL v3.0 JSON Schema module (Draft 2020-12) for the shared k12/bench/artifacts/trainer contract (#26, #27).

### Fixed
- tenant: async `verify_jwt` hook support — an awaitable return is awaited so a blocking verifier does not stall the event loop (#23, #24, #25).

## [0.6.0]

### Added
- http: `/ready` readiness probe split from `/health` liveness; `create_app(readiness_probe=)` (#21, #22).
- tenant: fail-closed multi-tenant context module — `TenantContext`, `TenantMiddleware`, FastAPI DI (#18).

## Earlier

See git history (`git log --oneline`) for releases before 0.6.0, including guard_client (UDS JSON-RPC client for fusion-guard) and the http_client pool/retry single-point refactor.
