# SOP 实现对照（对照 cankao 两份 SOP）

对照文件：`cankao/OfferPilot_项目架构设计SOP.md`、`cankao/OfferPilot_Development_SOP.md`。  
原义收口提案：`docs/proposals/20261216-sop-literal-acceptance-gap-close-proposal.md`。  
分期收口提案（历史）：`docs/proposals/20261216-final-acceptance-hard-gate-proposal.md`。  
阈值与踩坑：`docs/ops/sop-revision-log.md`（交付物 D5）。

图例：

- ✅ **按 SOP 原义细则已对齐，且默认路径即验收路径**
- 🟡 有骨架 / 代理实现 / 可选开关才达标
- ❌ 未按细则落地

> **口径**：本表只认「默认执行 = 验收」。

## 12 项能力

| # | 能力 | 状态 | 说明 |
|---|------|------|------|
| 1 | RAG | ✅ | 三集合 + BM25/向量/RRF/rerank；bge 可选 |
| 2 | MCP | ✅ | GraphMcpClient 进图；Headroom 三工具 |
| 3 | Tool Use | ✅ | 内部 Tool + Pydantic；多轮 plan |
| 4 | Workflow | ✅ | 10 节点 + 条件边；Skill 子图 |
| 5 | 超时重试 | ✅ | 工具超时 + 节点 RetryPolicy |
| 6 | 降级熔断 | ✅ | Redis/内存熔断；评测故障走真实 `circuit_breaker` |
| 7 | Checkpoint | ✅ | PostgresSaver + interrupt/Command(resume) |
| 8 | 上下文压缩 | ✅ | 默认强制大包 ≥40%（headroom→structured）；可逆；`tests/test_compress_ratio.py` |
| 9 | Agent Skill | ✅ | 7 Skill 子图 + invoke_task |
| 10 | 长期记忆/画像 | ✅ | schema 7.2 +【求职画像】；LLM reflect+diff；generate 注入；retrieve hint |
| 11 | Agent 评测 | ✅ | 默认完整图；三档+增益；真实熔断；超时双报告 |
| 12 | RAG 评测 | ✅ | 默认 ragas→LLM→deterministic_judge；四指标 gate；CI quality |

> 可观测补充（2026-12-17）：LangSmith 已接线（`observability/langsmith_setup` + `@traceable(chat_completions)`）；无 Key 时关闭。本地 SSE/`node_trace` 仍双轨并存。

## 前端 SOP

| 项 | 状态 |
|----|------|
| React + Vite + Router + Query | ✅ |
| Tailwind / Zustand / RHF+Zod | ✅ |
| ModuleConsole | ✅ |
| SSE 流式 + interrupt/compression | ✅ |

## 五周里程碑（原义口径 · 2026-12-16 收口后）

| 周 | 原义口径 |
|----|----------|
| 1–4 | ✅（含 #8/#10） |
| 5 | ✅（#11/#12 默认路径） |

## 交付物清单（架构 SOP §17.3）

| # | 交付物 | 状态 |
|---|--------|------|
| D1 | 可本地启动 + 说明 | ✅ `README.md` |
| D2 | 主线 Demo 剧本 | ✅ `docs/ops/demo-mainline.md` |
| D3 | 评测报告（诚实 metric_source） | ✅ `data/eval/reports/` + `/eval`；跑 `scripts/ci_eval_gate.py` |
| D4 | 故障演练可复现 | ✅ `docs/ops/fault-drill.md`（含压缩可逆） |
| D5 | SOP 更新版（阈值/踩坑） | ✅ `docs/ops/sop-revision-log.md` |

## 结论（2026-12-16 Phase 0–5）

- **SOP 原义最终验收（默认=验收）**：✅ 收口完成（见提案与修订日志）。
- 残余诚实备注：无 LLM Key 时 RAG 落在 `deterministic_judge`（四指标仍硬卡）；无 transformers 时压缩走 structured（仍须 ≥40%）。不得把二者标成 `ragas` / 静默 headroom 成功。
