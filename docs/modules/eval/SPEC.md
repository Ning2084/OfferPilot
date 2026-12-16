# 模块规格：评测（eval）面板 + 原义评测路径

> 状态：**可视化已落地**（2026-12-14）；**原义评测路径收口中**（2026-12-16 Phase 2–3）  
> 提案：`docs/proposals/20261214-eval-panel-visualization-proposal.md`、`docs/proposals/20261216-sop-literal-acceptance-gap-close-proposal.md`  
> 依据：架构 SOP §11 / §13.1 `/eval`；开发 SOP §9 / §10.1 评测面板

---

## 1. 一句话目标

1. `/eval` 可视化展示报告（已交付）。  
2. **默认**评测路径对齐 SOP：RAG = ragas→LLM judge（失败不算过）；Agent = 完整图三档 + 真实故障熔断；CI 硬卡四项 RAG + Agent 门槛。

## 2. 范围

### 2.1 范围内（面板 · 已交付）

| 项 | 说明 |
| --- | --- |
| 路由 `/eval` | `EvalPage`：图表化展示最近报告 |
| 触发评测 | 套件选择 + `POST /api/eval/run` |
| 拉报告 | `GET /api/eval/report?suite=` |
| 可视化 | KPI、三档、RAG 四指标、门槛、压缩/缓存、历史曲线 |

### 2.2 范围内（原义评测 · Phase 2–3）

| 项 | 说明 |
| --- | --- |
| RAG 默认评委 | 默认 ragas；失败则固定 LLM judge；再失败 → `pass=false`（禁止静默启发式当 pass） |
| RAG 四指标入 gate | recall / faithfulness / relevancy / precision |
| Agent 默认臂 | `arm_c_mode=graph`；超时可「抽样全图 + 全量 tool」双报告 |
| 三档 | A 真 LLM；B 真 retrieve；C 完整图；可量化增益 |
| 故障 | 真实工具失败 → 熔断/降级+缺口 |
| CI | `OP_EVAL_STRICT=1` + ruff/mypy/pytest |

### 2.3 非目标

- 新增前端图表库依赖  
- LangSmith 嵌入 / 实时会话大盘  
- 用启发式分数冒充 `metric_source=ragas`

## 3. 用户流程

1. 登录 → 侧栏「评测面板」  
2. 选择套件 → 查看最近报告可视化；若无报告则空态  
3. 点击「开始评测」→ loading → 刷新 KPI / 柱状 / RAG 条  
4. （可选）压缩 demo / 查看缓存击中说明  

## 4. 页面结构

| 区块 | 内容 |
| --- | --- |
| 顶栏 | 标题、套件、运行按钮、generated_at、整体 pass、metric_source |
| KPI | 任务成功率(C)、工具准确率、调用次数、平均轮次、延迟、降级率 |
| 三档 | A / B / C 成功率条形对照 + comparison.note |
| RAG | 四指标进度条 + SOP 门槛标注 + 平均 hits |
| 观测 | 压缩比 / 缓存 |
| 明细 | 可折叠 JSON 或简表 |

## 5. API 契约（复用）

| 方法 | 路径 | 用途 |
| --- | --- | --- |
| POST | `/api/eval/run` | `{ suite, save }` → 完整报告 + `compress_cache` |
| GET | `/api/eval/report` | `?suite=` → 最近报告 + `compress_cache` |
| GET | `/api/eval/history` | `?suite=&limit=` → 趋势点序列 |
| GET | `/api/resilience/status` | `compress.cache` hit/miss |
| POST | `/api/resilience/compress/demo` | 压缩比 + 可逆取回 + cache |

## 6. 验收清单

### 面板（已勾）

- [x] 有报告时主视图为可视化，而非大块 JSON  
- [x] Agent 三档与工具准确率/次数可见  
- [x] RAG 四指标与门槛状态可见  
- [x] 压缩 Demo + 缓存击中率  
- [x] 历史 sparkline（≥2 份报告）  
- [x] 空态 / 运行中 / 错误态可用  
- [x] 不新增 npm 图表依赖  

### 原义默认路径（Phase 2–3）

- [x] 默认评委链 ragas→LLM→deterministic_judge（禁止 unlabeled heuristic pass）  
- [x] 四指标均入 CI gate  
- [x] 默认 `arm_c_mode=graph`  
- [x] 故障用例走真实熔断/降级  
- [x] CI 含 ruff + mypy + pytest  
- [x] 报告字段含诚实 `metric_source` / `arm_c_mode`

## 7. 确认记录

- 2026-12-14：采纳可视化；缓存 B；压缩 Demo B；做历史曲线。  
- 2026-12-16：采纳原义收口；默认 = 验收；Phase 2–3 改评测算法默认路径。
