# 故障演练记录（P5）

对照 cankao SOP 交付物「故障演练：超时、熔断、降级、中断恢复」。

## 1. 超时 / 重试

- 路径：`execute_tools` + 节点 `RetryPolicy`（Timeout/Connection/OSError）
- 演练：临时将 `TOOL_TIMEOUT_SEC=0.01` 或注入慢工具，观察 SSE `error`/`degraded` 与重试 trace。

## 2. 熔断

- 路径：`resilience/circuit.py`（Redis 或内存）
- 演练：连续失败 ≥ `CIRCUIT_FAIL_THRESHOLD` → `circuit_open`；等待 `CIRCUIT_OPEN_SEC` 后半开探测。
- 观测：`GET /api/resilience/status`

## 3. 降级

- 路径：`error_handler` + 答复中的缺口标注（禁止把失败说成「不存在」）
- 评测：`data/eval/agent_set.jsonl` 中 `kind=fault_inject` 五条；`run_agent_eval` 统计 `fault_inject_pass_rate`。

## 4. 中断恢复

- 路径：`resume_rewrite` → `interrupt()` → SSE `interrupt` → `POST /api/chat/resume` + `Command(resume=...)`
- 观测：会话 `pending_rewrite`；Zustand `lastInterrupt`

## 5. 压缩可逆（默认路径 · 压缩比 ≥40%）

1. 跑单测（默认可过门，无需额外开关）：
   ```powershell
   cd backend
   uv run pytest -q tests/test_compress_ratio.py
   ```
2. 或 API：`POST /api/resilience/compress/demo`，检查响应 `ratio >= 0.4`、`evidence_hash` 可经 `headroom_retrieve` 取回。
3. 观测：`GET /api/resilience/status` / `headroom_stats`（compressions、tokens_saved）。
4. 若 `compressed_by=truncate` 且 `degraded=true`：**不算** SOP #8 达标；应出现 `headroom` 或 `structured` 且 `target_met=true`。
5. 可选增强：`uv sync --extra headroom` 安装 transformers，减少 headroom no-op。
