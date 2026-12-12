# OfferPilot 开发 SOP（施工说明书）

> 这份文档是给编码 Agent / 开发者直接照着施工用的，不是概念介绍。每一节都给出：要建什么目录、写什么字段、函数签名长什么样、失败时怎么处理、做完怎么验收。
> 读法建议：先读第 0 章确认边界，再按第 12 章的周次顺序开工，每完成一项对照该周的验收清单打勾。

---

## 0. 项目概况

### 0.1 项目名

**OfferPilot — AI 求职陪跑 Agent**

一句话定位：一个能跨会话记住你、能调工具查岗位、能出题面你、能根据投递结果自己调整策略的求职陪跑智能体。

### 0.2 项目背景

求职陪伴有三个特点，决定了它必须做成 Agent 而不是一个问答机器人：

- **任务跨周期**：一份简历的打磨加多轮面试准备往往持续数周，单次会话装不下，必须有断点续跑和跨会话记忆。
- **信息在外部且会限流**：岗位描述、面经、薪资行情分散在外部站点，接口有频率限制，必须做超时重试与熔断降级。
- **单次处理量大**：一次要读几十份 JD 和面经，上下文极易膨胀，必须做压缩，且压缩要可逆，不能丢证据。

### 0.3 技术栈

| 层 | 选型 | 说明 |
| --- | --- | --- |
| 前端 | TypeScript + React + Vite | 会话工作台、简历中心、匹配看板、面试训练、评测面板 |
| 前端状态 | TanStack Query + Zustand | 服务端数据与本地 UI 状态分离 |
| 后端 | Python 3.12 + FastAPI | 提供 REST + SSE 流式接口 |
| 编排 | LangGraph | 状态图、条件边、checkpointer、Store、interrupt |
| 依赖管理 | uv | `uv sync` / `uv run`，锁定 `uv.lock` |
| 关系库 | PostgreSQL | checkpointer、Store、技能-岗位图谱、事件流 |
| 向量库 | ChromaDB（PersistentClient） | 数据量不大，单机本地持久化即可 |
| Embedding | BAAI/bge-m3（本地） | 中文与长文本表现稳，可离线 |
| Rerank | BAAI/bge-reranker-v2-m3 | 混合检索后的精排 |
| 压缩 | headroom-ai | 工具输出与历史压缩，可逆取回 |
| 评测 | RAGAS + 自建 Agent 指标 | 检索与生成分开打分 |
| 可观测 | LangSmith | 逐节点 trace、延迟、token |

### 0.4 能力总目标（技术点 → 落点）

| 技术点 | 落在哪个模块 | 必须达到的效果 |
| --- | --- | --- |
| RAG | `rag/` + `retrieve`/`grade_docs`/`rewrite_query` 节点 | 检索有命中率与召回率的量化记录 |
| MCP | `mcp_servers/` | 至少 1 个自建 server，含 Tools/Resources/Prompts 三类 |
| Tool Use | `tools/` + `execute_tools` 节点 | 工具入参有 schema 校验，调用成功率可统计 |
| Workflow | `graph/` | 10 个节点 + 3 条条件边，含 1 条回环 |
| 超时重试 | `resilience/retry.py` + 节点 retry_policy | 瞬时故障自动恢复，重试次数上限固定 |
| 降级熔断 | `resilience/circuit.py` + `error_handler` 节点 | 连续失败开闸，走兜底不中断全流程 |
| Checkpoint | PostgresSaver | 进程重启后同 thread 可续跑，改简历前可中断等确认 |
| 上下文压缩 | `graph/nodes/compress.py` | 压缩比可量化，压缩后可逆取回原文 |
| Agent Skill | `skills/` | 7 个 Skill，每个是独立子图，新增不改主干 |
| 长期记忆 | `memory/` + `load_profile`/`reflect_write` | 画像跨会话可读，自动增量更新 |
| Agent 评测 | `eval/agent_eval.py` | 三档对照，能量化工具链增益 |
| RAG 评测 | `eval/rag_eval.py` | 四指标分层输出 |

### 0.5 明确不做的事

- 不抓取、不存储**他人**简历。简历库只有当前用户本人的一份。
- 不做自动投递（无稳定的合规接口），投递状态由用户手动回填。
- 不训练模型，全部能力靠检索、编排与提示词实现。

---

## 1. 仓库结构

```
offerpilot/
├── backend/
│   ├── pyproject.toml           # uv 管理的依赖与工具配置
│   ├── uv.lock
│   ├── .env.example
│   ├── src/offerpilot/
│   │   ├── main.py              # FastAPI 入口
│   │   ├── config.py            # pydantic-settings 读环境变量
│   │   ├── api/
│   │   │   ├── chat.py          # SSE 对话接口
│   │   │   ├── resume.py        # 简历上传与解析
│   │   │   ├── profile.py       # 画像读写
│   │   │   └── eval.py          # 评测触发与报告查询
│   │   ├── graph/
│   │   │   ├── state.py         # State TypedDict
│   │   │   ├── build.py         # 建图、挂 checkpointer 与 store
│   │   │   ├── edges.py         # 条件边函数
│   │   │   └── nodes/           # 10 个节点各一个文件
│   │   ├── skills/              # 7 个 Skill 子图 + 各自 SOP 说明
│   │   ├── tools/               # 内部工具 @tool
│   │   ├── mcp_servers/         # 自建 MCP server
│   │   ├── rag/                 # 解析、分块、入库、检索、精排
│   │   ├── memory/              # 画像 schema、读写、摘要渲染
│   │   ├── resilience/          # 重试、超时、熔断、降级
│   │   └── eval/                # 评测脚本与指标
│   └── tests/
├── frontend/
│   ├── package.json
│   ├── tsconfig.json
│   ├── vite.config.ts
│   └── src/
│       ├── api/                 # SSE 封装、fetch 客户端
│       ├── types/               # 与后端对齐的 TS 类型
│       ├── pages/
│       └── components/
├── data/
│   ├── chroma/                  # ChromaDB 持久化目录（勿放 /tmp）
│   ├── raw/                     # PDF、网页快照等原始件
│   └── eval/                    # 评测集与报告
└── docker-compose.yml           # postgres + 后端 + 前端
```

### 1.1 uv 使用规范

```bash
# 初始化后端工程
uv init backend --python 3.12
cd backend

# 依赖分组安装
uv add fastapi "uvicorn[standard]" sse-starlette pydantic pydantic-settings
uv add langgraph langgraph-checkpoint-postgres "psycopg[binary,pool]"
uv add langchain langchain-openai langgraph-cli
uv add chromadb rank-bm25 jieba sentence-transformers
uv add pymupdf python-docx headroom-ai mcp
uv add ragas datasets langsmith
uv add --dev pytest pytest-asyncio ruff mypy

# 运行
uv run uvicorn offerpilot.main:app --reload
uv run python -m offerpilot.eval.rag_eval
```

**硬性约定**：

- 一律 `uv run`，不直接 `python`，避免解释器与依赖漂移。
- 依赖必须进 `pyproject.toml` 并提交 `uv.lock`。
- `ragas` 版本敏感：0.4.x 起引入了新的指标集合接口，旧类名（`rajas.metrics.faithfulness` 这类写法）已标记废弃。**先把导入路径跑通再写评测代码**，不要照抄老文章。

---

## 2. 数据层设计（RAG 存什么）

### 2.1 四类语料，来源与用途

| 编号 | 语料 | 来源 | 用途 | 是否个人数据 |
| --- | --- | --- | --- | --- |
| A | 本人简历 | 用户上传 PDF/DOCX，解析后结构化 | 诊断、匹配、改写、出题 | 是，仅本人 |
| B | 目标 JD 库 | 招聘平台与企业官网，按岗位采集 | 岗位要求解析、匹配对照 | 否，公开信息 |
| C | 面经与技能知识 | 公开面经、高频题、技能说明 | 出题、答案要点、补课建议 | 否，公开信息 |
| D | 技能—岗位图谱 | 从 B 与公开岗位数据抽取 | 差距因果链、路径推荐 | 否，公开信息 |

### 2.2 三层存储，PDF 不进向量库

```mermaid
flowchart LR
    A[原始层 data/raw] -->|解析器| B[结构化层 JSON]
    B -->|分块器| C[向量层 ChromaDB]
    B --> D[图谱层 Postgres]
```

- **原始层**：PDF/网页快照存 `data/raw/`，只做溯源与重新解析，**不参与检索**。
- **结构化层**：PDF 解析为 JSON 字段，落 Postgres 或 JSON 文件，是后续所有处理的真源。
- **向量层**：文本块 + metadata 写入 ChromaDB，检索只查这一层。

PDF 留着的三个理由：答案里标注出处、换解析器后重跑、用户自己下载预览。

### 2.3 简历解析流水线

```
upload.pdf
  → pymupdf 抽文本（扫描件走 OCR 分支）
  → 版面切段（教育 / 工作经历 / 项目 / 技能 / 其他）
  → LLM 结构化为 ResumeJSON（schema 见 2.4）
  → 字段校验（缺失字段置 null，不编造）
  → 分块入库 resume_chunks
```

**解析器的硬要求**：

- 结构化失败时**不得编造**字段，缺失一律 `null`，并在 `parse_warnings` 里记原因。
- 每份简历带 `version` 自增号，改写产出新版本，旧版本不覆盖，便于回滚对比。
- 输出必须通过 Pydantic 校验才能落库。

### 2.4 ResumeJSON schema

```python
class Education(BaseModel):
    school: str | None
    degree: str | None
    major: str | None
    start: str | None      # "2020-09"
    end: str | None

class Experience(BaseModel):
    company: str | None
    title: str | None
    start: str | None
    end: str | None
    bullets: list[str]      # 原始描述，未改写

class ProjectItem(BaseModel):
    name: str | None
    role: str | None
    stack: list[str]
    bullets: list[str]

class ResumeJSON(BaseModel):
    user_id: str
    version: int
    name: str | None
    target_role: str | None
    years: float | None
    educations: list[Education]
    experiences: list[Experience]
    projects: list[ProjectItem]
    skills: list[str]
    parse_warnings: list[str]
    source_file: str
    created_at: str
```

### 2.5 ChromaDB 三个 collection

统一用 `chromadb.PersistentClient(path=settings.chroma_dir)`，路径指向 `data/chroma`，**不要用 /tmp**。

| collection | 存什么 | metadata 字段 |
| --- | --- | --- |
| `resume_chunks` | 本人简历分块 | `user_id`, `doc_type="resume"`, `section`, `version`, `updated_at` |
| `jd_chunks` | JD 分块 | `company`, `role`, `level`, `city`, `doc_type="jd"`, `source_url`, `crawled_at` |
| `kb_chunks` | 面经与技能知识 | `stack`, `topic`, `difficulty`, `doc_type="kb"`, `source` |

**分块策略**：

- 简历：**按 section 切**，不按固定长度切，保证"工作经历第 2 条"这种粒度可定位。
- JD：按 `岗位职责 / 任职要求 / 加分项` 结构切。
- 面经：按题切，一题一块，答案要点作为父块。
- 目标长度 300–500 token，overlap 约 10%。

**ChromaDB 的三个必踩坑（写代码前先记住）**：

1. **过滤是严格类型匹配**：入库写 `{"level": 3}`，查询写 `where={"level": "3"}` 会一条都不返回，且不报错。所有 metadata 值统一用 `str`，数字用字符串存。
2. **没有单独更新 metadata 的接口**：改 metadata 必须**先 delete 再 add**，顺序反了等于把数据删掉。
3. **多值不支持**：metadata 值只放 `str/int/float/bool`，数组要 `json.dumps` 成字符串。

```python
collection = client.get_or_create_collection(
    name="jd_chunks",
    embedding_function=bgem3_ef,
    configuration={"hnsw": {"space": "cosine"}},
)

# 入库
collection.upsert(
    ids=[chunk_id],
    documents=[text],
    metadatas=[{"company": company, "role": role, "level": str(level),
                "city": city, "doc_type": "jd", "source_url": url,
                "crawled_at": ts}],
)

# 查询：先 metadata 过滤，再向量相似度
collection.query(
    query_texts=[question],
    n_results=20,
    where={"$and": [{"doc_type": {"$eq": "jd"}}, {"role": {"$eq": "Python后端"}}]},
)
```

### 2.6 检索链路：混合 + 精排

```
query
  → 查询理解（抽岗位、技术栈、意图）
  → 并行两路：
      向量路：Chroma query top 20
      关键词路：BM25 + jieba 分词 top 20
  → RRF 融合去重 → top 20
  → bge-reranker-v2-m3 精排 → top 5
  → 输出 [{text, metadata, score}]
```

**检索函数的契约**：

```python
def hybrid_retrieve(
    query: str,
    user_id: str,
    doc_types: list[str],       # 允许检索哪些 collection
    top_k: int = 5,
    filters: dict | None = None,
) -> list[RetrievedChunk]: ...
```

- 简历类查询必须带 `user_id` 过滤，**跨用户返回简历片段视为严重缺陷**。
- 返回结果必须带 `source_url` 或 `source_file`，供答案标注出处。

### 2.7 技能—岗位图谱落在 Postgres

图谱不适合塞向量库，用两张表：

```sql
CREATE TABLE skill_node (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  category TEXT,              -- 语言 / 框架 / 中间件 / 软技能
  aliases TEXT[]              -- 别名，便于归一
);

CREATE TABLE skill_edge (
  src_id TEXT REFERENCES skill_node(id),
  dst_id TEXT REFERENCES skill_node(id),
  rel TEXT NOT NULL,          -- requires / implies / co_occurs
  weight REAL DEFAULT 0,
  evidence TEXT,              -- 支撑该边的 JP 链接
  PRIMARY KEY (src_id, dst_id, rel)
);
```

创新点一的"差距因果链"就查这张图：从简历已有技能出发，沿 `requires` 反向找缺失前置节点，按 `weight` 排序输出补课顺序。

---

## 3. MCP 设计

### 3.1 三类原语的分工原则

- **纯读取 → Resource**：不需要模型决策、按 URI 定位，省一次工具往返。
- **有副作用或需参数 → Tool**：要模型判断何时调、带复杂参数。
- **用户显式触发的模板 → Prompt**：以 `/` 命令形式暴露。

### 3.2 自建 server：`offerpilot-mcp`

```
backend/src/offerpilot/mcp_servers/offerpilot/
├── server.py        # FastMCP 实例与注册
├── tools.py
├── resources.py
└── prompts.py
```

**Tools（有副作用或需参数判断）**

| 工具名 | 参数 | 返回 | 说明 |
| --- | --- | --- | --- |
| `query_jd` | `role, city, company=None, top_k=10` | JD 列表 | 查岗位库，限流保护 |
| `search_faq` | `stack, topic, top_k=5` | 面经条目 | 查面经库 |
| `get_salary_range` | `role, city, years` | 分位数区间 | 薪资行情 |
| `record_application` | `user_id, company, role, status, note` | 事件 id | 手动回填投递状态 |

**Resources（只读、按 URI）**

| URI | 内容 |
| --- | --- |
| `resume://{user_id}/current` | 当前版本结构化简历 |
| `resume://{user_id}/raw` | 原始 PDF 路径 |
| `jd://{company}/{role}` | 单个岗位完整描述 |
| `faq://{stack}/{topic}` | 某主题面经合集 |

**Prompts（用户入口）**

| 名称 | 作用 |
| --- | --- |
| `/mock_interview` | 启动一轮模拟面试 |
| `/resume_review` | 启动简历诊断 |
| `/weekly_review` | 生成一周求职复盘 |

### 3.3 接入方式

- 后端作为 MCP **client**，用官方 Python SDK 连接 `offerpilot-mcp`，把远端工具注册进 LangGraph 的工具表。
- Headroom 自带 MCP server（`headroom_compress` / `headroom_retrieve` / `headroom_stats`），压缩能力直接挂进来，**不要自己重写压缩逻辑**。
- 外部数据源（招聘平台）一律走适配器层，`fetch_jd_list(keyword, city)` 是唯一出口，方便换实现与统一限流。

### 3.4 合规红线

- 只采集公开岗位信息，遵守目标站点的 robots 与频率限制。
- 请求间隔 ≥ 1s，单域名并发 ≤ 2。
- 不采集、不存储任何个人身份信息。

---

## 4. Skill 设计（方法层）

**核心区分：MCP 提供能力，Skill 提供方法。** 一个 Skill = 一份 SOP（步骤 + 输入假设 + 输出格式 + 失败处理）+ 一个可注册子图。

### 4.1 Skill 统一接口

```python
class SkillResult(BaseModel):
    skill: str
    ok: bool
    payload: dict
    evidence: list[str]      # 引用到的 chunk id / 事件 id
    warnings: list[str]

class Skill(Protocol):
    name: str
    description: str          # 供路由节点选择，写清"什么时候用我"
    def build(self) -> StateGraph: ...      # 供注册为子图
    async def run(self, state: GraphState) -> SkillResult: ...
```

### 4.2 七个 Skill 的 SOP

**S1 简历诊断 `resume_diagnose`**

- 输入：当前版本 ResumeJSON + 目标 JD（可选）
- 步骤：① 逐条经历做 STAR 完整性检查（缺 S/T/A/R 哪一项）② 量化检查（有没有数字、结果）③ 关键词覆盖率（目标 JD 的必备词在简历里出现几次）④ 长句与冗余词扫描
- 输出：`{issues: [{section, item, type, detail, severity}], coverage: {...}}`
- 失败处理：简历未解析成功 → 返回 `ok=false` 并提示先上传简历

**S2 JD 解析 `jd_analyze`**

- 输入：原始 JD 文本
- 步骤：拆显性要求 / 加分项 / **隐性要求**（如"能承受一定压力"→ 加班可能性）、抽取技术栈与年限
- 输出：`{must: [], plus: [], implicit: [], stack: [], years: float}`
- 失败处理：JD 过短（< 100 字）→ 标记低置信度

**S3 差距图谱 `gap_graph`**

- 输入：ResumeJSON.skills + JD 解析结果
- 步骤：技能归一化（别名合并）→ 查 `skill_edge` 补前置 → 生成因果链 `缺失技能 → 影响的岗位 → 补齐顺序 → 要改的简历句子`
- 输出：`{gaps: [{skill, blocks_roles: [], prereq_chain: [], fix_targets: []}]}`
- 失败处理：图谱无该技能节点 → 降级为纯关键词对比，并记 `warnings`

**S4 简历改写 `resume_rewrite`**

- 输入：ResumeJSON + gaps + 原始 bullets
- 步骤：逐句重写（补量化、换强动词、对齐关键词）→ **不新增任何未发生的事实** → 输出 diff
- 输出：`{new_bullets: [], diff: [], risk_flags: []}`
- 失败处理：检测到疑似编造 → 该条回滚并标 `risk_flags`
- **强制中断**：本 Skill 产出的新版本必须经用户确认才落库（见 6.4）

**S5 模拟面试 `mock_interview`**

- 输入：JD + 简历 + 难度档位
- 步骤：出题（技术 / 项目 / 行为三线）→ 逐题追问（针对答案弱点再问一层）→ 评分（准确性 / 结构 / 深度 / 表达）→ 复盘清单
- 输出：`{rounds: [{q, a, followup, scores, advice}], summary}`
- 失败处理：用户超时未答（>10 分钟）→ 存为草稿，靠 checkpoint 续跑

**S6 薪资测算 `salary_plan`**

- 输入：role + city + years + 现有 offer（可选）
- 步骤：查分位数区间 → 结合画像里的薪资期望 → 生成三档要价与谈判话术
- 输出：`{p25, p50, p75, ask, script: []}`
- 失败处理：无该岗位城市数据 → 返回城市均值并标注样本量

**S7 投递复盘 `application_review`**

- 输入：事件流（投递 / 已读 / 面试 / 挂）
- 步骤：按方向聚合 → 计算各方向进展率 → 连续被拒则下调该方向权重 → 输出策略调整
- 输出：`{by_direction: [...], weight_delta: {...}, actions: []}`
- 失败处理：样本 < 5 条时只出描述性统计，不做权重调整

### 4.3 子图注册

```python
# skills/registry.py
SKILLS: dict[str, Skill] = {
    "resume_diagnose": ResumeDiagnoseSkill(),
    "jd_analyze": JdAnalyzeSkill(),
    "gap_graph": GapGraphSkill(),
    "resume_rewrite": ResumeRewriteSkill(),
    "mock_interview": MockInterviewSkill(),
    "salary_plan": SalaryPlanSkill(),
    "application_review": ApplicationReviewSkill(),
}

def register_skills(builder: StateGraph) -> None:
    for name, skill in SKILLS.items():
        builder.add_node(f"skill_{name}", skill.run)
```

新增 Skill 只改 `registry.py` 一行，**不动主干图**，这是可扩展性的验收点。

---

## 5. 工具层（内部 Tool）

用 `@tool` 装饰器注册，入参一律 Pydantic 定义，脏数据在入口拦下。

| 工具名 | 签名 | 用途 |
| --- | --- | --- |
| `parse_resume` | `(file_path: str) -> ResumeJSON` | 解析上传文件 |
| `extract_skills` | `(text: str) -> list[str]` | 技能抽取 + 别名归一 |
| `match_resume_jd` | `(resume: ResumeJSON, jd: JdParsed) -> MatchResult` | 匹配分 + 差距项 |
| `gen_questions` | `(jd: JdParsed, resume: ResumeJSON, n: int) -> list[Question]` | 出题 |
| `score_answer` | `(question: str, answer: str, rubric: dict) -> Score` | 评分 + 改进建议 |
| `profile_patch` | `(user_id: str, delta: dict) -> ProfileDoc` | 写画像增量 |

**工具层的硬要求**：

- 每个工具的 docstring 写清"何时用"，这是模型选对工具的唯一依据。
- 工具内部**不吞异常**：抛出去交给 `execute_tools` 节点的容错层处理。
- 每个工具调用都记 `tool_name / args / latency / ok`，供评测统计工具准确率。

---

## 6. Workflow 设计（10 节点 + 3 条件边）

### 6.1 State 定义

```python
from typing_extensions import TypedDict, Annotated
from langgraph.graph.message import add_messages

class GraphState(TypedDict, total=False):
    # 输入
    messages: Annotated[list, add_messages]
    user_id: str
    thread_id: str
    user_input: str

    # 路由
    intent: str                  # chitchat / qa / task
    skill_name: str | None

    # 检索
    docs: list[dict]
    doc_grade: float             # 0-1
    rewrite_round: int           # 改写轮次，上限 2

    # 工具
    plan: list[dict]             # [{tool, args}]
    tool_results: list[dict]
    tool_attempt: int

    # 记忆
    profile: dict                # 结构化画像
    profile_summary: str         # 300-500 字摘要

    # 容错
    degraded: bool
    degraded_reason: str
    error_info: dict             # {node, type, msg, ts}
    circuit_state: str           # closed / open / half_open

    # 输出
    answer: str
```

### 6.2 节点清单与职责

| # | 节点 | 输入 | 输出 | 说明 |
| --- | --- | --- | --- | --- |
| 1 | `load_profile` | user_id | profile, profile_summary | 从 Store 读画像，渲染摘要 |
| 2 | `route_intent` | user_input | intent, skill_name | 轻量分类，避免无谓工具调用 |
| 3 | `retrieve` | user_input, intent | docs | 混合检索，按意图选 collection |
| 4 | `grade_docs` | docs | doc_grade | 逐块相关性打分，取均值 |
| 5 | `rewrite_query` | user_input, docs | 改写后的查询, rewrite_round+1 | 回环节点 |
| 6 | `plan` | docs, profile, intent | plan | 决定调哪些工具、什么参数 |
| 7 | `execute_tools` | plan | tool_results | 并发执行 + 容错 |
| 8 | `compress` | messages, tool_results | 压缩后的上下文 | Headroom 压缩 |
| 9 | `generate` | 全部 | answer | 生成最终答复，标注出处 |
| 10 | `reflect_write` | 会话全程 | 画像增量写入 | 会话收尾抽取记忆 |

### 6.3 条件边

```python
def after_grade(state) -> str:
    if state["doc_grade"] >= 0.6:
        return "plan"
    if state.get("rewrite_round", 0) < 2:
        return "rewrite_query"
    return "degraded_retrieve"          # 兜底：放宽过滤重检一次

def after_tools(state) -> str:
    if state.get("error_info") and state["error_info"].get("fatal"):
        return "error_handler"
    if state.get("needs_more_tools"):
        return "execute_tools"
    return "compress"

def after_route(state) -> str:
    if state["intent"] == "chitchat":
        return "generate"
    if state.get("skill_name"):
        return f"skill_{state['skill_name']}"
    return "retrieve"
```

三条边的验收点：

- **回环有上限**：`rewrite_round` 硬上限 2，防死循环。
- **失败不静默**：降级必须写 `degraded=True` 与 `degraded_reason`，并在答复中标注。
- **闲聊短路**：不走检索与工具，直接生成，省延迟与成本。

### 6.4 容错三件套

**重试（节点级）**

```python
from langgraph.types import RetryPolicy
import httpx

builder.add_node(
    "execute_tools",
    execute_tools,
    retry_policy=RetryPolicy(
        max_attempts=3,               # 含首次，不是"再试 3 次"
        initial_interval=0.5,         # 首次失败后等 0.5s
        backoff_factor=2.0,           # 0.5 → 1 → 2 ...
        max_interval=8.0,
        jitter=True,
        retry_on=(httpx.TimeoutException, httpx.HTTPStatusError, ConnectionError),
    ),
)
```

要点：

- `max_attempts` 含首次执行，设 3 是"最多执行 3 次"。
- 框架默认不重试 `ValueError / TypeError` 这类参数错误，我们的筛选逻辑正确——**参数错就该快速失败**，重试纯浪费。
- `retry_on` 显式列出可重试异常，不用默认全量。

**超时**

```python
import asyncio

async def execute_tools(state):
    async with asyncio.timeout(settings.tool_timeout_sec):   # 默认 20s
        return await _run_plan(state)
```

若所用 LangGraph 版本支持节点级 `timeout` 参数，可声明式配置；否则统一用 `asyncio.timeout` 包住外部调用，**不要两种混用**。

**熔断**

```python
# resilience/circuit.py
class CircuitBreaker:
    def __init__(self, fail_threshold=5, window_sec=60, cooldown_sec=30):
        ...

    def allow(self, key: str) -> bool: ...      # closed/half_open 放行，open 拦截
    def record(self, key: str, ok: bool) -> None: ...
    def state(self, key: str) -> str: ...       # closed / open / half_open
```

- **粒度**：按工具名或数据源域名设 key，一个源挂了不影响其他源。
- **开闸条件**：60 秒窗口内失败 ≥ 5 次。
- **半开探测**：冷却 30 秒后放 1 个请求试探，成功则关闭，失败则继续开。
- **状态共享**：熔断计数写 Store（或用 Redis），多进程共享，内存字典在多副本下无效。

**降级四级策略**

| 级别 | 触发 | 动作 |
| --- | --- | --- |
| 1 | 单次超时 | retry_policy 自动重试 |
| 2 | 重试耗尽 | 换备用数据源（如从企业官网切到聚合库） |
| 3 | 备用源也失败 | 熔断开闸，走缓存结果 |
| 4 | 无缓存 | `error_handler` 返回静态兜底 + 明确告知"该部分信息暂未获取到" |

`error_handler` 节点契约：

```python
async def error_handler(state: GraphState) -> dict:
    return {
        "answer": _build_degraded_answer(state),
        "degraded": True,
        "degraded_reason": state["error_info"].get("msg", "unknown"),
    }
```

> 注意：降级答复里必须写明哪部分数据没取到，**禁止把获取失败说成"不存在"**。

### 6.5 Checkpoint 与中断

```python
from langgraph.checkpoint.postgres import PostgresSaver

with PostgresSaver.from_conn_string(settings.postgres_uri) as saver:
    saver.setup()                    # 建表，只需跑一次
    graph = builder.compile(checkpointer=saver, store=store)

cfg = {"configurable": {"thread_id": f"{user_id}:{session_id}"}}
graph.invoke({"user_input": "帮我改简历"}, config=cfg)
```

约定：

- `thread_id = f"{user_id}:{session_id}"`，用户下次回来能续上。
- 改简历前调 `interrupt()` 暂停，前端弹确认卡片，用户点确认后 `Command(resume=...)` 续跑。
- **checkpointer 与 Store 必须同后端**（都用 Postgres），否则恢复时会出现状态撕裂。
- 开发期可用 `MemorySaver` 跑通，但**上线前必须切 PostgresSaver**。

---

## 7. 长期记忆与用户画像

### 7.1 两层记忆 + 一个事件流

| 类型 | 存储位置 | 内容 |
| --- | --- | --- |
| 结构化画像 | Store `("users", user_id, "profile")`，key=`"core"` | JSON 字段 |
| 画像摘要 | 随画像一起存，key=`"summary"` | 300–500 字自然语言 |
| 情景记忆 | Store `("users", user_id, "events")` | 投递、面试、反馈事件流 |

```python
store.put(("users", user_id, "profile"), "core", profile_dict)
store.put(("users", user_id, "profile"), "summary", summary_text)
```

### 7.2 画像 schema

```json
{
  "user_id": "u_123",
  "target_roles": ["Python后端", "服务端开发"],
  "skills": {"Python": "熟练", "FastAPI": "熟悉", "K8s": "了解"},
  "years": 3,
  "education": {"degree": "本科", "school": "XX大学", "major": "软件工程"},
  "location_pref": ["北京", "杭州"],
  "salary_expect": {"min": 25, "max": 35, "unit": "k*14"},
  "constraints": ["不接受大小周", "可接受远程"],
  "stage": "面试中",
  "rejected_directions": ["测试开发"],
  "pending": ["改简历第 2 版", "准备 A 公司二面"],
  "updated_at": "2026-12-10T15:00:00+08:00"
}
```

### 7.3 画像摘要模板（300–500 字）

按固定模板渲染，保证稳定与可压缩：

```
【求职画像】
目标岗位：{target_roles}；经验：{years} 年；学历：{education}
技能：{skills 按熟练度排序，取前 8 项}
地域与薪资期望：{location_pref} / {salary_expect}
硬性约束：{constraints}
当前阶段：{stage}
待办：{pending}
已知阻力：{rejected_directions}
```

这个摘要就是"浓缩成几百字、实时更新"的画像本体，注入 system prompt。

### 7.4 更新机制（`reflect_write` 节点）

```
会话结束
  → LLM 抽取增量事实（新技能 / 新偏好 / 新阶段 / 新待办）
  → 与旧画像 diff
  → 冲突时新事实覆盖旧事实，旧值写入 events 留痕
  → 重渲染 summary
  → 覆盖写 Store
```

硬性规则：

- **只在会话收尾写**，不在每个节点写，避免噪声。
- 覆盖而不是追加，画像永远只有一份当前态。
- 每类事实上限：技能 20 项、待办 10 条，超出按时间淘汰最旧的。
- 摘要长度超出 500 字即触发重新压缩（不是截断）。

### 7.5 画像驱动的检索（创新点二）

```python
def build_retrieval_hint(profile: dict) -> dict:
    return {
        "must_roles": profile["target_roles"],
        "city": profile["location_pref"],
        "level": _years_to_level(profile["years"]),
        "downweight": profile.get("rejected_directions", []),
    }
```

- 应届生看岗位时自动展开"校招/实习/培养机制"类字段。
- 转行者默认追加"技能迁移路径"类检索。
- 已知被拒方向自动降权，不再重复推荐。

---

## 8. 上下文压缩

### 8.1 接入方式

用 `headroom-ai`，它提供了四种接入姿势，本项目用两种：

```python
# 方式 A：图节点，压缩工具输出与历史（推荐主用）
from headroom import compress

async def compress(state: GraphState) -> dict:
    result = compress(state["messages"], model=settings.llm_model)
    return {"messages": result.messages}
```

```python
# 方式 B：MCP server，暴露三个工具给模型按需调用
# headroom_compress / headroom_retrieve / headroom_stats
```

### 8.2 两种用法的取舍

| 用法 | 节省幅度 | 适用场景 |
| --- | --- | --- |
| 图节点压缩 | 高（长 JSON、日志可达 60%+） | 压缩后直接给模型读，不要求下游可解析 |
| 工具包装压缩 | 较低（约 10%） | 下游还要解析 JSON，必须保持结构合法 |

**选型原则**：输出只给模型读 → 图节点；下游要解析 → 工具包装。别为了压缩比把 JSON 压坏。

### 8.3 可逆压缩

- 压缩时原文进本地缓存（CCR，带 TTL）。
- 模型需要细节时调 `headroom_retrieve` 取回原文。
- **压缩不得丢证据**：答案里引用的 chunk id 与原文必须能被 retrieve 到，否则视为 bug。

### 8.4 Token 预算

- 单次请求上下文上限设死（如 32k），超限先压缩历史，再压缩工具输出。
- 压缩前后都记 `input_tokens`，写进 trace，形成压缩比报表。
- `headroom_stats` 的输出接进评测面板，让节省量可见。

---

## 9. 评测体系

### 9.1 RAG 评测（四指标，分层看）

```python
# eval/rag_eval.py
from ragas import evaluate
from ragas.metrics import faithfulness, answer_relevancy
from ragas.metrics import context_precision, context_recall
```

| 指标 | 卡什么 | 低分先改哪里 |
| --- | --- | --- |
| `faithfulness` | 回答是否有上下文依据 | 改生成提示词，限制不得发散 |
| `answer_relevancy` | 是否正面回答问题 | 检查 query 改写 |
| `context_precision` | 检索结果信噪比 | 加精排、提过滤条件 |
| `context_recall` | 标准要点被覆盖比例 | 换 embedding、调分块粒度 |

评测集：`data/eval/rag_set.jsonl`，50 条，字段 `question / answer / contexts / ground_truth`，由 LLM 合成 + 人工修正。

### 9.2 Agent 评测（五指标 + 三档对照）

| 指标 | 定义 | 目标 |
| --- | --- | --- |
| 任务成功率 | 人工标注通过 / 总任务 | ≥ 80% |
| 工具调用准确率 | 工具选对且参数正确的比例 | ≥ 85% |
| 平均交互轮数 | 完成任务所需轮次 | ≤ 5 |
| 熔断/降级触发率 | 异常路径占比 | 可观测基线，突增即报警 |
| 端到端延迟 / token 成本 | P50、P95、单次 token | 有基线 |

三档对照实验（这是能讲成 0-1 的核心素材）：

| 档位 | 配置 | 预期 |
| --- | --- | --- |
| A 纯 LLM | 无检索无工具 | 最低 |
| B 单 RAG | 只检索不调工具 | 中等 |
| C 全工具 Agent | 完整图 | 最高 |

### 9.3 评测集构建

- 规模：RAG 50 条 + Agent 30 条（含 5 条故障注入用例）。
- 故障注入用例专门测熔断：让某工具必失败，验证降级答复正确且标注了缺口。
- 评测集进版本管理，改一次跑一次，报告存 `data/eval/reports/{date}.json`。

### 9.4 CI 门槛

```
ruff check + mypy + pytest 全绿
context_recall ≥ 0.75
faithfulness ≥ 0.80
任务成功率 ≥ 0.80
```

不达标不算完成，这条是"评测落实"的验收。

---

## 10. 前端设计

### 10.1 页面

| 页面 | 内容 |
| --- | --- |
| 会话工作台 | 对话流 + 节点进度条（实时显示走到第几个节点） |
| 简历中心 | 上传、解析结果、版本对比、诊断报告 |
| 岗位匹配 | JD 列表、匹配分、差距因果链可视化 |
| 面试训练 | 出题、作答、评分、复盘清单 |
| 投递看板 | 状态流转、各方向进展率、策略调整建议 |
| 评测面板 | 四指标曲线、三档对照、压缩比统计 |

### 10.2 流式与类型

```typescript
// types/graph.ts —— 与后端 State 字段严格对齐
export type NodeName =
  | "load_profile" | "route_intent" | "retrieve" | "grade_docs"
  | "rewrite_query" | "plan" | "execute_tools" | "compress"
  | "generate" | "reflect_write";

export interface StreamEvent {
  type: "node_start" | "node_end" | "token" | "interrupt" | "error" | "done";
  node?: NodeName;
  text?: string;
  payload?: unknown;
}
```

- 对话走 SSE（`POST /api/chat`，`Content-Type: text/event-stream`）。
- 收到 `interrupt` 事件时渲染确认卡片，用户确认后 `POST /api/chat/resume`。
- `error` 事件必须展示降级原因，不能只显示"出错了"。

### 10.3 后端接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/chat` | SSE 流式对话 |
| POST | `/api/chat/resume` | 中断后恢复 |
| POST | `/api/resume/upload` | 上传并解析 |
| GET | `/api/profile` | 读画像与摘要 |
| GET | `/api/traces/{thread_id}` | 取某会话的节点轨迹 |
| POST | `/api/eval/run` | 触发评测 |
| GET | `/api/eval/report` | 取最新报告 |

---

## 11. 环境变量与启动

```bash
# .env.example
LLM_MODEL=gpt-4o-mini
OPENAI_API_KEY=sk-...
OPENAI_BASE_URL=https://...
POSTGRES_URI=postgresql://postgres:postgres@localhost:5432/offerpilot?sslmode=disable
CHROMA_DIR=../data/chroma
EMBED_MODEL=BAAI/bge-m3
RERANK_MODEL=BAAI/bge-reranker-v2-m3
TOOL_TIMEOUT_SEC=20
CIRCUIT_FAIL_THRESHOLD=5
HEADROOM_ENABLED=true
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=lsv2_...
```

```bash
# 一键起依赖
docker compose up -d postgres
# 后端
cd backend && uv sync && uv run uvicorn offerpilot.main:app --reload
# 前端
cd frontend && npm install && npm run dev
```

---

## 12. 里程碑与验收

### 第 1 周：最小可跑主干

- 交付：`route_intent + retrieve + generate` 三节点图；ChromaDB 建库与灌入 50 条样例 JD；PostgresSaver 接上。
- 验收：同一 thread_id 连续两轮对话能记住上文；进程重启后同 thread 能续跑。

### 第 2 周：工具与 MCP

- 交付：6 个内部工具 + `offerpilot-mcp` server（含 4 工具 / 4 资源 / 3 提示词）；`plan + execute_tools` 节点。
- 验收：一次会话能连续调用 ≥ 2 个工具；工具入参错误被 schema 拦下且不重试。

### 第 3 周：稳定性层

- 交付：RetryPolicy、asyncio 超时、熔断器、`error_handler` 降级四级策略。
- 验收：故障注入用例中，工具必挂时仍能返回带缺口标注的答复，全流程不中断；熔断状态在 30 秒后进入半开。

### 第 4 周：压缩、记忆与 Skill

- 交付：Headroom 压缩节点 + 可逆 retrieve；Store 画像读写与摘要；7 个 Skill 子图。
- 验收：压缩前后 token 对比出报表；新会话能读到上次画像；新增一个 Skill 只改注册表一行。

### 第 5 周：评测与前端

- 交付：两套评测脚本与 80 条评测集；三档对照报告；前端六个页面。
- 验收：CI 四项门槛全过；评测面板能看到四指标与压缩比曲线。

---

## 13. 风险与预案

| 风险 | 预案 |
| --- | --- |
| 外部数据源反爬或封 IP | 适配器层可切换数据源，请求限速，缓存兜底 |
| 简历解析质量差 | 保留原文与 `parse_warnings`，支持换解析器重跑 |
| 熔断误杀正常慢响应 | `max_interval` 与超时值分开配，先观察基线再收紧 |
| 压缩丢关键证据 | 强制可逆，答案引用的 chunk 必须能 retrieve 回来 |
| 画像被污染 | 只在会话收尾写；冲突写 events 留痕，可回滚 |
| 评测分数波动 | LLM 评委有偏，固定评委模型与温度，阈值取多轮均值 |

---

## 附录 A：开工前自查清单

- [ ] `uv sync` 通过，`uv.lock` 已提交
- [ ] Postgres 已起，`saver.setup()` 执行成功
- [ ] `data/chroma` 目录存在且非 /tmp
- [ ] embedding 与 rerank 模型能本地加载
- [ ] metadata 全部用 str，过滤条件类型一致
- [ ] 每个外部调用都有超时；每个可失败节点都有降级路径
- [ ] checkpointer 与 Store 同后端
- [ ] 评测集与门槛写进 CI

## 附录 B：一句话总结各机制的落点

| 机制 | 落点 |
| --- | --- |
| RAG | `rag/` + `retrieve` / `grade_docs` / `rewrite_query` |
| MCP | `mcp_servers/offerpilot`，Tools + Resources + Prompts |
| Tool Use | `tools/` + `plan` / `execute_tools` |
| Workflow | `graph/build.py`，10 节点 3 条件边 |
| 超时重试 | `RetryPolicy` + `asyncio.timeout` |
| 降级熔断 | `resilience/circuit.py` + `error_handler` |
| Checkpoint | `PostgresSaver` + `thread_id` + `interrupt/resume` |
| 上下文压缩 | `compress` 节点 + Headroom 三工具 |
| Skill | `skills/registry.py` + 7 个子图 |
| 长期记忆 | `Store ("users", user_id, "profile")` + 摘要 |
| Agent 评测 | `eval/agent_eval.py` + 三档对照 |
| RAG 评测 | `eval/rag_eval.py` + RAGAS 四指标 |
