# 模块规格：简历分析（resume）v2

> 状态：**已授权开工**（2026-12-11 用户：「开始执行 生成代码」）  
> 未逐条回复的确认项采用 SPEC 默认：JWT 登录；S2–S7 注册表预留+空壳；工作台其它模块「即将开放」；Postgres+Docker  
> 依据：架构 SOP / 开发 SOP / 提案 `docs/proposals/20261211-first-module-docs-and-module-proposal.md`

---

## 0. 本文件怎么读

| 章节 | 用途 |
| --- | --- |
| §1–2 | 业务目标与范围（产品要什么） |
| **§3 技术亮点总览** | **答辩/评审读这里：12 项 Agent 能力如何落在本模块** |
| **§4 LangGraph 工作流** | **10 节点 + 3 条件边 + 在本模块的触发路径** |
| §5–8 | Skill / 数据 / API / 登录与基础设施 |
| §9–11 | 前端、验收、待确认项 |

本 SPEC 同时是「简历模块施工规格」和「本模块相关的 Agent 技术说明书」。

---

## 1. 一句话目标

登录用户上传本人简历 → 经 **LangGraph 主干 + Skill `resume_diagnose`** 得到结构化简历与诊断问题清单；过程可观测（节点轨迹 / 降级标注），状态可 checkpoint，并为后续 JD / 差距 / 面试复用同一套编排与记忆。

## 2. 范围

### 2.1 产品交付（本模块 UI/API）

| 项 | 必须 |
| --- | --- |
| 登录 / 会话鉴权 | 是（非 `dev-user` 写死） |
| 路由 `/resume` | 上传、版本、结构化预览、问题清单、warnings |
| 模块对话能力 | 在简历场景可发起诊断对话（SSE），步骤条对齐节点 |
| 工作台入口 | `/` 工作台壳 + 简历卡片可进入（其它业务卡可占位，但壳要有） |
| 原始文件 + Postgres | 是 |

### 2.2 技术交付（原「非目标」改为「都要做」——本模块路径上必须落地）

以下对应架构 SOP「12 项能力」；**在简历模块首期路径上均须有可演示落点**（不要求一次做完七个业务页的完整产品态，但 Agent 工程能力不能缺席）。

| # | 技术点 | 本模块落点（必须可见） |
| --- | --- | --- |
| 1 | RAG | 简历按 section 入 `resume_chunks`；诊断可检索本人简历块；metadata 全 `str` |
| 2 | MCP | 自建 MCP：至少暴露简历相关 Resource（如 `resume://{user_id}/current`）+ 与诊断相关的 Prompt/Tool 可列出 |
| 3 | Tool Use | 至少 `parse_resume` + 诊断相关内部 Tool；`plan` → `execute_tools` 可跑通；schema 校验 |
| 4 | Workflow | **完整 10 节点 StateGraph + 3 条件边**（见 §4），简历诊断走 Skill 分支 |
| 5 | 超时重试 | 解析/工具/LLM 有 timeout + RetryPolicy；可注入演示 |
| 6 | 降级熔断 | Redis 计数熔断 + `error_handler` 降级边；答案带缺口标注 |
| 7 | checkpoint | PostgresSaver；同 `thread_id` 杀进程可续；改简历版本前可 interrupt |
| 8 | 上下文压缩 | `compress` + Headroom（或截断降级并留痕） |
| 9 | Agent Skill | 至少注册并跑通 **S1 `resume_diagnose`**；契约与注册表可扩展（其余 Skill 可空壳注册，但不删扩展点） |
| 10 | 长期记忆与画像 | `load_profile` / `reflect_write`；登录用户画像跨会话可读 |
| 11 | Agent 评测 | 至少具备评测入口骨架 + 简历诊断相关样例集（可先本地脚本） |
| 12 | RAG 评测 | 简历 retrieval 样例可跑 RAGAS 四指标中的可用子集（门槛可先记录、后收紧） |

**仍非本模块产品页范围（可占位，不阻塞技术验收）：** `/salary`、`/application` 完整业务、七 Skill 业务内容全部做满。  
**但是：** LangGraph 主干、容错、MCP/Tool/RAG/评测骨架必须按上表交付。

### 2.3 明确不做

- 爬取/存储他人简历；批量代投；简历造假编造
- 多租户计费  
- ~~扫描件 OCR~~：**已落地（轻量）** — **仅 PDF**；默认 Windows `winocr` + **规则版面→Markdown**（词框 Y 聚类 / `##` 章节 / `-` 条目），失败再文本层启发式 MD；抽字来源不进前端；姓名支持文首；结构化 LLM→规则

### 2.4 允许的降级

- **无 LLM API Key**：解析与诊断允许规则/启发式，必须写 `parse_warnings` / `degraded` 原因  
- Headroom 不可用：截断兜底并标注 `compressed_by=truncate`

---

## 3. 技术亮点总览（Agent 工程）

### 3.1 为何简历模块是技术主战场

简历是长链路的**数据源与状态源**：解析失败则全链路空转；诊断 Skill 要调工具、读 RAG、写画像；上传/覆盖版本需要 **interrupt → 用户确认 → checkpoint 续跑**。故首个模块必须把 Agent 亮点「做透」，而不是只做 CRUD 上传页。

### 3.2 能力 → 场景映射（答辩用）

| 场景 | 用户感知 | 背后技术 |
| --- | --- | --- |
| 登录后上传 PDF | 进度与结构化预览 | Tool `parse_resume` + 原始层/结构化层分离 |
| 自动出问题清单 | 按严重度列表 | Skill `resume_diagnose` 子图 |
| 对话里追问「这段怎么改」 | 流式回答 + 引用简历段落 | `retrieve` → `grade_docs` →（可能）`rewrite_query` → `generate` + citations |
| 右侧轨迹面板 | 看到走到哪一节点、调了什么工具 | SSE：`node_start/end`、`tool_call/result` |
| 解析服务抖动 | 仍能得到带缺口的答复 | 超时重试 → 熔断 → `error_handler` → `degraded` |
| 关掉后端再打开 | 同一会话能续 | PostgresSaver checkpoint |
| 长工具输出 | 不爆上下文 | `compress` / Headroom 可逆 |
| 第二天再来 | 记得目标岗与上次问题 | Store 画像 + `load_profile` 摘要注入 |

### 3.3 分层落点（简历路径）

```text
前端 /resume + SSE
  → FastAPI（鉴权、upload、chat/stream、resume）
    → LangGraph（§4 十节点）
      → Skill: resume_diagnose
      → Tools / MCP Resources
      → RAG: resume_chunks +（可选）kb
      → Checkpointer + Store @ PostgreSQL
      → Redis: 熔断/限流
```

---

## 4. LangGraph：10 节点 + 3 条件边

对齐开发 SOP §6 / 架构 SOP §8。`error_handler` 为**降级边目标**，不占用 10 节点编号。

### 4.1 节点表（必须全部实现并可导出可视化）

| # | 节点 | 输入（要点） | 输出（要点） | 简历模块中的作用 |
| --- | --- | --- | --- | --- |
| 1 | `load_profile` | `user_id` | `profile`, `profile_summary` | 注入目标方向、已有技能，避免重复问 |
| 2 | `route_intent` | `user_input` | `intent`, `skill_name` | 识别「诊断 / 闲聊 / 问答」；诊断 → `resume_diagnose` |
| 3 | `retrieve` | query, intent | `docs` | 查 `resume_chunks`（及需要时的 kb） |
| 4 | `grade_docs` | `docs` | `doc_grade` | 过滤无关块 |
| 5 | `rewrite_query` | query, docs | 改写 query, `rewrite_round+1` | **回环节点**，上限 2 |
| 6 | `plan` | docs, profile, intent | `plan[]` | 决定是否调 `parse_resume` / 诊断工具等 |
| 7 | `execute_tools` | `plan` | `tool_results` | 并发执行 + 单工具失败不整图崩 |
| 8 | `compress` | messages, tool_results | 压缩上下文 | Headroom；失败则截断留痕 |
| 9 | `generate` | 全状态 | `answer`, citations | 问题清单说明 / 对话答复 |
| 10 | `reflect_write` | 会话全程 | 画像增量 | 写入「已诊断版本、高频 issue 类型」等 |

### 4.2 条件边（3 条）

1. **检索质量边**（`after_grade`）：`doc_grade ≥ 阈值` → `plan`；不足且 `rewrite_round < 2` → `rewrite_query`；否则降级检索再 `plan`。  
2. **工具错误边**（`after_tools`）：致命错误 → `error_handler` → 汇总进 `generate`；否则 → `compress`。  
3. **路由边**（`after_route`）：闲聊 → 直达 `generate`；有 `skill_name` → Skill 子图；否则 → `retrieve`。

### 4.3 简历诊断主路径（示意）

```mermaid
flowchart TD
  S([已登录用户进入简历会话]) --> N1[load_profile]
  N1 --> N2[route_intent]
  N2 -->|skill=resume_diagnose| SK[Skill 子图 resume_diagnose]
  N2 -->|qa| N3[retrieve]
  N3 --> N4[grade_docs]
  N4 -->|不足且可改写| N5[rewrite_query]
  N5 --> N3
  N4 -->|充分或降级| N6[plan]
  SK --> N6
  N6 --> N7[execute_tools]
  N7 -->|致命| EH[error_handler]
  N7 --> N8[compress]
  EH --> N9[generate]
  N8 --> N9
  N9 --> N10[reflect_write]
  N10 --> E([SSE done])
```

### 4.4 State 关键字段（实现须覆盖）

`messages, user_id, thread_id, user_input, intent, skill_name, docs, doc_grade, rewrite_round, plan, tool_results, profile, profile_summary, degraded, degraded_reason, error_info, circuit_state, answer`  
（完整 TypedDict 以开发 SOP §6.1 为准。）

### 4.5 容错初始值（可调，须可配置）

| 机制 | 初始值 |
| --- | --- |
| 工具超时 | 8–20s（配置项） |
| LLM 超时 | 60s |
| 重试 | ≤3，指数退避；仅网络/限流可重试 |
| 熔断 | 窗口失败阈值 → open → half_open（计数在 **Redis**） |
| 查询改写 | `rewrite_round` 硬上限 2 |

---

## 5. Skill：`resume_diagnose`（S1）

| 项 | 内容 |
| --- | --- |
| 输入 | 当前版本 `ResumeJSON` + 可选目标 JD |
| 步骤 | STAR 完整性 → 量化检查 →（有 JD 时）关键词覆盖 → 长句/冗余扫描 |
| 输出 | `{ ok, issues[{section,item,type,detail,severity}], coverage }` |
| 失败 | 未解析成功 → `ok=false`，提示先上传 |
| 无 LLM | 允许纯规则实现，须在结果或 `degraded` 中标明 |

其余 Skill（S2–S7）本模块：**注册表预留 + 可空实现**；不得堵死「新增 Skill 只改注册表」的扩展点。

---

## 6. 数据与存储

### 6.1 ResumeJSON

同开发 SOP §2.4（含 `parse_warnings`；禁止编造）。

### 6.2 三层存储（简历）

| 层 | 位置 | 参与检索 |
| --- | --- | --- |
| 原始 | `data/raw/...` | 否 |
| 结构化 | Postgres `resumes.parsed` | 否（供工具） |
| 向量 | Chroma `resume_chunks` | 是 |

### 6.3 必须组件

| 组件 | 要求 |
| --- | --- |
| PostgreSQL | **必须**；业务表 + Checkpoint + Store 同库 |
| Redis | 熔断/限流 |
| ChromaDB | 本地持久化 `data/chroma` |
| Docker Compose | `postgres` + `redis`（及文档化一键启动） |

---

## 7. 登录与鉴权

| 项 | 要求 |
| --- | --- |
| 不做固定 `dev-user` | 所有简历按真实 `user_id` 隔离 |
| 首期方案（建议） | 邮箱/用户名 + 密码注册登录；JWT（或 session cookie） |
| API | `POST /api/auth/register`、`POST /api/auth/login`、`GET /api/auth/me` |
| 前端 | 登录/注册页；未登录访问 `/resume` 跳转登录 |
| 安全底线 | 密码哈希存储；简历 API 强制鉴权；禁止跨用户读简历 |

> 若你希望改成「仅邮箱魔法链接 / OAuth」，在确认项里指定，确认前不编码。

---

## 8. API 契约（本模块）

错误体：`{ code, message, detail? }`  
鉴权：除 `/api/health`、`/api/auth/*` 登录注册外，业务接口需登录。

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/auth/register` | 注册 |
| POST | `/api/auth/login` | 登录，发 token/session |
| GET | `/api/auth/me` | 当前用户 |
| POST | `/api/resume/upload` | 上传解析；可触发诊断；覆盖新版本前可走 interrupt |
| GET | `/api/resume` | 当前用户版本列表 |
| GET | `/api/resume/{id}` | 详情 + diagnosis |
| POST | `/api/resume/{id}/diagnose` | 重跑 S1 |
| POST | `/api/chat/stream` | SSE 对话（简历 thread） |
| POST | `/api/chat/resume` | interrupt 后续跑 |
| GET | `/api/traces/{thread_id}` | 节点轨迹 |
| GET | `/api/health` | 含 postgres/redis 可达性 |
| GET | `/api/profile` | 读画像 |

上传/诊断响应字段仍含 `parsed`、`diagnosis`、`parse_warnings`（同前一版语义，但绑定登录用户）。

SSE 事件：`node_start/end`、`token`、`tool_call/result`、`retrieval`、`compression`、`degraded`、`interrupt`、`done`、`error`。

---

## 9. 前端

| 页面 | 要求 |
| --- | --- |
| `/login` `/register` | 登录注册 |
| `/` | 工作台壳：简历卡可进；其它模块可「即将开放」 |
| `/resume` | 上传 / 版本 / 预览 / issues / warnings；可开诊断会话 |
| 模块外壳 | 步骤条（节点进度）+ 对话区 + 轨迹/降级横幅（对齐原型模块内页思路） |

技术：React + TS + Vite + Router + TanStack Query + Zustand（会话流）。

---

## 10. 工程与 Docker

```text
docker compose up -d postgres redis
# 后端 uv + FastAPI；前端 Vite
```

- Postgres **禁止**用 SQLite 替代（你已确认必须 Postgres）。  
- 本机若无 Docker：需先安装 Docker Desktop（Windows），再拉起 compose。  
- **编码未授权前**：不创建业务代码；Docker 安装属环境准备，与编码授权分离。

---

## 11. 验收清单（确认 SPEC 且授权后执行）

### 技术亮点

- [ ] 10 节点图可编译、可跑、可导出可视化  
- [ ] 3 条条件边行为符合 §4.2（含改写上限）  
- [ ] 简历诊断路径可演示 Tool + Skill +（可选）MCP Resource  
- [ ] 故障注入：超时重试 / 熔断 / 降级标注可见  
- [ ] checkpoint 重启续跑；interrupt 确认流可走通  
- [ ] 压缩或截断降级留痕  
- [ ] 画像跨会话可读  

### 产品

- [ ] 注册登录后上传 → 预览 → 问题清单  
- [ ] 跨用户简历不可见  
- [ ] SSE 轨迹与降级 UI  

### 数据

- [ ] Postgres + Redis 经 Docker 启动  
- [ ] 原始文件可溯源；无编造字段  

---

## 12. 相对 v1 的变更说明

| v1 | v2（本版） |
| --- | --- |
| 2.2 大量「本轮不做」 | **技术项都要做**；产品页仅薪资/投递等可占位 |
| 无独立技术亮点章 | **§3–4 作为 Agent 亮点说明书** |
| 未列全 10 节点 | **完整节点表 + 简历路径图** |
| `dev-user` | **登录鉴权** |
| Postgres 可商量 SQLite | **必须 Postgres + Docker** |
| 薄 CRUD 切片 | **模块 + 完整编排骨架同交付** |

---

## 13. 待用户确认项

1. **是否采纳本 SPEC v2**（含 §3–4 技术亮点与 10 节点）？  
2. 登录首期是否采用 **用户名/邮箱 + 密码 + JWT**？（或你指定其它方案）  
3. S2–S7 是否接受 **注册表预留 + 空壳**，本模块只做满 S1？  
4. 工作台其它模块卡是否接受 **「即将开放」占位**？  
5. Docker Desktop 需本机安装：是否由你在审批通过后安装，或你本地已装好告知我？  
6. 确认后是否授权「按 SPEC v2 开工」？（当前默认：**不授权**）
