# cankao 两份 SOP 最终验收差距清单

对照：`cankao/OfferPilot_项目架构设计SOP.md` §2.2 / §15 / §17.3、`cankao/OfferPilot_Development_SOP.md` §7–9 / §12。  
更新日期：2026-12-16（Phase 0–5 收口后）。  
提案：`docs/proposals/20261216-sop-literal-acceptance-gap-close-proposal.md`。

## 结论

| 口径 | 状态 |
|------|------|
| 分期 P1–P5 演示可用 | ✅ |
| SOP 原义最终验收（默认=验收） | ✅ |

## 已关闭缺口

| # | 原缺口 | Phase | 默认路径证据 |
|---|--------|-------|--------------|
| 10 | 画像 schema/摘要/reflect/注入/检索 | 1 | `memory/*`、`docs/ops/profile-acceptance.md` |
| 12 | 非 RAGAS 默认；只卡 2 指标 | 2 | `rag_eval` 评委链 + 四 gate；CI quality |
| 11 | tool 臂；构造故障；无增益 | 3 | 默认 graph；真实熔断；gain 门 |
| 8 | ≥40% 未证 | 4 | `tests/test_compress_ratio.py` |
| D2–D5 | 剧本/报告/演练/修订 | 5 | `docs/ops/*` |

## CI（现行）

| 项 | 事实 |
|----|------|
| `OP_EVAL_STRICT` | `1` |
| Agent | 默认 `graph`；`OP_EVAL_MAX_NORMAL=10` 抽样；超时双报告 |
| RAG | 默认 ragas→LLM→deterministic_judge；四指标 |
| Quality | ruff + mypy(memory) + pytest |

## 残余诚实备注（非阻塞）

- relevancy/precision 门槛初值 0.50（目标抬至 0.70，改前写修订日志）。
- 无 Key / 无 transformers 时指标源与压缩 provider 须诚实标注。
