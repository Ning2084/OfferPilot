# 提案：SOP 原义验收收口（#8 / #10 / #11 / #12 + 交付物）

## 背景与目标

上一轮对照 `cankao` 两份 SOP 的结论：三项（画像 / Agent 评测 / RAG 评测）有骨架与 CI 入口，但按验收细则 **#10 未达标**；**#11/#12 为可过门的代理评测**，不是 SOP 原义的 RAGAS / 完整图三档对照；Headroom（#8）默认路径未证明压缩比 ≥40%。仓库对照文档标 ✅ 偏乐观。

**目标**：把「默认执行路径」对齐为「SOP 验收路径」；交付物清单五条全部可演示、可复现、可归档。

**完成定义（一句话）**：默认本地/CI 一条命令即可：RAGAS（或固定 LLM 评委）四指标过门槛 + Agent 完整图三档拉开增益 + 真实熔断故障用例通过 + 画像 schema/摘要注入/检索驱动可演示 + Headroom 默认路径压缩比达标；并交付 SOP 修订版与故障演练实录。

## 使用场景

- 答辩/验收：不额外开 `OP_EVAL_*` 豁免开关也能按原义过门。
- 演示：新会话复述上次进展；改画像后同问答案与检索变化。
- 工程：CI 绿 = 真门槛，而非启发式刷分。

## 拟采用方式（怎么用、落在哪一层）

| Phase | 主题 | 主要落点 |
|-------|------|----------|
| 0 | 口径冻结 | `docs/SOP实现对照.md`、`docs/ops/sop-final-acceptance-gap.md`、本提案 |
| 1 | #10 画像 | `memory/`、`reflect_write`、`generate`、`retrieve`、`api/profile` |
| 2 | #12 RAG 评测 | `eval/rag_eval.py`、`ci_eval_gate.py`、deps、CI |
| 3 | #11 Agent 评测 | `eval/agent_eval.py`、熔断真实注入、CI |
| 4 | #8 Headroom | `context_compress`、`headroom_bridge`、CI/依赖默认、面板 |
| 5 | 交付物收口 | Demo 剧本、报告归档、fault-drill 实录、SOP 修订章 |

原则：**先改文档口径 → 再改默认路径 → 再收紧 CI**；禁止「CI 绿了但 metric_source=heuristic / arm_c=tool」继续宣称完成。

## 产出物 / 验收标准

- [ ] #10：schema 7.2 + 模板摘要 + LLM reflect + 注入 system + retrieval hint；新会话复述 + 画像分异可验收
- [ ] #12：默认 RAGAS/固定评委；四指标入 gate；ruff+mypy+pytest 进 CI
- [ ] #11：默认完整图；A＜B＜C 可量化；故障走真实熔断/降级
- [ ] #8：默认路径可测压缩比 ≥40% + 可逆取回
- [ ] 交付物 D1–D5 齐全（启动说明已有；其余补齐）

## 边界与非目标

- **不**重做业务六模块 CRUD/Skill 注册（已可用）。
- **不**为刷分改评测集答案到「永远 1.0」；可调检索/提示，阈值改动必须留档。
- **不**在本提案扩大新业务页；评测面板只读增强字段即可。
- 无 DeepSeek Key 的环境：评测 CI 可用固定 mock 评委或跳过 LLM 门（须在修订记录写明），但**不得**把启发式结果标成 `ragas`。

## 风险与备选

| 风险 | 预案 |
|------|------|
| RAGAS / 评委分数抖动 | 固定模型与温度；阈值取多轮均值；改动写 SOP 修订 |
| 完整图评测过慢/不稳 | CI 可抽样 10 条全量图 + 全量 tool 对照；本地全量 30 |
| Headroom 未装 transformers 压不动 | 默认 `uv sync --extra headroom` 或 CI 装 extra；测固定 fixture |
| 画像 LLM 抽取出噪 | 只会话收尾写；字段白名单；冲突进 events |

## 待用户确认项

1. 是否按本提案 **Phase 0→5** 顺序执行？（推荐）→ **是（已确认）**
2. RAG 默认评委：优先 **ragas**，失败再 **固定 LLM judge**，禁止静默当 pass——是否同意？→ **是**
3. Agent CI：默认 `arm_c_mode=graph`；若超时是否允许「CI 抽样全图 + 全量 tool」双报告？→ **是**
4. 确认后是否立刻从 **Phase 0 文档修正** 开工？→ **按方案执行（进行中）**

额外约束（用户 2026-12-16）：每完成一个 Phase 对照最终验收复查；**满足且以默认方式执行**，不把验收做成非默认开关。

---

## 清晰实现步骤（执行清单）

### Phase 0 — 口径冻结（先文档，约 0.5 人日）

| 步 | 动作 | 改哪些 | 验收 |
|----|------|--------|------|
| 0.1 | 对照表改诚实状态 | `docs/SOP实现对照.md`：#10 ❌；#8/#11/#12 🟡；注明默认 heuristic/tool | 文案与代码一致 |
| 0.2 | 作废过时「CI soft」 | `docs/ops/sop-final-acceptance-gap.md` 改为 STRICT=1 +「启发式≠RAGAS」 | 与 `.github/workflows/ci.yml` 一致 |
| 0.3 | 增加模块/能力 SPEC 缺口页（可选但推荐） | `docs/modules/memory/SPEC.md`（新建）、更新 `docs/modules/eval/SPEC.md` 非目标→目标 | 后续编码有契约 |
| 0.4 | 根 SOP 预留「修订记录」空章 | 根目录或 `docs/` 一份更新版索引，指向阈值/踩坑（D5 骨架） | 交付物 D5 有落点 |

**本 Phase 完成标准**：任何人打开对照文档不会再误判 #10–12 已按原义完成。

---

### Phase 1 — #10 长期记忆与画像（约 2–3 人日）

| 步 | 动作 | 改哪些 | 验收 |
|----|------|--------|------|
| 1.1 | 对齐 schema 7.2 | `models`/`schemas`/`profile_store`/`api/profile`：`target_roles`、`skills` 熟练度、`years`、`education`、`location_pref`、`salary_expect`、`constraints`、`stage`、`rejected_directions`、`pending`、`updated_at`；旧字段兼容迁移/映射 | GET/PATCH 读写齐全 |
| 1.2 | 摘要模板 300–500 字 | `build_user_summary` → 固定 `【求职画像】` 模板；超 500 走重压缩（规则或 LLM），**禁止** `text[:500]` 当最终摘要 | 长度与模板稳定 |
| 1.3 | reflect_write 原义 | `reflect_write` 节点：会话收尾 LLM 抽增量 → 与 Store core **diff** → 冲突旧值写 `events` → 覆盖 core + 重渲染 summary；保留「只收尾写」 | 单元测：冲突进 events |
| 1.4 | 摘要注入生成 | `generate.py` system 注入 `profile_summary`；Skill 关键路径同样可读 | 同问无画像 vs 有画像答案不同 |
| 1.5 | 画像驱动检索 | 实现 `build_retrieval_hint`；`retrieve.py` 用 must_roles / city / level / downweight；应届展开校招类 | 拒方向降权可观测 |
| 1.6 | 验收剧本 | `docs/ops/profile-acceptance.md`：会话 A 写入 → 新 thread 复述；改 stage 再问 | 人工/脚本可勾选 |

**本 Phase 完成标准**：登录用户默认图路径满足 SOP §7 全部验收信号（复述 + 答案/检索随画像变）。

---

### Phase 2 — #12 RAG 评测默认=验收（约 1.5–2 人日）

| 步 | 动作 | 改哪些 | 验收 |
|----|------|--------|------|
| 2.1 | 依赖 | `pyproject.toml`：`ragas`（及评委所需）进默认可跑路径或 `eval` extra，且 CI 安装 | import ragas 成功 |
| 2.2 | 默认评委 | `rag_eval.py`：默认尝试 ragas → 固定 LLM judge；**失败则 report.ok=false**，不得标 pass | `metric_source` ∈ {ragas, llm_judge} |
| 2.3 | 四指标入门 | `ci_eval_gate.py`：recall/faithfulness **以及** relevancy/precision 均过阈值（初值按 SOP；调整写修订记录） | gates 四项 |
| 2.4 | CI 质量门 | `.github/workflows/ci.yml`：加 `ruff` + `mypy` + `pytest`（可与 eval-gate 分 job） | SOP §9.4 |
| 2.5 | 报告归档 | 跑通后写入 `data/eval/reports/{date}_rag.json`，面板可读 | D3 部分 |

**本 Phase 完成标准**：`OP_EVAL_STRICT=1` 且无「强制启发式」时，过门 = 真评委四指标。

---

### Phase 3 — #11 Agent 评测默认=验收（约 2 人日）

| 步 | 动作 | 改哪些 | 验收 |
|----|------|--------|------|
| 3.1 | 默认完整图 | `ci_eval_gate` / `run_agent_eval` 默认 `arm_c_mode=graph`；tool 仅 debug | `metric_source=agent_arm_c_graph` |
| 3.2 | 重定义三档 | A：真 LLM 无工具；B：真 retrieve 无 diagnose；C：完整图；统一 success 准则 | 报告 A≤B≤C 或最小 Δ |
| 3.3 | 真实故障注入 | fault 用例：强制工具失败 → 真实 circuit → 降级答复+缺口；删「构造 degraded 即 pass」 | `fault_inject_pass_rate` 测真路径 |
| 3.4 | 五指标补齐 | 真实交互轮次；补 token/成本或明确「暂缓」并写入 SOP 修订；去掉写死 1.0/2.0 | 指标可解释 |
| 3.5 | CI 断言增益 | 除 success/tool_acc 外，断言 C−A≥阈值（初值可小，留档） | 三档不可全 1.0 糊弄 |

**本 Phase 完成标准**：对照报告能证明「工程机制有用」，故障测的是熔断/降级而非 mock 对象。

---

### Phase 4 — #8 Headroom 默认达标（约 1 人日）

| 步 | 动作 | 改哪些 | 验收 |
|----|------|--------|------|
| 4.1 | 默认可调用 | 文档+CI/`uv sync` 路径保证 `headroom` 可用；回退须 `degraded` 且 **不算** ≥40% 达标 | `compressed_by=headroom` |
| 4.2 | 固定 fixture | 长工具 JSON 样例测 ratio≥0.4；retrieve 取回原文 | 单测/脚本绿 |
| 4.3 | 面板与演练 | 评测面板绑 `headroom_stats`；`fault-drill` 补压缩可逆命令与期望输出 | D4 压缩段可复现 |

**本 Phase 完成标准**：默认路径满足「压缩比 ≥40% 且可逆、准确率不因截断瞎答」。

---

### Phase 5 — 交付物清单收口（约 1 人日）

| 步 | 交付物 | 动作 | 验收 |
|----|--------|------|------|
| 5.1 | D1 启动 | 已有 README；仅核对端口/依赖与 Phase 2–4 一致 | 新人按 README 起得来 |
| 5.2 | D2 主线 Demo | `docs/ops/demo-mainline.md`：上传简历→JD→差距→面试→复盘，逐步点击+期望画面 | 15–20 分钟可演完 |
| 5.3 | D3 评测报告 | 归档一份正式 JSON（RAG 四 + Agent 五 + 三档），`metric_source` 诚实 | `/eval` 与文件一致 |
| 5.4 | D4 故障演练 | 超时/熔断/降级/中断各附：命令、观测 API、日志片段或截图路径 | 他人可复现 |
| 5.5 | D5 SOP 更新 | 写入阈值调整表 + 踩坑结论；`SOP实现对照` 仅在原义达标后改 ✅ | 与代码同日一致 |

**本 Phase 完成标准**：架构 SOP §17.3 五条全部勾选。

---

## 推荐执行顺序（日历）

```
Day 1     Phase 0 文档
Day 2–4   Phase 1 画像（阻塞「答案随画像变」）
Day 5–6   Phase 2 RAG 默认评委 + CI 四指标
Day 7–8   Phase 3 Agent 完整图 + 真故障
Day 9     Phase 4 Headroom
Day 10    Phase 5 交付物 + 对照表收口
```

可并行：Phase 2 与 Phase 1 后半（1.4–1.5）在 schema 稳定后并行；Phase 4 可与 Phase 3 并行。

## 每期开工前 Checklist（AGENTS.md）

- [ ] 本提案已确认采纳
- [ ] 当期范围 / 非目标已口头或书面确认
- [ ] 验收标准可勾选
- [ ] 不附带「顺便重构」

用户明确说「可以开工 / 按方案执行 / 从 Phase N 开始」后，再改对应代码。
