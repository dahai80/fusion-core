---
doc_id: fusion-core/readme-cn
product: fusion-core
class: platform
entry: developer
doc_type: readme
title: {zh: "Fusion-Core 公共技术底座（中文）", en: "Fusion-Core shared technical foundation (Chinese)"}
audience: engineer
status: draft
version: 0.14.0
updated: 2026-11-07
owner: "@dahai"
source_of_truth:
  - README_CN.md
  - pyproject.toml
---

# fusion-core

> Fusion 生态公共技术底座。纯技术，零业务逻辑。
>
> [English](README.md)

fusion-core 是 Fusion 生态（"一核九端"）20+ Python 领域项目共享的公共技术底座。它消除 7+ 套重复 LLM 客户端与 10+ 份 `_parse_json`，为每个原语提供一份经过测试的实现：LLM 客户端、JSON 解析、配置加载、日志、httpx 连接池+重试、FastAPI 工厂、prompt 模板管理、零信任 guard 客户端。

不依赖任何 Fusion 专属内容。`import fusion_core` 不触发任何 I/O（不读 env、不读文件、不建连接）——任何地方安全导入。

## 安装

```bash
pip install fusion-core               # 从 PyPI 安装（稳定 tag 自动发布，issue #52）
pip install -e fusion-core            # 从 monorepo 树安装 — 基础（仅 httpx，核心依赖零业务、零 pydantic）
pip install -e "fusion-core[test]"    # 加测试栈（pytest、ruff、fastapi、jsonschema）
pip install -e "fusion-core[fastapi]" # 加 fastapi、uvicorn、pydantic
pip install -e "fusion-core[schema]"  # 加 jsonschema（用于 dsl_schema 校验）
pip install -e "fusion-core[proc]"    # 加 setproctitle（用于 set_process_title）
```

要求：Python >=3.12。

## 18 模块速查

| 模块 | 关键符号 | 用途 |
|------|----------|------|
| `mlx_client` | `FusionMLXClient`、`create_async_client(*, backend=)`、`LLMResponse`、`EmbeddingResponse`、`ServerStats`、`StreamError` | 统一 MLX 推理客户端（chat / embedding / stream）。默认 base_url `localhost:11434`（运行时解析 `FUSION_MLX_URL`，指向 fusion-gateway 即多节点）。重试下沉 `http_client`。`chat(total_deadline=)` 为显式命名参数（R5）传端到端预算；`**kwargs` 白名单透传（`top_p`/`seed` 等）；`stream_chat` **所有**流失败路径抛 `StreamError(delivered=, resume_offset=)`（中断 severed 或 可重试耗尽无输出），调用方只认一种流失败类型（H4/R4）；不可重试 4xx 仍抛原 `HTTPStatusError`；`create_async_client(model=...)` 记默认 model；`health()` 复用 `probe_client` + 1s 节流不泄漏主连接；`get_server_stats()` 返回 `ServerStats` dataclass。流式分块解析容忍网关终止块：`{"choices": [null]}` 或 `delta: null` 直接跳过，不再 `AttributeError`（issue #44）；`extra_body=` 原样合并引擎专属 payload 字段（浅合并，显式参数冲突时优先 — issue #49）；`code_mode=True` 透传 fusion-mlx M10 的 code_mode 字段（服务端把工具渲染成 Python stub；不传则请求与之前完全一致 — issue #54）；`chat_json()` = JSON 抽取的响应级重试（只重试不可用回复——空内容/不可解析；预算经 `attempts=` 或 `FUSION_CORE_CHAT_JSON_RETRIES`，耗尽抛 `ParseError`） |
| `ops` | `OpsEmitter`、`EmitterStats`、`OpsEmitterDependencyError` | 异步批量 ops 事件写入 PG `public.ops_events`（schema v1 按 fusion-ops migrations，issue #58；`source` CHECK 校验、INTEGER `status` 强转、`drop_counters` 背压丢弃上报）— `emit()` 永不阻塞：队列满即丢弃 + 节流计数，刷写失败丢批次 + 抖动退避重连；批量/间隔/队列上限可配；`asyncpg` 经 `[ops]` extra 惰性导入（import 零 I/O）；`connect=` 测试注入口 |
| `desensitize` | `desensitize`、`pii_classes`、`DesensitizeResult` | PII/敏感信息脱敏工具 v1（issue #56）— email/手机号/身份证/密钥（jwt、sk-、hex/b64 ≥32）/信用卡（Luhn 校验）/IP 掩码；带凭证 URL 剥离；username/tenant → 8 位 sha256 哈希令牌；硬拒绝清单（明文密码/session token/验证码答案）整样本作废（`masked=""`） |
| `parse` | `parse_llm_json`（抛 `ParseError` 不兜底）、`parse_llm_json_safe`（显式默认，default 必传 dict/list）、`parse_llm_json_lenient`（`raw_decode` 提取首个对象，扫描上限 200k）、`strip_code_fence` | LLM 输出 JSON 解析，**失败可见不静默** |
| `config` | `load_settings`（mtime 失效缓存）、`resolve_api_key`、`load_api_key`、`get_env`、`default_mlx_base_url`、`clear_cache`、`client_key`、`admin_key`、`gateway_admin_key`、`profile`、`gateway_base_url`、`service_port`、`service_data_dir` | 配置懒加载 + api_key 解析 + 缓存失效（settings 文件 mtime 变即失效）。v0.7.0 起同时是 `architecture/config-conventions.md` 的**单点解析层**（issue #31/#32）：`client_key()` 按 `FUSION_CLIENT_KEY` → `FUSION_MLX_API_KEY` → `MLX_API_KEY` 别名链解析（旧名告警）；`admin_key()` 读 `FUSION_ADMIN_KEY`（无别名链）；`gateway_admin_key()`（issue #35）按 `FUSION_GATEWAY_API_KEY` → settings.json `shell.gateway_admin_key` 解析——gateway 实际接受的那把密钥；`profile()` 读 `FUSION_PROFILE`（dev = 告警一次 + 返回 `""`，prod = 三段式 `RuntimeError`）；`gateway_base_url()` 默认 `http://127.0.0.1:11432`；`service_port(app, default)` / `service_data_dir(app, default)` 读 `FUSION_<APP>_PORT` / `_DATA_DIR`，`fusion-` 前缀先剥掉（issue #34/#36，`"fusion-rag"` 与 `"rag"` 解析一致），报错带 port-registry 注册提示 |
| `logging` | `setup_logging`、`get_logger` | 幂等日志初始化（每次 setLevel 生效，`propagate` 默认 True 不阻断 host root，区分包级 `NullHandler`），JSON 格式可选。`extra={}` 字段两种格式器均渲染（JSON 合并进顶层；文本追加 `key=value` — issue #50）；`root=True` 挂到 root logger 支持旧模式迁移（幂等） |
| `http_client` | `get_async_client`（per-loop 连接池，`OrderedDict` LRU 上限 8，驱逐只动同 loop 键）、`gateway_circuit_breaker_ok`（探活 gateway `/readyz`，H3/E4）、`with_retry`（full jitter，`disable=` + `verify_gateway=` 安全关重试交 gateway 熔断，`total_deadline=` 总预算；耗尽抛 `RetryExhaustedError`/`RetryTimeoutError`）、`close_all`、`close_all_sync`、`set_metrics_callback`、`get_metrics_snapshot`、`reset_metrics` | httpx async 客户端池 + 重试（重试码/异常单一来源 `RETRY_STATUS`/`RETRY_EXCEPTIONS`） |
| `http` | `create_app`、`install_auth`、`standard_error_handler` | FastAPI 应用工厂 + 纯 ASGI 中间件（`install_auth` 重排 `user_middleware` 使 request_id 最外层——401 带同一 id，H1/E1；SSE 不截断；认证密钥封进中间件实例不落 `app.state`；422/500 同等脱敏；白名单路径 `rstrip` 规范化）。`create_app(readiness_probe=)` 挂载 `/ready`（就绪探针，200 ready / 503 not_ready，免鉴权），与 `/health`（存活探针）并列 |
| `prompt` | `PromptManager` | prompt 模板管理（只管引擎不含领域内容，缺失目录直接抛 `FileNotFoundError`；**mtime 闸门缓存**——运行期改盘即生效（mtime 变即失效重读），`clear_cache()` 强制全刷新，E3） |
| `guard_client` | `FusionGuardClient`、`GuardVerdict`、`GuardRule`、`RedactResult`、`ChainVerification`、`AllChainsVerification`、`GuardError` + 8 个类型化子类 | **fusion-guard**（零信任动作授权守护进程）的纯 Python UDS JSON-RPC 2.0 客户端。换行帧分（`0x0A`，1 MiB 上限），默认 2 s 超时，逐调用断线重连单次重试。方法与 `guard.ping` / `guard.evaluate` / `guard.rule.list` / `guard.redact` / `guard.reveal` / `guard.confirm` / `guard.tcc.status` / `guard.tcc.events` / `guard.audit.verify` 一一对应。**拦截判定是结果而非错误**（E5）——`evaluate()` 返回 `GuardVerdict(action="block")`；RPC 错误码映射为类型化异常（`GuardUnauthorizedError` -32001、`GuardRateLimitError` -32002、`StaleEpochError` -32003 带 `caller_epoch`/`guard_epoch`、`GuardEngineError` -32010）。默认 socket `/tmp/fusion-guard.sock` 在调用时惰性从 `FUSION_GUARD_SOCK` 解析（导入即零 I/O）。上下文管理器生命周期；原生 `fg-pyo3` 仍为可选快速通道 |
| `tenant` | `TenantContext`、`current`、`set_context`、`reset`、`has_scope`、`from_mapping`、`decode_jwt_claims`、`tenant_context_from_token`、`TenantMiddleware`、`install_tenant_middleware`、`get_tenant_dep` | L1 多租户织物。`TenantContext`（frozen-slots dataclass，基于 `contextvars`）按请求作用域携带 `tenant_id`/`user_id`/`role`/`jti`/`scopes`；`TenantMiddleware` 是**失败即关闭**的 ASGI 中间件——豁免路径跳过、缺 `X-Tenant-Id` → 401、JWT `tid ≠ X-Tenant-Id` → 401、`require_jwt=True` 时缺 bearer → 401，请求期间绑定上下文，`finally` 中 `reset()`（无跨请求泄漏）。`jwt_utils` 做 base64url 解码 + `exp` 校验，**不依赖 PyJWT、不做签名校验**——真实签名校验通过 `verify_jwt` 注入钩子完成（同步或异步均可；返回 awaitable 时会被 await，阻塞型校验器不会卡住事件循环——issues #23/#24；落在 fusion-identity）。**`authenticated` 标志（issue #37）**：仅当校验过的 JWT 产出 claims 时为 `True`——消费方写 `if ctx and ctx.authenticated:` 即可，不再从可选 `role`/`jti`/`scopes` 拼证据（匿名上下文不再可能被误当成已验证）。`_JsonFormatter` 从 `current()` 自动注入 `tenant_id`/`user_id` 到日志记录。三语镜像锚点（Python 变体；Rust/Swift 变体落各自仓） |
| `prompt_registry` | `PromptVersionRegistry`、`PromptVersionRecord`、`compute_version_id`、`is_valid_version_id` | prompt 模板不可变版本化 + 重放（issue #28）。内容寻址 `version_id`（name+text 的 sha256 前 16 hex）——改动即新版本，快照只写一次，每次读取重新校验 sha256（篡改抛 `SnapshotIntegrityError`）。`render(prompt_version, **vars)` 复原与当时完全一致的 prompt 字节（与 `PromptManager` 相同 `{{var}}` 语义）；`replay(prompt_version, client)` 经注入的 `FusionMLXClient` 重跑（指向 gateway `:11432` 即集群）。存储为纯文件：`versions/<id>.txt` + `index.json`，原子写入。无新依赖 |
| `dsl_schema` | `SOCRATIC_DSL_V3_SCHEMA`、`validate_dsl`、`validate_dsl_str` | **Socratic DSL v3.0** 标准 JSON Schema（Draft 2020-12）——fusion-k12-teacher（生成）、fusion-bench（评估）、fusion-artifacts-engine（解析）、fusion-trainer（样本校验）的共享契约。强制 `meta`（id/grade/topic/visual_type/fallback_type）、`parameters`、`entities`、`pipeline` 及步骤必填字段（`step/title/formula/eval/result_unit/visual_state`）；`visual_type` 枚举 8 值（array_grid/tape_diagram/geometry_2d/isometric_3d/track_timeline/bucket_divider/data_chart/flow_card），`fallback_type` 枚举 2 值（tape_diagram/flow_card）。`validate_dsl(dict) -> bool` 与 `validate_dsl_str(str) -> tuple[bool, str]`（解析+校验，返回错误路径）。jsonschema 在校验函数内惰性导入——`import fusion_core` 保持零 I/O；装 `[schema]` extra 启用校验 |
| `mcp_registry` | `load_registry`（mtime 失效缓存）、`resolve_server`、`check_approval`、`McpServerRecord`、`ApprovalVerdict` | MCP 服务注册表——`architecture/mcp-server-registry-1029.md` 的解析层（issue #40），与 `config` 之于 config-conventions 同构。平台级单一事实来源：哪些 MCP 工具服务是 `approved`（状态生命周期 proposed → reviewed → approved → deprecated，仅 approved 可被引用）。JSON sidecar `architecture/mcp-server-registry.json`（stdlib json 零新依赖；pip 安装 / CI 环境回退到包内镜像 `fusion_core/mcp-server-registry.json`——新增服务三处 + md 表格同步改）。`check_approval(url, tool_scope)` 返回判定——**结果而非错误**（E5 模式）：URL 前缀匹配（与 cowork `Permission.matches` `url:` 语义一致，尾部斜杠归一），**最长前缀胜出**，非 approved 状态 → denied，工具 scope 精确 / `*` / `ns.*` 通配，无 URL 匹配 → `unknown`（由操作员按 URL 审批决定）。credential mode 仅为声明（`identity_issuance` / `env_ref`）——不存密钥、不联网、无 MCP 客户端、无强制默认（告警还是拦截由调用方决定）。注册表损坏 → `RegistryIntegrityError`（失败可见）。默认路径从 `FUSION_MCP_REGISTRY` 调用时惰性解析 |
| `mcp_client` | `McpToolClient`、`McpToolError`、`known_servers` | MCP 工具服务的轻量 stdio JSON-RPC 客户端（issue #42），与 `mcp_registry` 配对：注册表解析*哪些*服务存在且已审批，客户端负责*调用*。自 ai-doc-automation 纯搬迁。`known_servers()` 返回声明了 `stdio_command` 的 `proposed`/`approved` 服务的 `name -> McpServerRecord`；`McpToolClient.call_tool(tool, arguments, timeout_s=30)` 走最小 stdio JSON-RPC（initialize → `notifications/initialized` → `tools/call`），每次调用起一个进程，返回 `{"ok": bool, "text": str, "raw": result}`——**`isError` 是结果而非错误**（E5 模式）；传输/协议/超时失败抛 `McpToolError`。`stdio_command.env` 中 `env:VAR` 前缀的值在调用时从操作员环境解析——密钥永不入注册表。注册表路径走 `mcp_registry.default_registry_path()`（`FUSION_MCP_REGISTRY` 环境变量 → monorepo sidecar → 包内镜像）。仅 stdio（无 HTTP/SSE）、不写注册表；导入保持零 I/O |
| `errors` | `FusionError` | 共享错误树基类（issue #47）。类级默认 `code` / `http_status` / `remediation`，可按次抛出覆盖；结构化 `context` 构造时复制；`to_http()` 返回脱敏的 `{status, code, message, remediation, context}` 供 API 错误处理器直接用。上游失败用 `raise ... from` 包装保留异常链。替代各业务 app 私有错误树 |
| `contracts` | `TraceRecord`、`LeaseAcquireParams`、`LeaseAcquireResult`、`LeaseRenewParams`、`LeaseRevokeParams`、`DashboardEvent`、`MemoryLeaseClient` + `LeaseClientError`/`LeaseStaleTokenError`/`LeaseRevokedError` | 工厂数据契约 v1（issue #66）——跨仓数据契约，三种表示保持同步：JSON Schema 单一事实来源在 `contracts/v1/*.schema.json`（TraceRecord 智能体执行轨迹 + 训练可用性；MemoryLease supervisor 内存租约协议 acquire/renew/revoke/release；DashboardEvent 类型化 SSE 信封 `lease.state`/`eval.verdict`/`quote.calibration`），Rust serde 镜像 vendored 在 `rust/src/contracts/v1/*.rs`（全部 `deny_unknown_fields`）供 fusion-supervisor / fusion-cli 消费，Pydantic v2 镜像（`extra="forbid"`）在可选的 `fusion_core/contracts` 子包（普通 `import fusion_core` 永不导入它——保持零 I/O；需新 `[contracts]` extra，`pydantic>=2.6`）。`MemoryLeaseClient` 默认传输为 `SupervisorUdsTransport`——UDS 上换行帧 JSON-RPC 2.0 直连 supervisor 租约面（socket `FUSION_SV_SOCKET` 环境变量 → `/tmp/fusion-sv.sock`，`FUSION_SV_TOKEN` 注入为 `params.token`；issue #68）；连不上抛带路径的 `LeaseClientError`；测试仍可注入传输。单调 fencing token 校验、fail-closed 续租（丢 2 次心跳或 supervisor REJECTED 续租即 revoked）、`handle_revoke` 分发已注册的同步/异步回调。三表示同步由 `tests/test_contracts.py`（对 jsonschema 往返校验 + 无 Rust 工具链的字段比对）和 `contract_e2e` CI job 强制 |
| `proc` | `set_process_title` | 进程标题助手（issue #30）。macOS 上 `setproctitle` 是唯一可靠的改标题机制（Python.app 会覆盖 `argv[0]`）；**fail-open**——标题纯属展示，缺 `setproctitle` 只打 DEBUG 日志绝不阻断服务启动。函数内惰性导入，`import fusion_core` 保持零 I/O 且 `setproctitle` 不进 `sys.modules`；装 `[proc]` extra 启用 |

## 用法

### LLM 对话 + JSON 解析

```python
from fusion_core import create_async_client, parse_llm_json, get_logger

log = get_logger(__name__)

client = create_async_client(
    base_url="http://localhost:11434",
    api_key="...",
    model="qwen2.5-7b",
)
resp = await client.chat(messages=[{"role": "user", "content": "返回 JSON"}])
data = parse_llm_json(resp.content)  # 非法 JSON 抛 ParseError，不静默返回 {}
```

### 流式（带中途失败恢复信封）

```python
collected = []
try:
    async for chunk in client.stream_chat(messages=[...]):
        collected.append(chunk)
except StreamError as e:
    # 所有流失败路径都抛 StreamError（H4/R4）：中断 severed（e.delivered > 0）
    # 或 可重试耗尽无输出（e.delivered == 0）。不可重试 4xx 抛 HTTPStatusError（坏请求非中断）。
    log.warning("流式中断，已交付 %d 字符，续传偏移 %d", e.delivered, e.resume_offset)
```

### 端到端 deadline

```python
# total_deadline 限整个重试预算，不只单请求
resp = await client.chat(messages=[...], total_deadline=30.0)
```

### 关重试交 fusion-gateway（避免双重重试）

```python
from fusion_core import with_retry

# 当 fusion-gateway 熔断器接管重试时，关掉 core 自身重试。
# verify_gateway=True 先探活 gateway /readyz；熔断开或 gateway 不可达，
# core 回退自身重试（H3/E4——不留能力真空）。
resp = await with_retry(fn, disable=True, verify_gateway=True)
```

### FastAPI 工厂

```python
from fusion_core.http import create_app, install_auth

# cors_credentials 默认 False；"*" + credentials=True 抛 ValueError
app = create_app("my-svc", cors_origins=["https://example.com"], cors_credentials=True)
install_auth(app, api_keys=["secret"])  # request_id 自动为最外层中间件，401 也带 id
```

### 零信任 guard 客户端（fusion-guard）

```python
from fusion_core import FusionGuardClient

# 默认 socket /tmp/fusion-guard.sock；用 FUSION_GUARD_SOCK 或构造参数覆盖。
with FusionGuardClient() as guard:
    verdict = guard.evaluate("rm -rf /", caller_epoch=guard.ping()["rules_epoch"])
    if verdict.action == "block":
        # 拦截是正常判定，不是异常——查 .action（E5）。
        log.warning("被拦截：%s（风险 %s）", verdict.reason, verdict.risk_level)
    rules, epoch = guard.list_rules()
    redacted = guard.redact("my SSN is 123-45-6789")
    chain = guard.audit_verify()  # 审计/tcc/rules/dead_letter 防篡改链
```

### 嵌入

```python
resp = await client.embed("hello world", model="bge-m3")
print(resp.vector)  # 单输入 → .vector
batch = await client.embed(["a", "b"], model="bge-m3")
print(batch.vectors)  # 批量输入 → .vectors 列表
```

## 设计原则

- **纯技术零业务**：不含 K12 评分/金融阈值/医疗禁忌/DAG 节点等领域逻辑。边界模糊默认不抽入。
- **非侵入可独立**：fusion-core 可独立 `import` 不依赖任何 fusion-* 项目。
- **失败可见不兜底**：`parse_llm_json` 抛错而非返回空 dict；client 失败抛异常而非返回空 content；`get_server_stats` 失败抛异常不返回 `{}`。
- **测试可隔离**：`-m 'not integration'` 跳过真实引擎测试；集成 fixture 记录 `was_running`，仅停自己启动的引擎。

## 边界声明 —— 集群能力归 fusion-gateway

fusion-core 是**单进程单引擎客户端库**，不是集群治理面。PRD §0.2 四铁律（纯技术零业务 / 非侵入可独立 / 失败可见不兜底 / 测试可隔离）划定边界。下列集群级能力**已在 fusion-gateway（Go，:11432）实现并上线，core 不重建**（重建即重复 + 违反"纯技术零业务"）。core 侧只做"避免与 gateway 行为冲突"的最小修复。

| 能力 | gateway 实现 | core 侧动作 |
|------|-------------|-----------|
| 端点注册表 / 路由 / 故障转移 | `discovery`（节点注册/健康/驱逐）+ `router/engine` | `default_mlx_base_url()` 读 `FUSION_MLX_URL`，指向 gateway 即多节点 |
| 熔断器 | `router/circuit_breaker.go:CircuitBreaker` | `with_retry(disable=True)` 关 core 重试，交 gateway 熔断，避免双重重试 |
| 每端点并发度闸门 | `router/engine.go:MaxConcurrent` | core 连接池不叠加并发上限 |
| 模型注册表 model→endpoint | `router` 按 model 路由 | 调用方传 model，gateway 解析端点，core 不持拓扑 |
| 指标埋点 Prometheus | `observability/metrics`（circuitBreakerState/Trips、routeDecisions、requestDuration、requestTotal） | core 不重复埋点（`http_client` metrics 回调保留供单进程场景） |
| Agent 调度（槽位/队列/取消） | 路由层并发治理 | 调度属业务编排，归 fusion-cowork / agent-studio |

**多节点接入**：`export FUSION_MLX_URL=http://<gateway-host>:11432/v1`，core 即打到 gateway，gateway 负责路由到集群节点。core 自身永远是单 `base_url` 视角。

详见 `../audit/fusion-core-audit-report-0824.md` §六 落地状态。

## 迁移指引（自建客户端 → fusion-core）

仍用裸 `httpx` 直连 MLX（无重试/超时/指标）的项目：`fusion-health`、`fusion-science`、`fusion-rag`、`fusion-simulation`、`fusion-code-modelization`、`fusion-security`、`fusion-trainer`。

迁移步骤（每项目独立 PR，见 `architecture/venv-fix-0823.md` §5）：

1. `httpx.AsyncClient.post(.../chat/completions)` → `create_async_client(...)` + `await client.chat(...)`
2. 自建 `_parse_json` → `parse_llm_json`（失败抛错，不兜底 `return {}`）
3. 不传 base_url 即用 fusion-core 默认 `localhost:11434/v1`（与 fusion-mlx `start.sh` 实际端口对齐，非网关）
4. 静默降级 `return LLMResult(content="", error=...)` → 抛错（治审计 D-H3 静默失败）

```python
# 迁移前（health llm_gateway.py 静默失败）
try:
    resp = await client.post(f"{url}/chat/completions", ...)
    return LLMResult(content=resp.json()["choices"][0]["message"]["content"])
except Exception as e:
    return LLMResult(content="", error=str(e))  # 静默！下游按空继续

# 迁移后
from fusion_core import create_async_client

self._client = create_async_client(base_url=url, api_key=key, model=model)
result = await self._client.chat(messages=messages)  # 失败抛异常
return LLMResult(content=result.content, model=result.model)
```

## PRD §7.1 验收对照（实测，非声明）

| 验收项 | 状态 | 实测依据 |
|--------|------|----------|
| `import fusion_core` 不触发任何 I/O（不读 env/文件/连接） | ✅ 达标 | `mlx_client` 删除模块级 `os.environ.get`，运行时调 `default_mlx_base_url()`；`tests/test_config.py::TestImportTimeIsolation` 用 env-get spy 守护 |
| grep 源码无 `or {}` / `or []` / `or ""` 静默兜底 | ✅ 达标 | `resolve_api_key` 删 `or ""`；`get_server_stats` 失败抛错不 `return {}` |
| LLM 客户端不含重试逻辑（单一职责） | ✅ 达标 | `mlx_client.chat` 路由 `http_client.with_retry`；重试码/异常单一来源 `RETRY_STATUS`/`RETRY_EXCEPTIONS` |
| 集成测试访问 11434（PRD §7.1） | ✅ 达标 | `DEFAULT_MLX_PORT = 11434`，对齐 fusion-mlx `start.sh`；集成 fixture `was_running` 不误杀用户引擎 |
| CORS `*`+credentials 拒绝 | ✅ 达标 | `create_app(cors_origins=["*"], cors_credentials=True)` 抛 `ValueError`；credentials 默认 False |

## 测试

```bash
pytest tests/ -m "not integration"   # 单元：393 passed, 1 skipped（环境相关）
pytest tests/ -m integration          # 真实 fusion-mlx 引擎：7 passed, 0 skipped
ruff check . && ruff format --check . # lint clean
```

## 文档

- [English](README.md)
- 模块参考：[`docs/`](docs/) —— 各模块 API 签名、参数、返回、异常、示例
- 审计：`../audit/fusion-core-audit-report-0824.md` —— 28 发现，21 core 内修复 + 7 边界声明
- PRD：`../architecture/fusion-core-prd-0823.md`

## 相关

- 修复方案：`../architecture/venv-fix-0823.md` §5（客户端推广）
- 审计：`../audit/fusion-audit-all-report.md` 第四章 Q1
- 生产商用评审：`../audit/fusion-core-audit-result-product-0827.md`
- License：[Apache-2.0](LICENSE)
