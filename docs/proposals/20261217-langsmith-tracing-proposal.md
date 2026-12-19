# 提案：LangSmith 节点级追踪接线

## 背景与目标

`cankao` 架构 SOP §2.1 / §11.6、开发 SOP §11 要求用 **LangSmith** 记录每节点输入输出、延迟、token。  
当前仅有图内 `node_trace` + SSE Trace 轨 + `TraceEvent` 落库；`docs/ops/api-keys.md` 将 LangSmith 标为「尚未接线」。

**目标**：在**有 Key 时默认开启**、无 Key 时零开销关闭；聊天图 / 任务图 / LLM HTTP 调用可在 LangSmith 项目中看到 run 树。

## 使用场景（必须具体）

1. 本地调试：工作台发一句 → LangSmith 看到 `load_profile → … → generate → reflect_write` 树与耗时。  
2. 故障定位：答案差时先看检索节点 IO，再看 `chat_completions` 的 prompt/completion。  
3. 评测对照：`agent_eval` 完整图臂跑用例时带 `tags=["eval"]`，可按 tag 过滤。  
4. 运维：`GET /api/llm/status`（或等价）返回 `langsmith.enabled / project`，工作台可显示「追踪已开」。

## 拟采用方式（怎么用、落在哪一层）

### 为何不能只靠环境变量

图编排是 LangGraph（可被 LangSmith 自动捕获），但 **LLM 走 `services/llm.py` 的 httpx**，不是 `ChatOpenAI`，环境变量 alone **不会**自动出现 token/latency 的 LLM span。因此：

| 层 | 做法 |
|----|------|
| 启动 | `observability/langsmith.py`：读配置 → 写齐 `LANGSMITH_*` / 兼容 `LANGCHAIN_TRACING_V2` → 无 Key 则强制 tracing off |
| 依赖 | `pyproject.toml` 增加 `langsmith`（主依赖，体积小；无 Key 时不发网） |
| 图调用 | `chat` / `invoke_task` / `agent_eval` 的 `config` 增加 `run_name`、`tags`、`metadata`（`user_id`/`thread_id`/`skill`） |
| LLM | `chat_completions`（及同类入口）用 `@traceable(name="chat_completions", run_type="llm")` 包一层；tracing 关闭时装饰器 no-op |
| 配置 | `Settings`：`langsmith_tracing`、`langsmith_api_key`、`langsmith_project`、`langsmith_endpoint`（可选） |
| 文档 | `.env.example`、`docs/ops/api-keys.md`；去掉「尚未接线」 |
| 状态 | meta/llm status 增加 `langsmith: { enabled, project, has_key }` |

### 环境变量（对齐 cankao）

```bash
LANGSMITH_TRACING=true          # 或 LANGCHAIN_TRACING_V2=true
LANGSMITH_API_KEY=lsv2_...
LANGSMITH_PROJECT=offerpilot    # 建议默认
# LANGSMITH_ENDPOINT=           # 自建/代理时可选
```

无 `LANGSMITH_API_KEY` 时：即使 `TRACING=true` 也 **不启用**（打 startup warning），避免半开状态。

### 不改动的边界

- **不**嵌入 LangSmith iframe / 前端大盘（eval SPEC 非目标仍成立）。  
- **不**替代现有 SSE `node_trace` / `TraceEvent`（双轨并存：本地 UI + 云端观测）。  
- **不**强制 CI 依赖 LangSmith Key。  
- **不**在本提案内改 RAGAS / 画像逻辑。

## 产出物 / 验收标准

- [ ] 配置了 Key + `LANGSMITH_TRACING=true` 后，一次 `/api/chat` 流式对话在 LangSmith 出现对应 project 的 run（含图节点）。  
- [ ] 同次对话中可见 `chat_completions`（或等价）LLM span。  
- [ ] 无 Key 时服务正常启动，tracing 关闭，无报错。  
- [ ] `.env.example` + `api-keys.md` 可照抄配置。  
- [ ] `/api/llm/status`（或健康扩展）能读到 tracing 开关状态。  
- [ ] 修订日志追加一行：LangSmith 接线完成。

## 边界与非目标

- 不做按用户的多租户 LangSmith workspace 隔离。  
- 不做生产级 PII 脱敏策略（可后续：metadata 只传 id，不传简历全文；本期对 LLM 入参按现状上报，与调试目标一致）。  
- 不把「可追溯」验收改成只认 LangSmith、废弃 `node_trace`。

## 风险与备选

| 风险 | 缓解 |
|------|------|
| 简历/对话明文进云端 | 文档标明；默认 project 名本地专用；可后续加 redact |
| httpx LLM 与图 run 父子关系弱 | 同 thread 用 metadata 关联；图内 `@traceable` 尽量挂在同一 context |
| 依赖版本与 langchain-core | 锁 `langsmith` 与现有 `langchain-core` 兼容范围 |

备选（若不愿加 `@traceable`）：只开 LangGraph 自动追踪——**不采纳**，因 SOP 明确要 token/延迟，httpx 路径会永久缺 LLM span。

## 待用户确认项

1. 是否采纳本方案并实现？→ **是（2026-12-17 采纳并实现）**
2. 默认 `LANGSMITH_PROJECT=offerpilot` 是否可接受？→ **是**
3. 是否同意：**无 Key 时强制关闭 tracing**（即使 TRACING=true）？→ **是**
4. 是否同意本阶段 **不做** 前端嵌入 LangSmith、**不做** PII 脱敏？→ **是**

## 实现记录

- `offerpilot/observability/langsmith_setup.py`：`configure_langsmith` / `graph_run_config` / `langsmith_status`
- `services/llm.py`：`@traceable(name="chat_completions", run_type="llm")` + usage 挂载
- 图入口：`api/chat.py`、`graph/invoke_task.py`、`eval/agent_eval.py`、`api/resume.py` 改写确认
- 启动：`main.py`；状态：`GET /api/llm/status` → `langsmith`
- 文档：`.env.example`、`docs/ops/api-keys.md`、`sop-revision-log.md`
