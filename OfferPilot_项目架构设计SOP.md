# OfferPilot 项目开发 SOP —— 架构设计说明

> 文档类型：架构设计说明（Architecture Design Spec）
> 文档定位：本文件是「实施蓝图」而非「实现代码」。它描述系统长什么样、模块怎么切、数据怎么流、接口怎么定、验收怎么判。开发（含 AI 编码助手）据此编写代码。
> 交付约定：全文不含实现代码，仅含结构、契约、策略、字段与验收标准。

---

## 0. 文档说明

### 0.1 读者与用途

| 读者 | 用途 |
| --- | --- |
| 独立开发者（你） | 按章推进，每章即一个可验收工作包 |
| AI 编码助手 | 作为唯一事实来源，避免自由发挥；每章末尾的「验收标准」即完成定义 |
| 评审/答辩 | 第 2、8、11 章是体现工程深度的三章 |

### 0.2 编写与阅读约定

- 名词统一：**Agent** 指本项目的编排主体；**Skill** 指方法论封装；**Tool** 指可被调用的原子能力；**MCP** 指能力供给协议层。
- 优先级：`必须` > `应该` > `可以`。标 `必须` 的项是验收硬门槛。
- 凡涉及外部数值（阈值、指标）的，均在正文给出「初始值 + 调整时机」，不要照抄死值。
- 本文的「图」用于表达结构，不作为代码；mermaid 图仅示意节点与流向。

### 0.3 本项目的边界（不做什么）

- 不做招聘平台爬取的绕过策略，不存储他人简历，不做批量代投。
- 不做简历造假类改写（虚构经历、伪造量化数据）。
- 不承诺 offer 结果，产品定位是「陪跑与决策辅助」。

---

## 1. 项目概述

### 1.1 项目名

**OfferPilot** —— AI 求职陪跑 Agent

### 1.2 一句话定位

把「简历诊断 → 岗位匹配 → 差距补齐 → 模拟面试 → 薪资谈判 → 投递跟进」串成一条**有状态、可中断、可评测**的 Agent 长链路，用一份简历 + 一个画像，跑完整个求职周期。

### 1.3 项目背景

求职是一个**跨周甚至跨月**的任务，天然具备三个特征，正好对应 Agent 工程的三类难题：

1. **信息散**：简历、JD、面经、薪资行情分布在四处，需要检索增强（RAG）统一入口。
2. **外部依赖会失败**：招聘站点限流、官网超时、模型限额，需要超时/重试/熔断/降级。
3. **过程要连续**：一次沟通中断后不能从头再来，需要 checkpoint 与长期记忆。

现有工具的不足：简历工具只做单点打分、面试工具只出题、求职管理工具只是看板——**没有任何工具把「诊断—匹配—准备—投递—复盘」闭环串起来**，更没有把 Agent 的工程机制（熔断、压缩、评测）真实落地。本项目要做的是这个闭环。

### 1.4 目标用户与核心场景

| 用户类型 | 核心场景 | 画像特征 |
| --- | --- | --- |
| 应届生 | 无实习经历，需求是「怎么把课程项目写像样」+ 基础题准备 | 目标明确，技能栈浅 |
| 3–5 年社招 | 跳槽加薪，需求是「匹配度诊断 + 面试深挖」 | 技能栈深，重视薪资与加班 |
| 转行者 | 原有经验迁移，需求是「差距补齐路径」 | 需要图谱化指引 |

三类用户对同一句提问应得到**不同详略与不同权重**的答案——这是画像驱动的落点。

### 1.5 项目目标

| 类型 | 目标 |
| --- | --- |
| 能力目标 | 完整覆盖 RAG、MCP、Tool Use、Workflow、超时重试、降级熔断、checkpoint、上下文压缩、Skill、长期记忆与画像、Agent 评测、RAG 评测共 12 项能力 |
| 业务目标 | 单用户一个求职周期内可完成 ≥10 次有效会话，模拟面试完成 ≥3 轮 |
| 量化目标 | RAG 四指标达标（见 11.1）、Agent 任务成功率 ≥0.80、压缩后 token 下降 ≥40% 且准确率不降 |
| 演示目标 | 一条可演示主线：上传简历 → 匹配 JD → 看到差距图谱 → 模拟面试 → 生成复盘报告 |

### 1.6 设计原则（六条，贯穿全文）

1. **能力交给 MCP，方法交给 Skill**：MCP 解决「能拿什么数据、能调什么系统」，Skill 解决「这类事该怎么做」。
2. **状态交给 Store，质量交给评测**：凡是需要跨会话保留的，落 Store/PostgreSQL；凡是判断「有没有变好」的，必须量化。
3. **原始层不参与检索**：PDF、网页快照只做归档与溯源，不进向量库。
4. **每一次降级都要留痕**：降级不是静默兜底，必须写状态并在答案中标注缺口。
5. **失败可重放**：任何节点失败后，能在同一 thread 上恢复，而不是重跑全图。
6. **评测先于优化**：没有基线数据的优化不做，先跑三档对照再调参数。

---

## 2. 技术栈与能力映射

### 2.1 技术栈总表

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 前端语言 | TypeScript 5.x | 全量类型，禁用 any |
| 前端框架 | React 18 | 函数组件 + Hooks |
| 前端构建 | Vite | 开发热更新，产物静态化 |
| 前端路由 | React Router v6 | 模块页与工作台路由 |
| 前端服务端状态 | TanStack Query | 缓存、失效、重试策略统一在此层 |
| 前端客户端状态 | Zustand | 会话态、流式缓冲、面板开关 |
| 前端表单/校验 | React Hook Form + Zod | 与后端 schema 对齐 |
| 前端样式 | Tailwind CSS | 原子类 + 少量设计令牌 |
| 后端语言 | Python 3.12 | 异步优先 |
| 后端包管理 | **uv** | 依赖锁定与虚拟环境统一用 uv |
| 后端框架 | FastAPI | HTTP + SSE 流式 |
| 编排 | **LangGraph** | StateGraph + Checkpointer + Store |
| 模型接入 | LangChain 兼容层 | 便于换模型 |
| 向量库 | **ChromaDB** | 数据量不大，本地优先，无需独立部署服务 |
| 关系库 | PostgreSQL | 业务表 + LangGraph Checkpoint + Store |
| 缓存/计数 | Redis | 熔断计数、限流、热点缓存 |
| 对象存储 | 本地磁盘（可换 S3 协议） | 存 PDF 原文与网页快照 |
| 上下文压缩 | **Headroom** | 开源上下文压缩层，支持可逆压缩 |
| 追踪 | LangSmith | 节点级输入输出、延迟、token |
| RAG 评测 | RAGAS | 无参考评估，LLM 当评委 |
| Agent 评测 | 自建评测框架 | 任务成功率、工具准确率等 |

> 向量库选型说明：本项目单用户语料在万级 chunk 量级，ChromaDB 的本地持久化模式足以支撑，且省掉一个独立服务；但**必须**用名字空间字段做逻辑隔离，不能依赖「一个用户一个库」。

### 2.2 能力映射总表（12 项技术点 → 落点 → 验收信号）

| # | 技术点 | 落在哪一层/模块 | 具体落点 | 验收信号 |
| --- | --- | --- | --- | --- |
| 1 | RAG | 数据层 + `retrieve` 节点 | 4 类语料、3 层存储、3 张 Chroma 集合、混合检索 | 检索命中率与 context_precision 达标 |
| 2 | MCP | 能力层 | 自建 MCP Server（4 Tools/4 Resources/3 Prompts）+ Headroom MCP | 宿主能列出并调用全部工具与资源 |
| 3 | Tool Use | 能力层 + `plan`/`execute_tools` 节点 | 6 个内部 Tool，Pydantic 定义入参 | 一次会话可连续调 ≥2 个工具且参数正确 |
| 4 | Workflow | 编排层 | 10 节点 StateGraph + 3 条条件边 | 图可编译、可运行、可导出可视化 |
| 5 | 超时重试 | 编排层容错 | 节点级 timeout + RetryPolicy | 注入超时后自动重试且最终成功或降级 |
| 6 | 降级熔断 | 编排层容错 | 熔断器（Redis 计数）+ `error_handler` 降级边 | 注入连续失败后触发熔断，答案带降级标注 |
| 7 | checkpoint | 持久化 | PostgresSaver，thread_id 绑定会话 | 杀进程重启后同 thread 续跑，状态不丢 |
| 8 | 上下文压缩 | `compress` 节点 | Headroom 图节点方式 + 可逆取回 | 压缩比 ≥40%，答案准确率不下降 |
| 9 | Agent Skill | 编排层子图 | 7 个 Skill 子图 + 统一契约 | 新增 Skill 不改主干代码 |
| 10 | 长期记忆与画像 | 记忆层 | Store（画像/事件）+ 300–500 字摘要注入 | 新会话能复述上次进展，答案随画像变化 |
| 11 | Agent 评测 | 评测层 | 5 指标 + 三档对照 | 输出对照报告，工具链增益可量化 |
| 12 | RAG 评测 | 评测层 | RAGAS 4 指标 + 阈值门槛 | 4 项指标均过阈值，CI 卡口生效 |

---

## 3. 系统架构

### 3.1 分层架构

| 层 | 职责 | 不做什么 |
| --- | --- | --- |
| 前端层 | 展示、交互、流式渲染 | 不做业务判断与检索 |
| 接口层（FastAPI） | 会话管理、鉴权、SSE 网关、参数校验 | 不做编排逻辑 |
| 编排层（LangGraph） | 状态机、路由、容错、Skill 调度 | 不直接访问数据库驱动 |
| 能力层 | Skill 子图、内部 Tool、MCP Client | 不持有会话状态 |
| 数据层 | PG / Chroma / Redis / 对象存储 | 不做业务逻辑 |
| 支撑层 | LangSmith、日志、评测任务 | — |

### 3.2 架构图

```mermaid
flowchart TB
  FE["前端层：React + TS 工作台 / 模块页 / SSE 流"]
  API["接口层：FastAPI 会话管理 / 流式网关 / 校验"]
  ORCH["编排层：LangGraph StateGraph（10 节点 + 容错三件套 + Checkpointer）"]
  SKILL["能力层：Skill 子图 ×7（方法论）"]
  TOOL["能力层：内部 Tool ×6（原子能力）"]
  MCPC["能力层：MCP Client"]
  MS["外部：自建 OfferPilot MCP Server"]
  HR["外部：Headroom MCP Server（压缩）"]
  PG["数据：PostgreSQL（业务表 + Checkpoint + Store）"]
  CH["数据：ChromaDB（向量检索）"]
  RD["数据：Redis（熔断 / 限流 / 缓存）"]
  OS["数据：对象存储（PDF / 快照归档）"]
  OB["支撑：LangSmith / 日志 / 评测任务"]

  FE --> API --> ORCH
  ORCH --> SKILL
  ORCH --> TOOL
  ORCH --> MCPC
  MCPC --> MS
  MCPC --> HR
  ORCH --> PG
  ORCH --> RD
  TOOL --> CH
  SKILL --> CH
  ORCH --> OS
  ORCH --> OB
```

### 3.3 一次会话的端到端数据流

1. 前端发起流式请求，携带 `user_id` 与 `session_id`。
2. 接口层校验后，把请求交给编排层，`thread_id = user_id:session_id`。
3. `load_profile` 从 Store 读画像；`route_intent` 判定走闲聊/问答/任务。
4. `retrieve` 混合检索；`grade_docs` 给文档打分，不达标则 `rewrite_query` 重试（最多 2 轮）。
5. `plan` 决定要调哪些工具；`execute_tools` 执行（含超时、重试、熔断）。
6. `compress` 压缩工具输出与检索片段；`generate` 生成答案并附引用。
7. 每步状态由 Checkpointer 落库，前端通过 SSE 增量收到节点事件与 token。
8. `reflect_write` 抽取画像增量写回 Store。
9. 若过程发生降级，答案携带 `degraded` 标记与缺口说明。

### 3.4 仓库目录结构（设计）

```
offerpilot/
├─ backend/
│  ├─ pyproject.toml            # uv 管理依赖
│  ├─ app/
│  │  ├─ main.py                # FastAPI 入口
│  │  ├─ api/                   # 路由层：session / chat / resume / jd / interview / eval
│  │  ├─ graph/                 # 编排层：state / nodes / edges / builder
│  │  │  ├─ state.py            # State 定义
│  │  │  ├─ nodes/              # 10 个节点各一文件
│  │  │  ├─ edges.py            # 3 条条件边
│  │  │  ├─ resilience/         # timeout / retry / circuit / fallback
│  │  │  └─ builder.py          # 图装配与编译
│  │  ├─ skills/                # 7 个 Skill（子图 + SOP 说明）
│  │  ├─ tools/                 # 6 个内部 Tool
│  │  ├─ mcp/                   # MCP client 与自建 server
│  │  ├─ rag/                   # 语料接入 / 切片 / 检索 / 评分
│  │  ├─ memory/                # 画像 / 事件 / 摘要注入
│  │  ├─ models/                # Pydantic schema
│  │  ├─ eval/                  # RAGAS 与 Agent 评测脚本
│  │  └─ core/                  # 配置、日志、依赖注入
│  ├─ data/                     # 本地 Chroma 持久化、SQLite 备选
│  └─ tests/                    # 单元 + 故障注入 + 评测回归
├─ frontend/
│  ├─ package.json
│  ├─ src/
│  │  ├─ main.tsx / App.tsx
│  │  ├─ router/                # 路由表
│  │  ├─ pages/                 # 页面
│  │  ├─ components/            # 通用组件与业务组件
│  │  ├─ api/                   # 请求封装 + SSE 客户端
│  │  ├─ store/                 # Zustand
│  │  └─ styles/                # 设计令牌
│  └─ index.html
├─ storage/                     # 对象存储目录：pdf / snapshot
├─ scripts/                     # 建库、灌语料、跑评测
└─ docs/                        # 本 SOP、接口文档、评测报告
```

---

## 4. RAG 设计

### 4.1 存什么：四类语料

RAG 的语料必须**来源明确、边界清晰**，否则检索出来的是噪声。

| 代号 | 语料 | 来源 | 规模（单用户） | 更新频率 |
| --- | --- | --- | --- | --- |
| A | **本人简历** | 用户上传 PDF | 1 份（可多版本） | 低（周级） |
| B | **目标 JD 库** | 招聘站点/企业官网抓取或用户粘贴 | 30–200 条 | 中（日级） |
| C | **面经题库** | 公开面经、高频题、答案要点 | 500–3000 条 | 低 |
| D | **技能—岗位图谱** | 技能定义、岗位所需技能、薪资与地域行情 | 200–1000 条 | 低（月级） |

**关键澄清：简历只有用户本人一份。** 系统不收集、不存储他人简历。所谓「简历库」在本项目里就是「你这一份简历的多个版本 + 结构化字段」，它们服务于：诊断、改写比对、投递记录关联。

### 4.2 三层存储与职责

| 层 | 存什么 | 介质 | 是否参与检索 |
| --- | --- | --- | --- |
| 原始层 | PDF 原文、网页快照 | 对象存储 | 否（仅溯源/下载/换解析器重跑） |
| 解析层 | 结构化简历 JSON、JD 结构化字段 | PostgreSQL | 否（供工具与结构化比对） |
| 分块层 | 文本块 + 向量 + metadata | ChromaDB | 是 |

### 4.3 为什么 PDF 不进向量库

- PDF 是**版式文件**，直接切块会把页眉、表格线、段落顺序喂进向量库，召回质量差。
- 正确顺序是：PDF → 解析为结构化 JSON → 按语义段落切块 → 入向量库。
- PDF 原文保留三个用途：答案引用可回溯到原始文件、解析器升级后可重跑、用户可下载预览。

### 4.4 ChromaDB 集合设计

三张集合，命名空间通过 metadata 过滤实现。

**集合 1：`resume_chunks`（本人简历切片）**

| metadata 字段 | 类型 | 示例 | 说明 |
| --- | --- | --- | --- |
| user_id | str | "u_1024" | 隔离键 |
| doc_type | str | "resume" | 固定值 |
| section | str | "project" | 教育/经历/项目/技能/评价 |
| version | str | "v2" | 简历版本号 |
| chunk_index | str | "3" | 块序号（转字符串） |
| updated_at | str | "2026-12-10T09:00:00" | ISO 字符串 |

**集合 2：`jd_chunks`（岗位描述切片）**

| metadata 字段 | 类型 | 示例 |
| --- | --- | --- |
| doc_type | str | "jd" |
| company | str | "某大厂" |
| role | str | "后端开发" |
| city | str | "北京" |
| level | str | "P6" |
| source_url | str | "https://..." |
| fetched_at | str | ISO 字符串 |
| chunk_index | str | "1" |

**集合 3：`knowledge_chunks`（面经题 + 技能图谱）**

| metadata 字段 | 类型 | 示例 |
| --- | --- | --- |
| doc_type | str | "faq" 或 "skill_graph" |
| topic | str | "缓存击穿" |
| tech_stack | str | "Redis" |
| source | str | "公开面经" |
| updated_at | str | ISO 字符串 |

**ChromaDB 使用纪律（必须遵守）**：

1. metadata 的键必须是字符串，值只支持字符串/整数/浮点/布尔；**统一全部转字符串**最稳，复杂结构序列化成 JSON 字符串。
2. 过滤用 `where` + `$eq/$and`，例如 `{"$and":[{"user_id":{"$eq":"u_1024"}},{"doc_type":{"$eq":"resume"}}]}`。
3. **修改 metadata 没有增量接口，必须「先删再插」**。
4. 避免使用保留字段名（id/document/distance 等）做 metadata 键。
5. 高频过滤字段（user_id、doc_type）建索引；单条 metadata 控制在 1KB 内。

### 4.5 切片与向量化策略

- **按语义结构切**，不按固定字数切：简历按 section 切，JD 按「职责/要求/加分项」切，面经按「题 + 答案要点」切。
- 块大小参考 300–600 字，重叠 15%；含代码或表格的块单独处理并保留表头。
- 向量模型：中文场景优先 `bge-m3` 或同类中文嵌入模型；**换模型必须重建全部集合**（向量维度与语义空间会变）。
- 每个块在入库前写入「来源 + section + 版本」，用于答案引用。

### 4.6 检索链路

1. **召回**：关键词召回（BM25 + 中文分词）与向量召回并行，各取 top-k（如 20）。
2. **融合**：用 RRF（倒数排名融合）合并两路结果，避免单一召回偏差。
3. **过滤**：按 `user_id` 与 `doc_type` 做 metadata 过滤，先过滤再排序，减少无效计算。
4. **重排**：用重排模型（如 `bge-reranker`）对合并结果打分，取 top-n（如 5）。
5. **评分**：`grade_docs` 节点判断「是否足以回答问题」，输出 相关 / 部分相关 / 无关 三档。

### 4.7 更新、隔离与删除策略

| 场景 | 策略 |
| --- | --- |
| 简历换版本 | 写新 `version`，旧版本保留，检索默认取最新版本 |
| JD 过期 | 按 `fetched_at` 定期清理，超过 30 天标记 stale，检索降权 |
| 用户注销 | 按 `user_id` 过滤一次性删除三个集合中的该用户数据 |
| metadata 修正 | 先 `delete` 再 `add`，禁止原地 update |

### 4.8 RAG 的失败与降级

- 检索为空：走「无检索直答」，答案标注「未命中个人语料」。
- 检索服务不可用：降级到关键词检索（BM25 单独跑）。
- 两次改写后仍不达标：降级到通用知识回答，并在答案中列出「缺口」。

---

## 5. Skill 设计

### 5.1 Skill 与 MCP 的边界

| 维度 | MCP | Skill |
| --- | --- | --- |
| 解决 | 模型「能用什么」 | 模型「该怎么用」 |
| 载体 | Server（Tools/Resources/Prompts） | 子图 + SOP 文本 |
| 变化频率 | 数据源变则变 | 方法论变则变 |
| 类比 | 工具箱 | 作业指导书 |

结论：**能力接 MCP，方法写 Skill，两者协作而非替代。**

### 5.2 Skill 统一契约

每个 Skill 必须声明以下五项，缺一不可：

| 项 | 说明 |
| --- | --- |
| 触发条件 | 什么意图路由到本 Skill |
| 输入假设 | 需要哪些状态字段、哪些资源可读 |
| 执行步骤 | 分步骤的 SOP，可含工具调用与检索 |
| 输出结构 | 固定字段的输出（便于前端渲染与评测） |
| 失败处理 | 依赖不可用时如何降级、如何标注 |

另外统一：每个 Skill 是一个可注册的子图，主图只通过路由调用它，不内联其逻辑。

### 5.3 七个 Skill 明细

| # | Skill | 触发 | 步骤要点 | 输出 | 失败处理 |
| --- | --- | --- | --- | --- | --- |
| 1 | 简历诊断 | 上传/选中简历 | 结构完整性 → STAR 检查 → 量化检查 → 关键词覆盖 | 问题清单（按严重度）+ 逐条改法 | 解析失败则提示重传，不猜内容 |
| 2 | JD 解析 | 提供 JD | 拆显性要求 / 加分项 / 隐性要求（年限、行业） | 结构化 JD 卡片 | 文本过短则要求补充 |
| 3 | 差距图谱 | 简历 + JD 就绪 | 技能对齐 → 缺口计算 → 影响岗位 → 补齐顺序 | 技能—岗位—项目因果链 | 缺一方则先引导补齐 |
| 4 | 简历改写 | 诊断/差距后 | 按差距清单逐句重写 → 保留事实 → 加量化 | 改写对照（原文/新文/理由） | 无事实依据的地方不改，标「待你补充」 |
| 5 | 模拟面试 | 明确面试意图 | 出题（按 JD 定制）→ 追问 → 评分 → 复盘 | 逐题评分 + 改进建议 + 复盘报告 | 用户中途退出则保存断点 |
| 6 | 薪资测算 | 询问薪资 | 城市/职级口径 → 区间推演 → 谈判话术 | 区间 + 底线 + 话术 | 数据不足则给区间占位并标注来源缺失 |
| 7 | 投递复盘 | 投递状态更新 | 状态回流 → 命中率归因 → 偏好调权 | 复盘结论 + 下一批投递建议 | 状态缺失则先补录 |

### 5.4 注册与路由

- 每个 Skill 暴露统一的注册元信息：名称、版本、触发意图标签、所需资源。
- 路由节点根据 `intent` 与画像（如目标岗位）选择 Skill；多个 Skill 可组合（如「简历诊断 + 差距图谱」）。
- 新增 Skill 只需注册，不改主干：这是「Skill 可扩展」的验收方式。

### 5.5 与记忆的衔接

Skill 产出中的**稳定事实**（如目标岗位、强项技能）经 `reflect_write` 写入画像；**过程事件**（如某次面试得分）写入事件流。下次调用 Skill 时先注入画像摘要，避免重复提问。

---

## 6. 工具（Tool）设计

### 6.1 内部工具清单

工具是「无状态、可复用、可单测」的原子能力。入参出参均用 Pydantic 定义，禁止裸字典。

| # | 工具 | 入参 | 出参 | 失败语义 |
| --- | --- | --- | --- | --- |
| 1 | `parse_resume` | 文件引用、user_id | 结构化简历 JSON | 文件损坏/不支持格式 → 明确报错，不返回半成品 |
| 2 | `extract_skills` | 文本 | 技能列表（含命中证据片段） | 空文本 → 空列表并提示 |
| 3 | `match_resume_jd` | resume_id、jd_id | 匹配分 + 差距项清单 | 任一不存在 → not_found |
| 4 | `gen_questions` | jd_id、resume_id、N | 题目列表（含考察点、难度） | 语料不足 → 降低 N 并标注 |
| 5 | `score_answer` | 题目、回答、评分标准 | 分数 + 维度拆解 + 建议 | 回答为空 → 提示重答 |
| 6 | `profile_patch` | user_id、增量字典 | 更新后的画像 | 冲突字段 → 保留新值并记版本 |

### 6.2 工具设计纪律

1. **参数靠类型标注，不靠字符串解析**：数值参数必须是数值类型，避免模型拼错。
2. **描述写「什么时候用、什么时候别用」**：例如「`match_resume_jd` 仅支持已有的 resume_id 与 jd_id，不支持传原始文本」。
3. **有副作用的工具必须显式标记**，并在执行前走人工确认（见 8.5）。
4. **返回要控制大小**：长输出先压缩再回灌（见 9）。
5. **工具与节点解耦**：节点负责决策与调度，工具只负责执行。

### 6.3 工具与节点的关系

- `plan` 节点产出工具调用计划；`execute_tools` 节点负责执行与容错。
- 工具失败不直接抛给用户，而是进入容错链路，最终由 `error_handler` 统一处理。

---

## 7. MCP 设计

### 7.1 三类原语与选型原则

| 原语 | 谁发起 | 特征 | 本项目用法 |
| --- | --- | --- | --- |
| Tools | 模型决定 | 有副作用或需构造参数、返回执行结果 | 查询、提交、写入类动作 |
| Resources | 宿主/用户选择 | 无副作用、按 URI 定位、模型只读 | 简历原文、JD、面经、画像摘要 |
| Prompts | 用户显式触发 | 预置模板、可带参数 | `/mock_interview`、`/resume_review` |

**选型铁律：能读的一律做 Resource，有副作用才做 Tool。** 把「读文件」做成 Tool 会导致每次读取都变成一次模型决策，既慢又贵。

### 7.2 自建 OfferPilot MCP Server

**Tools（4 个）**

| 工具 | 入参 | 说明 |
| --- | --- | --- |
| `query_jd` | keyword、city、level | 检索岗位库 |
| `search_faq` | tech_stack、topic | 检索面经题 |
| `fetch_company_info` | company | 拉取企业公开信息 |
| `submit_application` | user_id、jd_id、resume_version | **有副作用**，执行前需人工确认 |

**Resources（4 个）**

| URI | 内容 |
| --- | --- |
| `resume://{user_id}/raw` | 简历原始解析文本 |
| `jd://{company}/{role}` | 指定岗位 JD |
| `faq://{tech_stack}/{topic}` | 指定主题面经 |
| `profile://{user_id}/summary` | 300–500 字画像摘要 |

**Prompts（3 个）**

| 模板 | 参数 | 用途 |
| --- | --- | --- |
| `/mock_interview` | 岗位、轮次 | 一键进入模拟面试 |
| `/resume_review` | 简历版本 | 一键进入简历诊断 |
| `/jd_match` | jd_id | 一键进入匹配分析 |

### 7.3 Headroom MCP 接入

Headroom 自带 MCP Server，暴露三个工具，直接挂到 MCP Client：

| 工具 | 作用 | 本项目用法 |
| --- | --- | --- |
| `headroom_compress` | 压缩上下文 | 压缩工具输出与检索片段 |
| `headroom_retrieve` | 取回原文 | 模型需要细节时按 hash 取回 |
| `headroom_stats` | 统计压缩效果 | 写入观测，供评测对比 |

### 7.4 安全与合规边界

- 抓取只取公开页面，遵守 robots 与频控，不做登录绕过。
- 有副作用的工具（投递）必须人工确认，且不批量执行。
- 用户数据按 `user_id` 隔离，删除即彻底删除（含向量、原文、事件）。

---

## 8. Workflow 设计

### 8.1 State 字段（全部字段必须在 State 中显式声明）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| user_id | str | 用户标识 |
| session_id | str | 会话标识 |
| thread_id | str | 恢复键，= user_id:session_id |
| messages | list | 对话消息 |
| intent | str | 闲聊 / 问答 / 任务 |
| route | str | 选中的 Skill 或直答 |
| query | str | 原始查询 |
| rewritten_query | str | 改写后查询 |
| retrieved_docs | list | 检索结果 |
| doc_grades | list | 文档相关性评分 |
| retrieval_round | int | 检索轮次（上限 2） |
| plan | list | 工具调用计划 |
| tool_calls | list | 已发起的调用 |
| tool_results | list | 工具返回 |
| compressed_context | str | 压缩后上下文 |
| profile | dict | 用户画像 |
| profile_delta | dict | 画像增量 |
| answer | str | 最终答案 |
| citations | list | 引用来源 |
| degraded | bool | 是否发生降级 |
| fallback_used | str | 降级方式 |
| error_info | dict | 错误上下文 |
| retry_counts | dict | 各节点重试计数 |
| circuit_state | dict | 熔断器快照 |
| token_usage | dict | token 与压缩统计 |

### 8.2 节点表（10 个）

| # | 节点 | 职责 | 失败影响 |
| --- | --- | --- | --- |
| 1 | `load_profile` | 读 Store 画像并生成摘要 | 无画像则用默认值，不阻断 |
| 2 | `route_intent` | 分类并选路 | 分类失败则走通用问答 |
| 3 | `retrieve` | 混合检索 | 失败降级到关键词检索 |
| 4 | `grade_docs` | 文档相关性打分 | 打分失败按「部分相关」处理 |
| 5 | `rewrite_query` | 查询改写 | 改写失败则原查询重试一次 |
| 6 | `plan` | 生成工具计划 | 计划失败走直答 |
| 7 | `execute_tools` | 执行工具（含容错） | 单个失败不阻断，整体失败进降级边 |
| 8 | `compress` | 上下文压缩 | 压缩失败用截断兜底 |
| 9 | `generate` | 生成答案与引用 | 生成失败重试一次后降级 |
| 10 | `reflect_write` | 抽取画像增量并写回 | 写失败记入待重放队列，不影响本次回答 |

### 8.3 条件边（3 条）

1. **检索质量边**：`grade_docs` 后 → 充分进 `plan`；不足且 `retrieval_round < 2` 进 `rewrite_query`；不足且已达上限进「降级通用检索」。
2. **工具错误边**：`execute_tools` 抛致命错误 → `error_handler` 降级边 → 汇总到 `generate`。
3. **计划收敛边**：`plan` 判定仍需工具 → 回 `execute_tools`；否则 → `generate`。

### 8.4 容错三件套

| 机制 | 初始值 | 调整时机 |
| --- | --- | --- |
| 超时 | 工具调用 8s、LLM 60s、整图 180s | 按 P95 实测调整 |
| 重试 | 最多 3 次，指数退避；仅网络/限流类异常可重试，参数错误不重试 | 重试率过高时检查上游 |
| 熔断 | 60s 窗口内同工具失败 5 次 → 打开 30s；半开放 1 个探测请求 | 误熔断多则放宽阈值 |
| 降级 | 缓存命中 → 静态知识 → 明确告知缺口 | 降级率 >10% 需排查 |

**熔断计数必须放 Redis**，不能放进程内存——多副本下内存计数等于没熔断。

### 8.5 Checkpoint 与人工介入

- Checkpointer 用 **PostgresSaver**，`thread_id = user_id:session_id`；同一个 thread 可随时恢复。
- **checkpointer 与 Store 必须同后端（都用 PostgreSQL）**，否则恢复时状态撕裂。
- 有副作用的动作（提交投递、覆盖简历版本）前调用中断机制暂停，把控制权交回前端，用户确认后再恢复执行。
- 前端需支持「中断 → 确认 → 续跑」的交互（见 13.4）。

### 8.6 Workflow 图

```mermaid
flowchart TD
  S([入口]) --> N1["load_profile"]
  N1 --> N2["route_intent"]
  N2 --> N3["retrieve"]
  N3 --> N4["grade_docs"]
  N4 -->|充分| N6["plan"]
  N4 -->|不足 且 轮次小于2| N5["rewrite_query"]
  N5 --> N3
  N4 -->|不足 且 轮次达上限| DEG["降级：通用检索"]
  DEG --> N6
  N6 -->|需要工具| N7["execute_tools"]
  N6 -->|不需要| N9["generate"]
  N7 --> N8["compress"]
  N8 --> N9
  N7 -.->|致命错误| EH["error_handler 降级边"]
  EH --> N9
  N9 --> N10["reflect_write"]
  N10 --> E([出口])
```

---

## 9. 上下文压缩设计

### 9.1 压缩位置与时机

- 压缩对象：**工具输出、检索片段、长历史**；**不压**用户消息与系统提示。
- 位置：`execute_tools` 之后、`generate` 之前单独一个 `compress` 节点。
- 触发：单次工具输出超过约 2000 token，或累计上下文超过约 8000 token 才压；短内容直接放行。

### 9.2 两种接入形态与选择

| 形态 | 做法 | 压缩比参考 | 何时用 |
| --- | --- | --- | --- |
| 图节点方式 | 在工具节点与生成节点之间插入压缩节点 | 高（长 JSON 场景可显著下降） | **默认选它**：输出只给模型读 |
| 工具包装方式 | 把压缩包在工具外层 | 低（约一成） | 下游还要解析 JSON 结构时 |

铁律：**输出只给模型读 → 图节点；下游要解析结构 → 工具包装**。为了压缩比而压坏 JSON 结构是得不偿失的。

### 9.3 可逆压缩与取回

- 压缩后原文按 hash 存本地缓存，模型需要细节时调用取回工具（`headroom_retrieve`）拿回原文。
- 这保证压缩**不丢证据**：答案里的引用仍可回溯到完整原文。

### 9.4 触发与降级

- 压缩服务不可用：直接做「Top-K 截断 + 保留异常行/关键字段」，并标注 `compressed_by=truncate`。
- 压缩后若模型仍报信息不足，允许一次取回放大，再压一次（最多两轮，防抖动）。

### 9.5 验收指标

| 指标 | 门槛 |
| --- | --- |
| token 下降比例 | ≥ 40% |
| 答案准确率变化 | 不下降（与不压缩基线对比） |
| 取回次数 | 平均 ≤ 1 次/会话 |

---

## 10. 长期记忆与用户画像

### 10.1 三层记忆

| 层 | 存什么 | 介质 | 键 |
| --- | --- | --- | --- |
| 画像记忆 | 稳定事实与偏好 | Store | `("users", user_id, "profile")` |
| 情景记忆 | 投递、面试、诊断等事件流 | Store | `("users", user_id, "events")` |
| 会话记忆 | 当前对话上下文 | Checkpointer | thread_id |

### 10.2 画像 JSON 结构

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| 目标岗位 | object | 方向、城市、职级、期望薪资 |
| 技能栈 | list | 每项含名称、熟练度、证据（来自哪段经历） |
| 经历 | object | 年限、学历、行业 |
| 偏好 | object | 公司类型、加班容忍、技术方向 |
| 沟通偏好 | object | 风格（直接/铺垫）、详略 |
| 待办 | list | 未完成的动作项 |
| 更新时间 | str | ISO 时间戳 |

### 10.3 画像摘要模板（300–500 字）

摘要按固定顺序渲染，便于模型稳定利用：

1. **身份与目标**：一句话（谁、什么方向、什么城市、什么期望）。
2. **强项**：3–5 条（技能 + 证据）。
3. **短板**：2–3 条（与目标的差距）。
4. **偏好**：公司类型、加班、沟通风格。
5. **待办**：当前未完成项 2–3 条。
6. **上次进展**：上一次会话到哪一步。

> 摘要注入系统提示，体积控制在 300–500 字：太短丢信息，太长挤占上下文。

### 10.4 更新与覆盖规则

- 会话末尾由 `reflect_write` 抽取增量，与旧画像做 diff 后**覆盖写**。
- 新事实覆盖旧事实（如期望薪资更新），旧值进事件流便于回溯。
- 冲突（自相矛盾的偏好）不静默丢弃，而是在下次交互中向用户确认。

### 10.5 记忆唤醒与画像驱动检索

- **唤醒**：进入新会话先回放「上次聊到哪、哪些岗位待跟进」，避免用户重复交代。
- **驱动检索**：按画像调整检索权重与答案详略。例如应届生看到更多基础题与项目包装建议，3–5 年社招看到更多架构深挖与薪资谈判内容；信息架构类用户重结构、业务类用户重结论。
- **驱动路由**：画像中的目标方向影响 Skill 选择（如后端方向优先命中缓存/并发类面经）。

---

## 11. 评测体系

### 11.1 RAG 评测（RAGAS 四指标）

| 指标 | 含义 | 初始门槛 |
| --- | --- | --- |
| faithfulness | 答案陈述是否被检索上下文支持（防幻觉） | ≥ 0.85 |
| answer_relevancy | 答案是否正面回答问题 | ≥ 0.80 |
| context_precision | 检索上下文的信噪比 | ≥ 0.75 |
| context_recall | 检索是否覆盖回答问题所需的全部信息 | ≥ 0.80 |

- 评估输入四元组：question、answer、contexts、ground_truths（唯一人工标注项）。
- **评委模型与温度必须固定**，否则分数抖动，无法判断优化是否有效。

### 11.2 Agent 评测（五指标）

| 指标 | 定义 | 门槛 |
| --- | --- | --- |
| 任务成功率 | 一次会话完成预期任务的比率 | ≥ 0.80 |
| 工具调用准确率 | 工具选对且参数正确的比率 | ≥ 0.85 |
| 平均交互轮数 | 完成任务所需轮数 | ≤ 6 |
| 熔断/降级触发率 | 触发容错的比例 | ≤ 0.10 |
| 端到端延迟与成本 | P95 延迟、单次 token 成本 | P95 ≤ 15s |

### 11.3 三档对照实验

| 档位 | 配置 | 目的 |
| --- | --- | --- |
| 纯 LLM | 不给检索、不给工具 | 下界基线 |
| 单 RAG | 只给检索，不给工具 | 量化检索增益 |
| 全工具 Agent | 检索 + 工具 + 容错 | 量化工具链与工程的增益 |

三档跑同一套评测集，输出对照报告：**这是证明「工程机制有用」的核心材料。**

### 11.4 评测集构造与标注

- 规模 80–120 条任务，覆盖四类语料与七个 Skill。
- 每条含：输入、标准要点、期望工具序列、期望引用来源。
- 构造方式：大模型合成初稿 + 人工修订，人工确认比例为 100%（合成不等于可信）。

### 11.5 CI 门槛与回归

- 每次改动跑固定评测集，四项 RAG 指标与三项 Agent 关键指标不过门槛即阻断合并。
- 阈值调整必须留档（改了哪个值、为什么、前后对比）。

### 11.6 可观测

- LangSmith 记录每节点输入输出、延迟、token。
- 关键埋点：检索轮次、压缩比、熔断次数、降级次数、取回次数。
- 定位原则：答案差先看检索是否召回，再看生成是否忠实。

---

## 12. 前后端 API 契约

### 12.1 通用约定

- 统一前缀 `/api`，JSON 交互，SSE 用于流式。
- 请求头带 `X-User-Id`（开发期）与 `X-Session-Id`。
- 时间统一 ISO 8601；错误统一结构 `{code, message, detail, degraded}`。
- 分页统一 `page/size` 与 `total`。

### 12.2 接口清单

| 方法 | 路径 | 用途 | 请求要点 | 响应要点 |
| --- | --- | --- | --- | --- |
| POST | `/api/session` | 创建会话 | user_id | session_id、thread_id |
| GET | `/api/session/{id}/history` | 拉历史 | — | 消息列表 + 状态快照 |
| POST | `/api/chat/stream` | 流式对话 | query、session_id | SSE 事件流 |
| POST | `/api/chat/resume` | 中断后恢复 | session_id、确认结果 | SSE 事件流 |
| POST | `/api/resume/upload` | 上传简历 | 文件 | resume_id、结构化预览 |
| GET | `/api/resume/{id}` | 取简历 | — | 结构化 JSON + 版本列表 |
| POST | `/api/jd/match` | JD 匹配 | resume_id、jd_id 或 JD 原文 | 匹配分 + 差距项 |
| GET | `/api/gap-graph` | 差距图谱 | resume_id、jd_id | 节点 + 边 |
| POST | `/api/interview/start` | 开始面试 | jd_id、resume_id | interview_id、首题 |
| POST | `/api/interview/{id}/answer` | 提交回答 | answer | 追问或评分 |
| POST | `/api/interview/{id}/finish` | 结束面试 | — | 复盘报告 |
| GET | `/api/salary/estimate` | 薪资测算 | city、level、role | 区间 + 话术 |
| GET | `/api/application/list` | 投递列表 | 状态过滤 | 列表 + 统计 |
| PATCH | `/api/application/{id}` | 更新投递状态 | status | 更新后记录 |
| GET | `/api/profile` | 读画像 | — | 画像 JSON + 摘要 |
| PATCH | `/api/profile` | 改画像 | 增量字段 | 更新后画像 |
| GET | `/api/eval/report` | 评测报告 | run_id | 指标 + 三档对照 |
| GET | `/api/health` | 健康检查 | — | 依赖状态 |

### 12.3 流式事件协议（SSE）

| 事件 | 载荷 | 前端处理 |
| --- | --- | --- |
| `node_start` | 节点名 | 点亮步骤条 |
| `node_end` | 节点名、耗时 | 记录轨迹 |
| `token` | 文本片段 | 追加到答案区 |
| `tool_call` | 工具名、参数 | 追加到轨迹面板 |
| `tool_result` | 工具名、摘要、耗时 | 追加到轨迹面板 |
| `retrieval` | 命中数、来源 | 更新上下文面板 |
| `compression` | 压缩比、取回可用 | 更新用量面板 |
| `degraded` | 原因、缺口 | 顶部降级横幅 |
| `interrupt` | 待确认动作 | 弹确认框 |
| `done` | 引用、token 统计 | 收尾、刷新画像 |
| `error` | code、message | 错误态 |

### 12.4 错误码

| 码 | 含义 | 前端表现 |
| --- | --- | --- |
| E_VALIDATION | 参数错误 | 表单提示，不重试 |
| E_NOT_FOUND | 资源不存在 | 引导重新选择 |
| E_TOOL_TIMEOUT | 工具超时 | 轨迹标注重试中 |
| E_TOOL_RATE_LIMIT | 限流 | 提示稍后，自动退避 |
| E_CIRCUIT_OPEN | 熔断打开 | 显示降级横幅 |
| E_DEGRADED | 降级答复 | 标注缺口 |
| E_LLM_LIMIT | 模型限额 | 提示并保存断点 |
| E_INTERNAL | 内部错误 | 展示 trace_id 便于排查 |

---

## 13. 前端设计

### 13.1 页面清单与路由

采用「单入口大菜单 + 模块页」结构：工作台是所有能力的总入口，点击卡片进入对应 Agent 模块。

| 路由 | 页面 | 说明 |
| --- | --- | --- |
| `/` | 工作台（大菜单） | 模块卡片网格 + 画像侧栏 + 待办 + 最近会话 |
| `/resume` | 简历分析 | 上传/选择简历，展示问题清单 |
| `/jd` | JD 匹配 | 粘贴 JD，展示匹配分与差距项 |
| `/gap` | 差距图谱 | 图可视化，点击节点看补齐建议 |
| `/interview` | 模拟面试 | 对话式面试，实时评分 |
| `/salary` | 薪资测算 | 区间推演 + 谈判话术 |
| `/application` | 投递跟踪 | 状态看板 + 复盘结论 |
| `/profile` | 我的档案 | 画像编辑与摘要预览 |
| `/eval` | 评测面板 | 指标表 + 三档对照（演示用） |
| `/settings` | 设置 | 模型、数据源、隐私 |
| `/session/:id` | 会话详情 | 从工作台或历史进入的完整会话记录 |

路由设计要点：模块页共用同一套「模块外壳」（步骤条 + 对话区 + 右侧面板），只有内部内容不同，避免每个模块重写一遍布局。

### 13.2 组件划分

```
App
└─ AppShell（布局：TopBar + SideNav + Outlet）
   ├─ TopBar（Logo / 画像胶囊 / 头像）
   ├─ SideNav（模块导航）
   └─ 页面
      ├─ WorkbenchPage
      │  ├─ ModuleCardGrid → ModuleCard（图标/标题/说明/状态标签）
      │  ├─ ProfileSummaryCard
      │  ├─ TodoCard
      │  └─ RecentSessionsCard
      ├─ ModuleConsole（通用模块外壳）
      │  ├─ StepBar（出题/追问/评分/复盘等步骤）
      │  ├─ ChatPanel → MessageBubble / Composer
      │  ├─ TracePanel → ToolTraceList
      │  ├─ ContextPanel → ProfileCard / ReferenceList
      │  ├─ UsagePanel → TokenMeter / CompressionBadge
      │  └─ RunControls（结束并生成复盘）
      ├─ ProfilePage → ProfileForm / ProfileSummary
      └─ EvalPage → MetricTable / ExperimentChart
共享组件：Pill、StepBar、EmptyState、ErrorState、DegradedBanner、InterruptDialog、SourceTag
```

组件职责边界：

- `ModuleConsole` 只负责布局与事件转发，不含业务逻辑。
- `ChatPanel` 负责消息渲染与流式追加；`TracePanel` 只读展示工具轨迹。
- `DegradedBanner` 是降级的唯一出口，任何降级信息只经它展示。
- `InterruptDialog` 承接人工确认，确认结果回传 `/api/chat/resume`。

### 13.3 状态管理方案

| 状态类型 | 归属 | 工具 | 说明 |
| --- | --- | --- | --- |
| 服务端状态 | 画像、简历、JD、投递、评测 | TanStack Query | 统一缓存与失效，失败重试策略在此层 |
| 会话状态 | 当前会话、流式缓冲、步骤态 | Zustand | 高频更新，避免污染 Query 缓存 |
| 路由状态 | 当前模块、会话 id | React Router | — |
| 表单状态 | 画像编辑、设置 | React Hook Form + Zod | 与后端 schema 对齐 |
| 流式归约 | SSE 事件 → 视图状态 | 事件归约器 | 每个事件类型有明确归约规则 |

关键约定：

- 流式 token 不逐字写 Zustand 全局，先本地缓冲、按帧提交，避免重渲染抖动。
- SSE 断线后按 `session_id` 拉历史补齐，再继续接收（断点续传）。
- 降级、熔断、中断等异常态有独立状态位，UI 与之绑定。

### 13.4 关键交互流程

1. **进入模块**：工作台点卡片 → 进对应路由 → 模块外壳加载 → 自动拉取所需资源（如画像、简历）。
2. **发起对话**：输入 → 建立 SSE → 依次收到 `node_start/token/tool_call/...` → 流式渲染。
3. **中断确认**：收到 `interrupt` → 弹确认框 → 用户确认 → 调 `/api/chat/resume` → 继续流。
4. **降级提示**：收到 `degraded` → `DegradedBanner` 顶部提示 → 答案中标注缺口。
5. **结束并生成报告**：点「结束并生成复盘」→ 触发 Skill 7 或复盘 Skill → 生成可下载报告。

### 13.5 原型图

**图 1：工作台首页（大菜单式总入口）**

![OfferPilot 工作台首页原型图](assets/OfferPilot_原型图_工作台首页.png)

设计说明：顶部为品牌与实时画像胶囊；左侧为模块导航；主体是六张模块卡片（简历分析、JD 匹配、差距图谱、模拟面试、薪资测算、投递跟踪），每张卡带状态标签，点击进入对应 Agent；右侧为画像摘要、待办与最近会话。**整页即一个大菜单，任意模块一键直达。**

**图 2：模块内页（以模拟面试为例）**

![OfferPilot 模拟面试模块原型图](assets/OfferPilot_原型图_模块内页_模拟面试.png)

设计说明：顶部是返回入口与步骤条（出题 → 追问 → 评分 → 复盘）；左侧是对话区（面试官提问 / 用户回答 / 追问 / 输入框）；右侧是工具调用轨迹、上下文命中来源与用量压缩面板。**这一套外壳被七个模块复用**，只是步骤条与右面板内容不同。

### 13.6 视觉与响应式约定

- 设计令牌：主色、成功、警示、灰阶各一组，组件不写死颜色。
- 卡片圆角统一、阴影克制，信息密度优先。
- 断点：≥1280 三栏（导航 + 主体 + 右面板）；768–1280 收起右面板为抽屉；<768 单列，导航转底部。
- 可访问性：所有交互元素可键盘操作，降级与错误信息用文字而非仅颜色表达。

---

## 14. 数据模型

### 14.1 PostgreSQL 表

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| users | id、created_at | 用户 |
| profiles | user_id、payload(jsonb)、updated_at | 画像快照 |
| sessions | id、user_id、created_at、status | 会话 |
| messages | id、session_id、role、content、ts | 消息 |
| resumes | id、user_id、version、file_path、parsed(jsonb) | 简历版本 |
| jds | id、company、role、city、level、source_url、fetched_at | 岗位 |
| applications | id、user_id、jd_id、resume_version、status、updated_at | 投递记录 |
| events | id、user_id、type、payload(jsonb)、ts | 事件流 |
| tool_call_logs | id、session_id、tool、params、result_digest、latency_ms、status | 工具调用日志 |
| eval_runs | id、run_id、metrics(jsonb)、created_at | 评测记录 |
| eval_cases | id、run_id、input、expected、actual | 评测用例 |
| checkpoints（LangGraph 创建） | thread_id、checkpoint 等 | 由 Checkpointer 管理 |
| store（LangGraph 创建） | namespace、key、value | 由 Store 管理 |

### 14.2 Redis 用途

| 用途 | 键设计 | 说明 |
| --- | --- | --- |
| 熔断计数 | `cb:{tool}:{window}` | 滑动窗口失败计数 |
| 限流 | `rl:{user_id}:{api}` | 用户级限流 |
| 热点缓存 | `cache:{hash}` | 检索与工具结果短期缓存 |
| 会话游标 | `sse:{session_id}:cursor` | 断线续传 |

### 14.3 对象存储

- 目录：`storage/pdf/{user_id}/{resume_id}.pdf`、`storage/snapshot/{jd_id}.html`。
- 只做归档与溯源，不参与检索。

---

## 15. 五周实施计划与验收

| 周 | 目标 | 交付物 | 验收标准 |
| --- | --- | --- | --- |
| 第 1 周 | 主干跑通 | 最小图（route_intent + retrieve + generate）+ PostgresSaver | 进程重启后同 thread 能接着聊；工作台页可发消息 |
| 第 2 周 | 接能力 | 6 个内部 Tool + 自建 MCP Server + 前端模块外壳 | 一次会话连续调 ≥2 个工具；MCP 工具与资源可被列出调用 |
| 第 3 周 | 上容错 | 超时/重试/熔断/降级四件套 + 降级横幅 | 故障注入下不中断；熔断触发并可半开恢复 |
| 第 4 周 | 上记忆与压缩 | Headroom 压缩节点 + 可逆取回 + 画像 + 7 个 Skill 子图 | 压缩比 ≥40% 且准确率不降；新会话能复述上次进展 |
| 第 5 周 | 上评测与收口 | RAGAS + Agent 评测 + 三档对照 + 评测面板 | 四项 RAG 指标过门槛；三档对照报告产出；CI 卡口生效 |

里程碑风险：

- 第 3 周最容易翻车：熔断阈值先跑基线再收紧，否则演示时被误熔断。
- 第 5 周最容易误判：评委模型与温度不固定，分数抖动会让你误以为优化无效。

---

## 16. 风险与坑清单

| # | 风险/坑 | 规避 |
| --- | --- | --- |
| 1 | ChromaDB metadata 类型不匹配导致「查不到但不报错」 | metadata 值统一转字符串；建立写入规范与单测 |
| 2 | 想改 metadata 却原地 update | 一律先删再插 |
| 3 | Checkpointer 与 Store 不同后端，恢复时状态撕裂 | 两者都用 PostgreSQL |
| 4 | 熔断计数放进程内存，多副本失效 | 计数放 Redis |
| 5 | 为压缩比压坏 JSON，下游解析失败 | 下游要解析结构时改用工具包装方式 |
| 6 | 降级静默兜底，用户以为拿到了完整答案 | 降级必须标注缺口并留痕 |
| 7 | 评测分数抖动 | 固定评委模型与温度，阈值改动留档 |
| 8 | 简历改写越界造假 | 无事实依据处不改，标「待你补充」 |
| 9 | 抓取违反站点规则 | 只取公开页，遵守频控与 robots |
| 10 | 流式 token 逐字写全局状态导致卡顿 | 本地缓冲 + 按帧提交 |
| 11 | 检索无结果时硬答 | 走无检索直答并标注未命中 |
| 12 | Skill 内联进主图，导致主干越改越乱 | Skill 必须是独立子图，主图只路由 |

---

## 17. 附录

### 17.1 术语表

| 术语 | 含义 |
| --- | --- |
| StateGraph | LangGraph 的状态图抽象，节点共享一个 State |
| Checkpointer | 状态快照持久化组件，支撑中断恢复 |
| Store | 跨线程的长期记忆存储 |
| CCR | 可逆上下文压缩思路（压缩 + 按需取回） |
| RRF | 倒数排名融合，用于合并多路召回 |
| 半开 | 熔断器恢复前的探测状态 |

### 17.2 环境变量清单（配置项）

| 变量 | 说明 |
| --- | --- |
| DATABASE_URL | PostgreSQL 连接串（业务表 + Checkpoint + Store） |
| REDIS_URL | Redis 连接串 |
| CHROMA_DIR | ChromaDB 持久化目录 |
| STORAGE_DIR | 对象存储目录 |
| LLM_PROVIDER / LLM_MODEL / LLM_TEMPERATURE | 模型配置（评测时固定） |
| EMBEDDING_MODEL / RERANK_MODEL | 向量与重排模型 |
| MCP_SERVERS | MCP Server 列表（含 Headroom） |
| COMPRESS_ENABLED / COMPRESS_THRESHOLD | 压缩开关与阈值 |
| TIMEOUT_TOOL / TIMEOUT_LLM / TIMEOUT_GRAPH | 超时配置 |
| RETRY_MAX_ATTEMPTS | 重试上限 |
| CIRCUIT_FAIL_THRESHOLD / CIRCUIT_OPEN_SECONDS | 熔断阈值与打开时长 |
| LANGSMITH_API_KEY | 追踪 |
| VITE_API_BASE | 前端接口地址 |

### 17.3 交付物清单（项目完成时应具备）

1. 可本地启动的前后端工程（含启动说明）。
2. 可演练的主线 Demo：上传简历 → 匹配 JD → 差距图谱 → 模拟面试 → 复盘报告。
3. 评测报告：RAG 四指标 + Agent 五指标 + 三档对照。
4. 故障演练记录：超时、熔断、降级、中断恢复各一段可复现过程。
5. 本 SOP 的更新版本（记录阈值调整与踩坑结论）。
