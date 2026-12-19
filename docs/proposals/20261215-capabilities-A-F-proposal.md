# 提案：SOP 能力加深批次 A–F

## 背景与目标

对照 `docs/SOP实现对照.md` 与 `docs/modules/resume/SPEC.md`，业务六模块与 12 项能力已达「演示可用」。用户确认范围 **A–F**（工具循环、画像、压缩、RAG embedding、评测、MCP stdio + interrupt），采用「先提案再实现」。

本提案目标：把下列能力从 🟡 推到「可讲、可验、可演示」的加深态，不新建独立简历库，不引入 Headroom 商业依赖。

| 批次 | 主题 | 当前 | 目标 |
|------|------|------|------|
| A | 多工具循环 `needs_more_tools` | 恒为 `False` | plan 可触发二次工具轮次（有上限） |
| B | 长期记忆 / 画像 | 扁平 JSONB + 浅 merge | episodic 摘要 + 可检索记忆条目 |
| C | 上下文压缩 | 启发式 clip | 大 tool_result 强制摘要 + 可逆取回路径打通 |
| D | RAG embedding | 默认 hash 向量 | 可配置真 embedding（降级仍可用 hash） |
| E | Agent / RAG 评测 | 单 tool 代理 + token 重叠 | 可选完整 graph；RAGAS 子集或 LLM-as-judge（可关） |
| F | MCP stdio + interrupt | HTTP MCP；改写确认 REST | stdio 演示入口 + 改写确认走 interrupt/续跑 |

**明确不做（本批次）：** 独立简历数据库 / 分区表大重构、Tailwind/Zustand、Headroom 商业产品、OCR、平台自动投递、CI 硬卡口（可预留脚本）。

---

## 使用场景（必须具体）

### A — 多工具循环

- **场景**：JD 匹配后需要再拉差距图谱；或诊断后发现缺 `jd_text` 再调 `analyze_jd`。
- **用法**：`plan` 根据已有 `tool_results` / `skill_output` 产出下一步；`after_tools` 在 `needs_more_tools=True` 时回到 `execute_tools`（或短回路再 `plan`，见下）。
- **产出**：SSE 可见连续多轮 `tool_call`；`tool_round` 有硬上限（建议 2）。

### B — 画像加深

- **场景**：隔天对话「我上次诊断的主要问题是什么」。
- **用法**：`load_profile` 注入 `summary` + 最近 episodic 条目；`reflect_write` 写入结构化记忆（intent、issue 类型、目标岗、gap 优先项）。
- **产出**：`profiles.payload.memories[]`（或等价字段）+ 摘要字符串；跨 `thread_id` 可读。

### C — 压缩加深

- **场景**：工具返回大段 issues / gap 节点 / 面试题。
- **用法**：超过阈值字符的 tool 结果走结构化摘要；全文进 `compress_store`；生成侧优先用摘要，可用 `retrieve_compressed` 取回。
- **产出**：`token_usage.compress`、`compressed_by`、缓存 hit/miss；评测面板既有 Demo 路径保持兼容。

### D — RAG embedding

- **场景**：用户问「我简历里和 Kubernetes 相关的经历」。
- **用法**：配置 `OP_EMBEDDING_MODE=hash|http`（或等价）；http 时调兼容 OpenAI embeddings 的接口；失败降级 hash 并留 `degraded`。
- **产出**：新 upsert 的 chunk 用选定 embedding；检索质量在 rag_set 上可对比。

### E — 评测加深

- **场景**：答辩演示 `/eval`：Agent 三臂 + RAG 四指标更可信。
- **用法**：Agent 套件可选 `arm_c_mode=tool|graph`；RAG 默认启发式，可选 `use_llm_judge=1` 或 ragas（若依赖已装）。
- **产出**：报告字段标明 metric_source；样例集可小幅扩充，不重写面板语义。

### F — MCP stdio + interrupt

- **场景 1**：`python -m offerpilot.mcp_servers --stdio`（或独立入口）供 Cursor/Claude Desktop 挂载 list/call。
- **场景 2**：改写确认：图中 `interrupt`（或等价暂停态）→ 前端确认 → `POST /api/chat/resume` 续跑写库。
- **产出**：stdio 协议可烟雾测试；改写路径有 interrupt 事件或明确 checkpoint 暂停态（若全量 interrupt 成本过高，见「允许的降级」）。

---

## 拟采用方式（落在哪一层）

```text
A  graph/nodes/plan.py + edges.py + state（tool_round）
B  memory/profile_store.py + reflect_write / load_profile + models.Profile.payload 约定
C  resilience/context_compress.py + compress 节点阈值
D  rag/store.py + config/.env.example（embedding 开关）
E  eval/agent_eval.py + rag_eval.py + api/eval.py（可选开关）
F  mcp_servers/（stdio transport）+ chat/resume 改写 interrupt 衔接
```

### A 设计要点

1. 在 `GraphState` 增加 `tool_round: int`（默认 0）。
2. `plan_node`：**不再无条件**写 `needs_more_tools: False`。
   - 规则示例：若 skill 为 `jd_analyze` 且已有 match、用户输入含「差距/补齐」、且尚未跑 `build_gap_graph` → 追加该 tool 并 `needs_more_tools=True`（仅当本轮 plan 仍有未执行步骤时，更干净的做法是：**单次 plan 产出多步，execute 后若发现缺口再设 flag 回 plan**）。
3. **推荐实现**：`after_tools`：若 `needs_more_tools` 且 `tool_round < MAX` → 回到 **`plan`**（而非直接再 execute），由 plan 基于 `tool_results` 决定下一步；否则 → `compress`。边表从「回 execute」改为「回 plan」更清晰，避免空转。
4. `MAX_TOOL_ROUNDS = 2`（配置项）。
5. `chat.py` 初始 state 同步带上 `tool_round=0`，去掉把 `needs_more_tools` 写死为 False 的覆盖（若仍初始化，仅作默认值）。

### B 设计要点

1. `payload` 约定：
   ```json
   {
     "target_role": "...",
     "memories": [
       {"ts": "...", "kind": "diagnose|jd|gap|interview|salary|application", "text": "...", "meta": {}}
     ]
   }
   ```
2. `reflect_write`：每次追加一条 memory（上限 N=20，FIFO）；更新 `summary`。
3. `load_profile`：把最近 K 条拼进 `profile_summary`。
4. **不引入**完整 LangGraph PostgresStore 依赖也可验收；若已有 checkpoint PG，可选挂 `store` 作加分，非必须。

### C 设计要点

1. 单条 tool result / docs 序列化长度 > `COMPRESS_FORCE_CHARS`（如 2000）→ 强制走摘要 + store。
2. 摘要保留 keys 策略沿用现有 `_clip`，并记录 `evidence_hash`。
3. 保证 `retrieve_compressed` 工具与 resilience compress demo 仍可通过 hash 取回原文。
4. 无 LLM 摘要依赖（保持确定性）；标注 `compressed_by=structured|truncate`。

### D 设计要点

1. `get_embedding(text) -> list[float]`：`hash`（现有）| `http`（OpenAI 兼容 `/embeddings`，模型名可配）。
2. 维度不一致时：集合重建提示或分 collection 名带 dim/mode。
3. 默认保持 `hash`，避免无 Key 环境破坏现有评测基线。
4. metadata 继续全 `str`；chunk `section` / `resume_id` / `user_id` 规范化。

### E 设计要点

1. Agent：新增可选路径调用编译后 graph（短 timeout / 小样例），失败则回退现有 `diagnose_resume` tool 臂并标明。
2. RAG：`metric_source: heuristic | llm_judge | ragas`；`ragas` 为 optional extra，未安装则跳过并在报告注明。
3. 不强制新增 npm 依赖；面板读新字段即可（缺省兼容）。
4. 非目标：CI 硬失败卡口（可提供本地脚本命令写入 README/对照文档）。

### F 设计要点

1. **MCP stdio**：在 `mcp_servers` 增加基于官方 SDK 或最小 JSON-RPC stdio 循环的 list/call（优先 `mcp` Python SDK，若依赖过重则自研最小 stdio 适配同一 `catalog/host`）。
2. HTTP `/api/mcp/*` **保留**，不删除。
3. **interrupt**：简历改写确认优先对接已有 `POST /api/resume/{id}/rewrite/confirm` 与 `POST /api/chat/resume`。
   - **首选**：在改写 Skill/工具路径使用 LangGraph `interrupt()`，确认后 `Command(resume=...)` 续跑。
   - **允许降级**：若与现有同步 SSE + PostgresSaver 组合不稳定，则实现「checkpoint 标记 `pending_rewrite` + SSE `interrupt` 事件 + resume API 清标记并落库」，文档标明与官方 interrupt 语义等价演示。

---

## 产出物 / 验收标准

| # | 验收项 |
|---|--------|
| A1 | 构造「JD 匹配后再要差距」类输入，SSE 出现 ≥2 轮工具或 plan→tools 回环；`tool_round` 不超过上限 |
| A2 | 普通单 skill 路径不无故多跑工具 |
| B1 | 诊断后 DB `profiles.payload.memories` 有新条目；新会话 `load_profile` 摘要含上次结论 |
| B2 | PATCH profile 仍可用；不破坏现有字段 |
| C1 | 大 tool 结果触发 compress；可用 hash/`retrieve_compressed` 取回 |
| C2 | `/api/resilience/compress/demo` 与 eval 面板缓存字段仍通过 |
| D1 | `OP_EMBEDDING_MODE=hash` 行为与现网一致；`http` 在有 Key 时可 upsert/query |
| D2 | http 失败时降级 hash 并有 degraded 痕迹 |
| E1 | `/api/eval/run` 报告含 metric_source；heuristic 默认可离线跑通 |
| E2 | 可选 graph / llm_judge 开关文档化；失败软降级 |
| F1 | stdio 或 `python -m ...` 可 list tools/resources 并 call 一次 |
| F2 | 改写确认路径有 interrupt（或等价）事件 + resume 后续跑成功 |

落地后更新：`docs/SOP实现对照.md` 对应行说明；本提案文末「落地状态」节。

---

## 边界与非目标

- **不**新建独立简历数据库 / experience 分区表 / 强制 pgvector 迁移（可后续另案）。
- **不**接 Headroom；**不**做 OCR；**不**改前端设计体系（Tailwind 等）。
- **不**把评测变成 CI 门禁（除非另确认）。
- DeepSeek **原生** function-calling 全量替换 plan 编排：**非本批**（A 只修循环，不换编排范式）。
- 依赖：允许新增 **可选** `mcp` SDK、`ragas`（optional）；默认路径零新强依赖。若加强依赖须在实现前再列清单确认。

---

## 风险与备选

| 风险 | 缓解 |
|------|------|
| 回 plan 边导致死循环 | `tool_round` 硬上限 + plan 无新步骤则强制 `needs_more_tools=False` |
| embedding 维度混用 | collection/文件名带 mode+dim；切换 mode 提示重建 |
| ragas / MCP SDK 安装重 | optional；无则启发式 / 自研 stdio |
| LangGraph interrupt 与 SSE 难集成 | F 允许「pending 标记 + resume」等价降级并写对照表 |
| 画像 memories 膨胀 | FIFO 上限 20 |

---

## 实现顺序（确认后）

1. A（图边 + plan）→ 2. C（压缩阈值，改动面小）→ 3. B（画像）→ 4. D（embedding）→ 5. E（评测）→ 6. F（stdio + interrupt）

顺序可微调；同一 PR/提交建议按批可演示。

---

## 待用户确认项

请明确回复是否 **采纳本提案并实现 A–F**。若有裁剪请指出，例如：

- 「采纳 A–F」
- 「采纳 A–E，F 仅做 stdio、interrupt 用降级方案」
- 「采纳但 embedding 只做接口、不接外部 HTTP」
- 「先只落地 A+B+C」

**未回复「采纳 / 按方案执行 / 可以开工」前不改业务代码。**

---

## 落地状态

**已采纳并实现（2026-12-15）**：用户确认「采纳 A–F，F 用 interrupt 降级方案」。

| 批次 | 落地要点 |
|------|----------|
| A | `tool_round` / `MAX_TOOL_ROUNDS`；`after_tools` → `plan`；JD+差距场景可多轮工具 |
| B | `profiles.payload.memories[]` FIFO；`load_profile` 注入近期记忆 |
| C | `COMPRESS_FORCE_CHARS` 强制结构化压缩 + 可逆 hash |
| D | `EMBEDDING_MODE=hash\|http`；失败降级 hash |
| E | `arm_c_mode` / `OP_EVAL_LLM_JUDGE`；报告 `metric_source` |
| F | `python -m offerpilot.mcp_servers --stdio`；`pending_rewrite` + SSE `interrupt` + `/api/chat/resume` 确认落库 |
