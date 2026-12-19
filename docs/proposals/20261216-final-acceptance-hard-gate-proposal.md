# 最终验收硬门槛收口提案

## 背景与目标

对照 `cankao/OfferPilot_项目架构设计SOP.md` 与 `cankao/OfferPilot_Development_SOP.md` 的**最终验收**（非初级/中级）。当前仓库业务可演示，但默认路径大量 REST→service，Skill 非子图。本提案分五期收口；**P1–P5 已落地**。

## 使用场景

- 模块页一键：诊断 / 匹配 / 差距图 / 面试开场 / 薪资 / 投递复盘 / 改写预览
- 聊天 SSE：路由到对应 Skill 后进入子图再 plan→tools→generate
- 改写确认：图内 `interrupt()` → SSE `interrupt` → `Command(resume=...)` 续跑落库

## 分期

| 期 | 内容 | 状态 |
|----|------|------|
| P1 | 7 Skill → StateGraph 子图；业务 API 经 `graph.invoke` | **已完成** |
| P2 | PostgresSaver 强制 + Store；官方 interrupt；RetryPolicy | **已完成** |
| P3 | 三集合 + BM25/RRF/rerank；bge 可选 | **已完成** |
| P4 | headroom-ai + MCP Client 进图 | **已完成** |
| P5 | 评测集 + RAGAS/启发式 + CI；Zustand/Tailwind；ModuleConsole | **已完成** |

## 拟采用方式（P1）

1. `Skill.build() → StateGraph`，`register_skills` 挂 `skill_<name>` 节点
2. `after_route` → `skill_<name>` → `plan`
3. `invoke_task(...)` 统一模块业务 invoke
4. REST 薄封装保留原 URL，内部改走图

## 产出物 / 验收标准（P1）

- [x] 主图含七个 `skill_*` 节点，无业务依赖单一 `run_skill`
- [x] diagnose/match/gap/interview/salary/application/rewrite 经 `get_graph().invoke`
- [x] 聊天 Skill 路由进入对应子图
- [x] 新增 Skill 只改 registry + 实现文件

## 拟采用方式（P2）

1. `compile(checkpointer=PostgresSaver, store=PostgresStore)`，同 pool；无 PG 仅 `OP_ALLOW_MEMORY_CHECKPOINTER=1` 逃生
2. 画像：`load_profile` / `reflect_write` 读写 Store namespaces `("users", uid, "profile"|"events")`，SQLAlchemy Profile 作镜像
3. `resume_rewrite` 内 `interrupt()`；SSE 发 `interrupt`；`POST /api/chat/resume` 与 rewrite/confirm 走 `Command(resume=...)`
4. `execute_tools` 节点挂 `RetryPolicy`；超时/连接错误向上抛出供重试

## 产出物 / 验收标准（P2）

- [x] 默认路径 PostgresSaver + PostgresStore（同后端）
- [x] Store 画像/事件可读可写；新会话可注入摘要
- [x] 改写确认官方 interrupt + Command(resume)
- [x] execute_tools 具备节点级 RetryPolicy

## 拟采用方式（P3）

1. 三集合 `resume_chunks` / `jd_chunks` / `knowledge_chunks`；metadata 全 str；user_id 隔离
2. `hybrid_retrieve`：BM25(jieba) ‖ 向量 → RRF → rerank → top_k
3. Embedding：`hash`（默认）/ `http` / `bge`（`--extra rag`）；Rerank：`lexical` / `bge` / `http`
4. Windows 默认 vector_json；见 `docs/ops/rag-windows.md`
5. 启动 seed：FAQ+技能图谱 → knowledge；50 条样例 JD → jd_chunks

## 产出物 / 验收标准（P3）

- [x] 三集合落盘（vector_json 必有；Chroma 非 Windows 默认）
- [x] BM25 + 向量 + RRF + rerank 链路
- [x] knowledge seed + 50 sample JD
- [x] Windows 策略文档

## 拟采用方式（P4）

1. 依赖 `headroom-ai`；`compress` 节点优先 `headroom.compress`，no-op/失败 → structured/truncate
2. `GraphMcpClient`：Headroom 三工具 + offerpilot catalog → `execute_tools` 分发
3. 可逆取回：`headroom_retrieve` / `retrieve_compressed`；SSE `compression` 事件
4. 可选：`uv sync --extra headroom` 安装 transformers 增强压缩效果

## 产出物 / 验收标准（P4）

- [x] Headroom 接入 compress 节点
- [x] MCP Client 工具表进图（含 headroom_*）
- [x] 可逆取回 + stats + compress demo
- [x] 文档 `docs/ops/headroom-mcp.md`

## 拟采用方式（P5）

1. 评测集：`rag_set` 50 + `agent_set` 30（含 5 条 fault_inject）
2. 指标：RAG 四指标（启发式默认；可选 ragas/LLM）；Agent 五指标 + 三档对照
3. CI：`.github/workflows/ci.yml` 跑 `ci_eval_gate.py`（soft）+ frontend build
4. 前端：Tailwind v4、Zustand session、RHF+Zod 登录注册；评测面板步骤轨
5. 故障演练：`docs/ops/fault-drill.md`

## 产出物 / 验收标准（P5）

- [x] 评测集规模达标
- [x] CI soft gate 通过（本地已跑通）
- [x] Tailwind / Zustand / RHF+Zod
- [x] 评测面板 + 压缩 demo
- [x] 故障演练文档

## 边界与非目标

- CI 默认 `OP_EVAL_STRICT=1` 硬卡（context_recall≥0.75、faithfulness≥0.80、task_success≥0.80、tool_accuracy≥0.85）；本地可设 `OP_EVAL_STRICT=0` 做 soft 调试
- 本地 bge 权重下载非默认（可选 extra）

## 风险与备选

- 全图 invoke 比直调 service 更慢：可接受（验收路径优先）
- `route_intent` 可能覆盖预置 skill：honor `intent=task` + 合法 `skill_name`
- interrupt 节点会重跑：pending 文件缓存 diff，避免二次 LLM
- Windows Chroma 崩溃：默认关闭，可用 `OP_USE_CHROMADB=1` 强制
- Headroom 缺 transformers 时可能 no-op：自动 structured 兜底
- 启发式 faithfulness 可能低于 SOP 0.80：用 soft gate + 可选 LLM/ragas

## 待用户确认项

- 已确认：从 P1 开始；完成 P2–P5
