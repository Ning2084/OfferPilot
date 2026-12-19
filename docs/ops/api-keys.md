# API Key 与工具调用配置

填写位置：**`backend/.env`**（可从 `backend/.env.example` 复制）。  
改 Key 后需**重启后端**（uvicorn）。前端无需 Key。

自检：`GET http://127.0.0.1:8011/api/llm/status`（与 README 启动端口一致）  
期望：`{"enabled":true,"provider":"deepseek","has_key":true,...}`

---

## 1. 样例填写（可直接改）

```env
# —— 必填基础设施（本地 Docker Compose 默认即可）——
APP_NAME=OfferPilot
SECRET_KEY=dev-secret-offerpilot-change-me
ACCESS_TOKEN_EXPIRE_MINUTES=10080
POSTGRES_URI=postgresql+psycopg://postgres:postgres@localhost:5432/offerpilot
REDIS_URL=redis://localhost:6379/0
CHROMA_DIR=../data/chroma
RAW_DIR=../data/raw

# —— DeepSeek（工具 LLM 统一出口；OpenAI 兼容）——
# 在 https://platform.deepseek.com 创建 API Key，替换下面占位符
DEEPSEEK_API_KEY=sk-xxxxxxxxxxxxxxxxxxxxxxxx
OPENAI_API_KEY=
OPENAI_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-chat

# —— 工具容错 ——
TOOL_TIMEOUT_SEC=20
CIRCUIT_FAIL_THRESHOLD=5
CIRCUIT_WINDOW_SEC=60
CIRCUIT_OPEN_SEC=30

# —— 前端跨域 ——
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
API_PORT=8011

```

说明：

| 变量 | 含义 | 样例 / 默认 |
|------|------|-------------|
| `DEEPSEEK_API_KEY` | **优先**使用的 LLM Key | `sk-你的真实密钥` |
| `OPENAI_API_KEY` | DeepSeek 为空时的兜底 Key | 可留空；也可用兼容网关 Key |
| `OPENAI_BASE_URL` | Chat Completions 主机 | `https://api.deepseek.com` |
| `LLM_MODEL` | 模型名 | `deepseek-chat`（也可用官方其它 chat 模型） |
| `TOOL_TIMEOUT_SEC` | 单次工具超时（秒） | `20` |
| `CIRCUIT_*` | Redis 熔断：失败阈值 / 窗口 / 开路时长 | `5` / `60` / `30` |

解析规则（`config.py`）：`llm_api_key = DEEPSEEK_API_KEY 或 OPENAI_API_KEY`；任一非空即 `llm_enabled=true`。

---

## 2. 哪些调用会吃 LLM Key

无 Key 或调用失败时，下列能力**自动规则/模板降级**，产品仍可跑，结果可能带 `degraded` / `provider=rules`。

| 能力 | 入口 | 行为（有 Key） |
|------|------|----------------|
| 简历解析 | `parse_resume` / 上传 | 结构化 JSON |
| 简历诊断 | `diagnose_resume` | 问题清单润色/增强 |
| 简历改写 | `rewrite_resume` | bullet 改写（确认后才落库） |
| 技能抽取 | `extract_skills` | 从文本抽技能 |
| JD 解析 | `analyze_jd` | must/plus/stack 等 |
| 匹配缺口文案 | `match_resume_jd` | 润色 gap detail |
| 差距图谱建议 | `build_gap_graph` | 润色 `fix_targets` |
| 出题 | `gen_questions` / `plan_mock_interview` | 定制面试题 |
| 答分 | `score_answer` | 多维评分 |
| 薪资话术 | `estimate_salary` | 谈判 script 润色 |
| 投递复盘 | `review_applications` | actions 润色 |
| 检索改写 | Graph 节点 `rewrite_query` | 改写 query |

**不依赖 LLM Key**：登录鉴权、CRUD、技能图谱查库、薪资分位表、投递漏斗统计、JWT、健康检查等。

客户端实现：`backend/src/offerpilot/services/llm.py` → `{BASE}/v1/chat/completions`。

---

## 3. 其它相关路径（非 Key，但常一起配）

| 项 | 位置 | 说明 |
|----|------|------|
| 环境变量加载 | `backend/.env` | 工作目录需在 `backend` 下启动 uvicorn |
| 配置类 | `backend/src/offerpilot/config.py` | `get_settings()` |
| 示例模板 | `backend/.env.example` | 无真实密钥，可提交仓库 |
| 前端代理 | `frontend/vite.config.ts` | `/api` → `http://127.0.0.1:8011`，不配 Key |
| Checkpoint | 默认用 `POSTGRES_URI` 推导；可选 `CHECKPOINT_POSTGRES_URI` | 需 Docker Postgres 已启动 |
| RAG | 默认 Chroma；Windows 推荐 `CHROMA_HTTP_URL` + compose `chroma` | 逃生：`OP_DISABLE_CHROMADB=1`（无 vector_json） |
| LangSmith | `LANGSMITH_TRACING` + `LANGSMITH_API_KEY` | 见下文 §3.1；无 Key 强制关追踪 |
| 可选深化 | 专用 Embedding HTTP、自建 LANGSMITH_ENDPOINT | 见 `.env.example` |

### 3.1 LangSmith（可观测）

```env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_xxxxxxxx
LANGSMITH_PROJECT=offerpilot
# LANGSMITH_ENDPOINT=   # 仅自建/代理时需要
```

| 行为 | 说明 |
|------|------|
| 有 Key + TRACING=true | 启动时开启；图 invoke/stream 带 tags/metadata；`chat_completions` 经 `@traceable` |
| 无 Key | 即使 TRACING=true 也**强制关闭**，startup 打 warning |
| 自检 | `GET /api/llm/status` → `langsmith.enabled` / `project` / `has_key` |

会话工作台 Trace 轨与 `TraceEvent` 仍本地可用，与 LangSmith 双轨并存。

---

## 4. 常见问题

1. **填了 Key 仍 `has_key: false`**：确认文件是 `backend/.env`、变量名无空格、已重启 uvicorn；PowerShell 里临时 `$env:DEEPSEEK_API_KEY=...` 也可验证。  
2. **想用其它兼容网关**：改 `OPENAI_BASE_URL` + 把网关 Key 放进 `DEEPSEEK_API_KEY` 或 `OPENAI_API_KEY`，`LLM_MODEL` 改为网关要求的模型名。  
3. **不要把真实 Key 提交 Git**：`.env` 应在 `.gitignore`；只提交 `.env.example`。
