# 提案：评测面板可视化展示

## 背景与目标

SOP 将 `/eval` 定义为「指标表 + 三档对照（演示用）」；开发 SOP 进一步写明「四指标曲线、三档对照、压缩比统计」。当前后端已有 `POST /api/eval/run`、`GET /api/eval/report`，以及 Agent 五指标骨架 + RAG 启发式四指标；前端 `EvalPage` 仅 JSON dump，演示与答辩可读性不足。

**目标**：在**不扩展评测算法 / 不接 CI / 不加图表库依赖**的前提下，把已有报告做成可视化展示页。

## 使用场景

- 演示：打开 `/eval` → 看 KPI 卡片、三档柱状对照、RAG 四指标条 → 可选「开始评测」刷新。
- 答辩：一眼看出工具准确率、任务成功率、门槛是否过线；RAG 四指标与 SOP 阈值对比。
- 观测补充：在报告侧或现有 resilience 接口上展示压缩比 / 缓存可逆取回是否可用（见边界）。

## 拟采用方式

### 数据源（只读复用，不改评测语义）

| 区块 | 字段来源 |
| --- | --- |
| Agent KPI | `agent.metrics`：`task_success_rate_C`、`tool_call_accuracy`、`avg_rounds`、`degraded_rate`、`latency_p50_ms` |
| 工具调用次数 / 成功率 | 由 `agent.cases[].C.tool_ok` 汇总：调用次数 = cases 数；成功率 ≈ `tool_call_accuracy` |
| 三档对照 | `agent.comparison`（A / B / C） |
| RAG 四指标 | `rag.metrics` + `thresholds_sop` / `gates` |
| RAG 命中次数 | `rag.cases[].hits` 均值 / 合计 |
| 门槛灯 | `agent.gates` / `rag.gates` + `pass` |
| 压缩比 | 可选：调用已有 `POST /api/resilience/compress/demo` **仅作演示展示**，或只读展示配置（`/api/meta` resilience）；**不伪造历史曲线** |
| 缓存击中率 | 现状：`compress_store` **未记 hit/miss**。本轮展示策略见「待确认」 |

### 前端展示结构（`/eval`）

1. **顶栏**：套件选择（all / agent / rag）+「开始评测」+ 最近 `generated_at` / pass 徽章  
2. **KPI 行**：任务成功率 · 工具调用准确率 · 工具调用次数 · 平均轮次 · 延迟 P50 ·（可选）熔断触发率  
3. **三档对照**：A 纯 LLM / B 单 RAG / C 全工具 — CSS/SVG 水平或垂直条（相对 0–1）  
4. **RAG 四指标**：faithfulness / answer_relevancy / context_precision / context_recall — 条形 + SOP 门槛线标注  
5. **观测条（轻量）**：压缩目标比、最近一次 demo 压缩比（若启用）、缓存说明  
6. **明细折叠**：保留 JSON / 用例表（可选简表），方便排障  

实现手段：纯 CSS + 少量 SVG/div 进度条，**不新增 recharts 等依赖**；样式对齐现有 `index.css` 变量。

### 后端

- **默认零改动**：只消费现有 report JSON。  
- **若采纳「缓存击中率」真值**：需给 `compress_store` 增加内存计数（hit/miss）并在 report 或 meta 暴露只读字段——属极小观测补丁，仍不算评测算法扩展；未确认则前端显示「暂无计数 / 可逆缓存已启用」。

## 产出物 / 验收标准

- [ ] `/eval` 不再以大块 JSON 为主视图；KPI + 三档 + RAG 四指标可视化可读  
- [ ] 门槛过/未过有明确状态（对齐 `gates` / SOP 阈值文案）  
- [ ] 「开始评测」仍走现有 API，刷新后图表更新  
- [ ] 无报告时空态提示清晰  
- [ ] 不新增 npm 图表库；不扩大评测集 / RAGAS / CI 范围  

## 边界与非目标

- **仅可视化**：不重写 `agent_eval` / `rag_eval` 算法；不上正式 RAGAS；不做历史多日曲线（除非已有多份 report 文件且确认要扫目录做简易趋势）  
- 不做 LangSmith 嵌入、不做实时会话埋点大盘  
- 不改鉴权与其它业务模块  

## 风险与备选

- 样例数据三档成功率可能都为 1.0，柱状图对比不明显 → UI 仍展示数值 + note，不强行「造差距」  
- 缓存击中率无后端计数 → 见待确认；备选为文案说明 + 压缩比 demo  

## 待用户确认项

~~已确认（2026-12-14）：1 采纳；2 B 缓存计数；3 B 压缩 Demo；4 做历史曲线。~~

### 落地摘要

- `compress_store.cache_stats()` + resilience status / demo / eval report 暴露  
- `GET /api/eval/history` 扫描报告做趋势点  
- `EvalPage`：KPI、三档条、RAG 四指标、压缩/缓存、SVG sparkline、可折叠 JSON  
