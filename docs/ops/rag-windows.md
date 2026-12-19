# RAG / Chroma 策略

## 默认行为

| 模式 | 何时用 | 说明 |
|------|--------|------|
| **HttpClient** | 设置了 `CHROMA_HTTP_URL`（Windows 推荐） | 连 Docker / 远程 Chroma；写入不进本机原生扩展 |
| **PersistentClient** | 未设 HTTP URL（Linux/macOS 常见） | 本地 `CHROMA_DIR/chroma_db` |
| 关闭 | `OP_DISABLE_CHROMADB=1` | 无向量持久化；检索降级 |

三集合：`resume_chunks` / `jd_chunks` / `knowledge_chunks`。

**不再使用 `vector_json` 镜像。**

## Windows 推荐（避免本机 upsert 崩溃）

```bash
# 仓库根目录
docker compose up -d chroma

# backend/.env
CHROMA_HTTP_URL=http://127.0.0.1:8000
```

本机 `PersistentClient` 在部分 Windows 上 upsert 会 `0xC0000005`（拖垮 API → 502）。HTTP 模式把原生库留在容器内。

若坚持本机落盘：可不设 `CHROMA_HTTP_URL`；写入默认走**子进程**（`nt` 隐式 `OP_CHROMA_SUBPROCESS`）。强制同进程：`OP_CHROMA_INLINE=1`。

## 开关

```bash
OP_DISABLE_CHROMADB=1   # 关闭
OP_USE_CHROMADB=0       # 同上
OP_CHROMA_INLINE=1      # 本机写入不走子进程
OP_CHROMA_SUBPROCESS=1  # 强制子进程写入
```

## Embedding / Rerank

| 模式 | 配置 | 依赖 |
|------|------|------|
| hash（默认） | `EMBEDDING_MODE=hash` | 无 |
| http | `EMBEDDING_MODE=http` | API Key + `/embeddings` |
| bge-m3 | `EMBEDDING_MODE=bge` | `uv sync --extra rag` |
| lexical rerank（默认） | `RERANK_MODE=lexical` | jieba |
| bge rerank | `RERANK_MODE=bge` | 同上 extra |

换 embedding 模型后须重建集合（HTTP：清 compose volume / 或换库；本地：删 `chroma_db`）后重启 seed。

## 检索链路

```
query → BM25(jieba，语料来自 Chroma get) ‖ Chroma query → RRF → rerank → top_k
```

向量不可用时降级 BM25-only，hit 标记 `degraded_reason=vector_unavailable_bm25_only`。
