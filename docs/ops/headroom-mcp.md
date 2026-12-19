# Headroom + MCP Client（P4）

## 图节点压缩（主路径）

`compress` 节点调用 `headroom.compress`（`headroom-ai`），原文写入本地可逆缓存；失败或 no-op 时回退 structured/truncate。

- 证据取回：`headroom_retrieve` / `retrieve_compressed`
- 统计：`headroom_stats`（进程内计数）
- SSE：`compression` 事件（ratio / compressed_by / evidence_hash）

可选增强（更强压缩）：

```bash
cd backend
uv sync --extra headroom   # 安装 transformers，减少 headroom no-op
```

## MCP Client 进图

`offerpilot.mcp_servers.client.GraphMcpClient` 汇总：

| Server | Tools |
|--------|--------|
| headroom | `headroom_compress` / `headroom_retrieve` / `headroom_stats` |
| offerpilot | catalog 全部 Tools（含诊断、JD、FAQ…） |

`execute_tools` 经 MCP Client 分发；`plan` 在用户询问压缩统计/取回原文时可调度 Headroom 工具。

能力查询：`GET /api/mcp/capabilities`、`GET /api/resilience/status`。

演示：`POST /api/resilience/compress/demo`。
