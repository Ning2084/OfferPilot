# OfferPilot

AI 求职陪跑 Agent。首个交付模块：**简历分析**（登录 + 上传解析 + 诊断 + LangGraph 10 节点对话）。

## 快速启动

### 1. 基础设施

先启动 Docker Desktop，然后：

```bash
docker compose up -d
```

### 2. 后端

```bash
cd backend
uv sync
uv run uvicorn offerpilot.main:app --reload --host 127.0.0.1 --port 8011
```

### 3. 前端

```bash
cd frontend
npm install
npm run dev
```

打开 http://localhost:5173 ，注册登录后进入「简历分析」。

## 文档

- 协作规范：`AGENTS.md`
- 简历模块规格：`docs/modules/resume/SPEC.md`
