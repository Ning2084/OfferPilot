# OfferPilot

AI 求职陪跑 Agent：简历 / JD / 差距图谱 / 模拟面试 / 薪资 / 投递复盘，LangGraph 编排 + DeepSeek 工具增强。

## 启动（3 个终端，按顺序）

先打开 **Docker Desktop**。

### 1. 基础设施 +后端（API :8011）

```powershell
cd d:\Appinstall\task\offer_line
docker compose up -d

cd d:\Appinstall\task\offer_line\backend
uv sync --extra ocr
uv run uvicorn offerpilot.main:app --reload --reload-dir src --host 127.0.0.1 --port 8011
```

简历 PDF 默认 **OCR 优先**（子进程：RapidOCR；Windows 可用系统 `winocr`）；失败再兜底 PDF 文本层 / DOCX。不装 OCR 时仍可用文本层解析。

**等到终端出现** `Application startup complete.` **再打开页面或点登录/注册。**

自检：浏览器打开 [http://127.0.0.1:8011/api/health](http://127.0.0.1:8011/api/health) 应看到 `{"status":"ok",...}`。

### 2. 前端（Vite :5173）

```powershell
cd d:\Appinstall\task\offer_line\frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

然后打开：[http://127.0.0.1:5173](http://127.0.0.1:5173)（`/api` 代理到 `8011`）。

### 若提示「后端暂时不可用 / Bad Gateway」

1. 看后端终端是否已有 `Application startup complete.`
2. 用上面的 `/api/health` 确认 8011 可访问
3. 再刷新页面重试登录（前端会对 502 自动短重试）

> 常见原因：先开了前端并立刻登录，此时后端还在启动 → `ECONNREFUSED 127.0.0.1:8011`。



### 停止

- 前端 / 后端：对应终端 `Ctrl+C`
- 容器：在项目根目录 `docker compose down`



## 端口


| 服务       | 地址                                             |
| -------- | ---------------------------------------------- |
| 前端       | [http://127.0.0.1:5173](http://127.0.0.1:5173) |
| API      | [http://127.0.0.1:8011](http://127.0.0.1:8011) |
| Chroma   | [http://127.0.0.1:8000](http://127.0.0.1:8000) |
| Postgres | localhost:5432                                 |
| Redis    | localhost:6379                                 |




## 配置

- 配置文件：`backend\.env`（可从 `backend\.env.example` 复制）
- 填写 `DEEPSEEK_API_KEY` 后重启后端即可启用 DeepSeek；不填则规则降级
- RAG：全平台默认 Chroma；Windows 推荐 `CHROMA_HTTP_URL=http://127.0.0.1:8000`（compose 服务 `chroma`）；逃生：`OP_DISABLE_CHROMADB=1`
- 说明：`docs/ops/api-keys.md`



## 文档

- 协作规范：`AGENTS.md`
- 技术栈与 LangGraph：`技术栈.md`
- 模块规格：`docs/modules/*/SPEC.md`
- SOP 原义对照：`docs/SOP实现对照.md`
- 主线 Demo：`docs/ops/demo-mainline.md`
- 画像验收：`docs/ops/profile-acceptance.md`
- 故障演练：`docs/ops/fault-drill.md`
- 阈值修订：`docs/ops/sop-revision-log.md`

## 评测（默认即验收）

```powershell
cd backend
uv sync --extra eval
$env:OP_ALLOW_MEMORY_CHECKPOINTER='1'
$env:OP_EVAL_STRICT='1'
uv run python scripts/ci_eval_gate.py
uv run pytest -q
```

报告写入 `data/eval/reports/`；前端 `/eval` 可视化。
- SOP 原义对照：`docs/SOP实现对照.md`
- 主线 Demo：`docs/ops/demo-mainline.md`
- 画像验收：`docs/ops/profile-acceptance.md`
- 故障演练：`docs/ops/fault-drill.md`
- 阈值修订：`docs/ops/sop-revision-log.md`

## 评测（默认即验收）

```powershell
cd backend
uv sync --extra eval
$env:OP_ALLOW_MEMORY_CHECKPOINTER='1'
$env:OP_EVAL_STRICT='1'
uv run python scripts/ci_eval_gate.py
uv run pytest -q
```

报告写入 `data/eval/reports/`；前端 `/eval` 可视化。

