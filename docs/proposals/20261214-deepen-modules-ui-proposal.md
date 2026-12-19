# 提案：模块深层补齐 + 基础能力优化 + 主界面/模块内页样式

## 背景与目标

当前仓库为「初级可跑通」：六大模块 REST + 7 Skill + LangGraph 骨架 + DeepSeek 可降级均已有。对照 SOP / 各模块 SPEC，深层能力（真 RAG、Checkpoint、ModuleConsole、MCP、评测等）未完成；前端与原型（工作台 / 模拟面试内页）差距明显。

本提案目标：在**不扩非目标**前提下，选一轮可验收的加深 + UI 优化。

## 使用场景

- 面试演示：同 thread 杀进程续跑、检索可解释、模块页有步骤条与 Trace。
- 日常使用：主界面状态可信；填好 DeepSeek Key 后工具质量明显好于规则降级。
- 配置：`docs/ops/api-keys.md` 已说明 Key 填写（本提案不重复）。

## 拟采用方式（建议分批）

### Batch A — 配置与基础优化（小）

- 强化 `backend/.env.example` 注释与样例（对齐 `docs/ops/api-keys.md`）。
- 工具超时/熔断日志更可读；`/api/llm/status` 前端工作台可见。
- 简历改写 / 诊断空态与错误提示优化（不改契约）。

### Batch B — 前端样式（主界面 + 模块内页）

- 统一 ModuleConsole 壳：顶栏步骤条 + 主区对话/表单 + 右侧 Trace（先做 **工作台、简历、模拟面试**，再复用到 JD/差距/薪资/投递）。
- 对齐产品壳层次：更好的字体层级、分区间距、气泡消息、降级条；保留现有品牌色或按你指定改回原型冷蓝。
- 工作台：模块状态徽章（可开始/进行中）、最近会话占位接真实 API（若暂无则明确「暂无」而非假数据）。

### Batch C — 模块深层（P0）

1. **Chroma 切片**：上传/匹配写入 `resume_chunks`（及 JD）；`retrieve`/`grade_docs` 走向量+关键词混合（可先无 rerank）。
2. **PostgresSaver**：`compile(checkpointer=...)`；`/api/chat/resume` 真续跑；改写确认可走 interrupt（或保持现有 REST confirm，图内标记待确认）。
3. **面试/简历 ModuleConsole 数据接线**：SSE 事件映射到步骤高亮与 Trace 列表。

### Batch D — 后续（本轮默认不做，除非点名）

- 完整 MCP Server / Headroom 压缩 / RAGAS+Agent 评测面板 / `/settings` `/eval` 全页。

## 产出物 / 验收标准

| 项 | 验收 |
|----|------|
| Key 文档 | `docs/ops/api-keys.md` 已有；`.env.example` 同步 |
| UI | 工作台 + 简历 + 面试视觉接近原型结构（步骤+主区+侧栏）；其它页至少统一 panel/排版 |
| RAG | 上传后可检索到本人简历片段；grade 可触发 rewrite |
| Checkpoint | 同 thread_id 重启后可 resume（演示脚本或文档步骤） |
| 回归 | 六大模块冒烟仍绿；无 Key 仍可降级 |

## 边界与非目标

- 不接真实招聘平台投递；不做语音面试；不强上 Tailwind/Zustand 全量迁移（可局部 CSS 变量增强）。
- 不默认改品牌色为原型蓝，除非你确认「跟原型色」。

## 风险与备选

- Chroma/embedding 若无本地模型：可用 DeepSeek 兼容 embedding（若无则关键词+hash 伪向量过渡，需标明 degraded）。
- Checkpointer 依赖 PG；compose 必须先起。

## 待用户确认项

~~已确认：采纳 A+B+C（2026-12-14）。~~

### 落地摘要

- A：`.env.example` + `docs/ops/api-keys.md`；工作台 DeepSeek / RAG / Checkpoint 状态芯片  
- B：`ModuleConsole`（简历 / 面试）+ 工作台状态徽章与最近会话  
- C：本地向量 RAG（`vector_json`，可选 `OP_USE_CHROMADB=1`）；`PostgresSaver` + 同步 `graph.stream`；`/api/chat/sessions` + `/api/chat/resume`  
- 开发 API 端口临时为 **8012**（8011 占用幽灵进程时）；Vite 代理已对齐
