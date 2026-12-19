# 提案：补齐 SOP「12 项能力」剩余缺口

## 背景与目标

用户要求「完成所有功能 / 所有能力」。业务六模块已初级可用；对照两份 SOP，下列能力仍为 🟡/❌。本提案按可验收批次推进，避免一次性无边界改动。

## 已当场交付（本轮）

- 简历库说明 + **删除单版本** + **清空全部简历**（DB / 原始文件 / RAG 向量 / 画像简历痕迹）
- 改写确认落库后补写 RAG

## 拟继续批次（请选）

### Batch S1 — MCP 可演示

- 可运行的自建 MCP Server：`resume://` Resource + 诊断相关 Tool/Prompt 可 list/call
- `/api/mcp/capabilities` 接真实注册表

### Batch S2 — 评测骨架

- `eval/agent_eval.py`：任务成功率等样例脚本
- `eval/rag_eval.py`：简历 retrieval 样例 + 可记录的指标输出（RAGAS 子集或启发式）

### Batch S3 — 压缩与熔断加深

- compress 结构化摘要 + 降级标注；工具 Retry 策略可配置演示

### Batch S4 — 前端栈（可选大改）

- Tailwind / Zustand（与 SOP 对齐）；成本高，可后置

## 边界

- 不接招聘平台自动投递；不做 OCR；不训练模型
- Headroom 商业依赖若不可用，用可逆截断+标注替代并写明

## 待确认

请回复例如：「继续 S1+S2」或「先做 S1」；未确认前不扩大改动范围。

---

## 落地状态（S1+S2）

- **S1 已落地**：`mcp_servers/` catalog + host + FAQ 种子；`GET/POST /api/mcp/*`；`python -m offerpilot.mcp_servers` 可演示 list/call。
- **S2 已落地**：`eval/agent_eval.py`（三臂）+ `eval/rag_eval.py`（启发式四指标）；`data/eval/*.jsonl`；`POST /api/eval/run` + `GET /api/eval/report`。
- 后续批次（Headroom / stdio MCP SDK / 正式 RAGAS CI）仍须另开确认。

---

## 落地状态（S3）

- **压缩**：`resilience/context_compress.py` 结构化摘要；原文 hash 缓存；工具 `retrieve_compressed`；图节点 `compress` 写 `token_usage` / Trace。
- **重试**：`TOOL_RETRY_MAX` + `with_retry_sync` 接入 `execute_tools`。
- **熔断**：半开放仅 1 探测；`GET /api/resilience/status`、`POST /api/resilience/compress/demo`。
