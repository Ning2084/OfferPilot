# SOP 修订与阈值留档（交付物 D5）

对照架构 SOP §17.3「本 SOP 的更新版本（记录阈值调整与踩坑结论）」。  
本文为**活文档**：每次改评测门槛、熔断/压缩阈值或验收口径时追加一行。

## 修订记录

| 日期 | 变更 | 原因 | 前后对比 |
|------|------|------|----------|
| 2026-12-16 | 确立「默认路径 = 验收路径」；#10 ❌、#8/#11/#12 🟡 | 对照 cankao 原义，旧对照表过宽 | 见 `docs/SOP实现对照.md` |
| 2026-12-16 | 纠正「CI soft」过时表述 | workflow 已 `OP_EVAL_STRICT=1`，但评的是启发式/tool 臂 | `docs/ops/sop-final-acceptance-gap.md` |
| 2026-12-16 | 收口提案确认：Phase 0→5；RAG 默认 ragas→LLM；Agent 默认 graph | 用户确认三项 | `docs/proposals/20261216-sop-literal-acceptance-gap-close-proposal.md` |
| 2026-12-16 | Phase 1 落地：画像 schema/模板摘要/reflect/注入/检索 hint | SOP #10 原义 | `memory/profile_schema.py` 等 |
| 2026-12-16 | Phase 2：RAG 默认评委链 + 四指标 gate；relevancy/precision 初值 0.50 | CI 无 Key 时 deterministic 过门 | `eval/rag_eval.py` |
| 2026-12-16 | Phase 3：Agent 默认 graph；真实熔断故障；C−A 增益门；CI 抽样 10 | A=B=C=1.0 不可过门 | `eval/agent_eval.py` |
| 2026-12-16 | Phase 4：压缩默认 ≥40% + 可逆单测；headroom no-op→structured | transformers 可选 | `tests/test_compress_ratio.py` |
| 2026-12-16 | Phase 5：D2 Demo 剧本；D3–D5 对照收口；对照表全 ✅ | 默认=验收 | `demo-mainline.md` 等 |
| 2026-12-16 | Phase 5：D2 Demo 剧本；D3–D5 对照收口；对照表全 ✅ | 默认=验收 | `demo-mainline.md` 等 |
| — | C−A 最小增益 | 0.05（A≥0.99 时强制） | `OP_EVAL_MIN_GAIN_C_A` |
| 2026-12-17 | LangSmith 接线：启动配置 + 图 metadata + `@traceable(chat_completions)` | SOP §11.6 可观测 | `observability/langsmith_setup.py`；无 Key 强制关 |

## 当前门槛（初值，待 Phase 2–3 收紧后更新）

| 指标 | 初值 | 调整时机 |
|------|------|----------|
| context_recall | ≥ 0.75 | 评委切换后若系统性偏低，先改检索再动阈值 |
| faithfulness | ≥ 0.80 | 同上 |
| answer_relevancy | ≥ 0.50（Phase 2 初值；目标抬至 0.70） | 确定性评委下检索信噪偏低，先入门再抬 |
| context_precision | ≥ 0.50（Phase 2 初值；目标抬至 0.70） | 同上；改阈值须留本表 |
| task_success_rate | ≥ 0.80 | — |
| tool_call_accuracy | ≥ 0.85 | — |
| C−A 最小增益 | Phase 3 设定初值 | 防三档全 1.0 |
| 压缩比 | ≥ 0.40 | Headroom 默认可调用后测 fixture |

## 踩坑结论（持续追加）

| # | 坑 | 结论 |
|---|----|------|
| 1 | CI 绿 ≠ SOP 完成 | 必须看 `metric_source` / `arm_c_mode` |
| 2 | 摘要 `text[:500]` | 截断 ≠ 重压缩；Phase 1 禁止当最终摘要 |
| 3 | 故障用例构造 degraded | 测不到真实熔断；Phase 3 改真注入 |

## 与 cankao SOP 关系

- 事实来源仍以 `cankao/` 两份 SOP 为准。
- 本文件记录**本仓库实施过程中的阈值与口径偏离及回收**，不替代 cankao 正文。
