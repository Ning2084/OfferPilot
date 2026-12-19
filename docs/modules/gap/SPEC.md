# 模块规格：差距图谱（gap）v1

> 状态：**已授权开工**（2026-12-12：1 采纳；2 必须 SVG/Canvas 关系图；3 接受种子边表；4 授权）  
> 前置：`resume`、`jd` 已交付；API 端口 **8011**  
> 依据：架构 SOP `/gap` + `GET /api/gap-graph`；开发 SOP Skill **S3 `gap_graph`** + `skill_node`/`skill_edge`  
> 提案：`docs/proposals/20261212-gap-graph-module-proposal.md`

---

## 0. 怎么读

| 章节 | 用途 |
| --- | --- |
| §1–2 | 业务目标与范围 |
| **§3 核心技术卖点** | 技术是什么、作用、流程、生命周期（答辩重点） |
| §4–9 | LangGraph / Skill / 数据 / API / 前端 / 验收 |

---

## 1. 一句话目标

在简历与 JD 已就绪时，经 **Skill `gap_graph` + 技能—岗位知识边表**，输出「缺失技能 → 影响角色 → 补齐顺序 → 简历改写锚点」的因果链，并在 `/gap` 可视化/可点击查看。

## 2. 范围

### 2.1 产品必须

| 项 | 内容 |
| --- | --- |
| 路由 | `/gap`；工作台「差距图谱」可进入 |
| 输入 | 选择 `resume_id` + `jd_id`（或最近一次 JD） |
| 输出 | 节点、边、补齐顺序、每缺口的 `fix_targets`（指向简历句子级提示，**不自动改写落库**） |
| 对话 | SSE：`我该先学什么` → `gap_graph` |
| 鉴权 | JWT；禁止跨用户 |

### 2.2 技术必须

| # | 技术 | 本模块落点 |
| --- | --- | --- |
| 1 | 知识边表 | Postgres `skill_node` / `skill_edge` + 种子数据 |
| 2 | Skill S3 | 注册表落地 `gap_graph`（去空壳） |
| 3 | Tool | `build_gap_graph(resume, jd_parsed)` |
| 4 | Workflow | 复用 10 节点；路由命中差距/补齐/图谱 → `gap_graph` |
| 5 | 降级 | 无边命中 → 纯关键词差距链 + `warnings` |
| 6 | MCP | Resource `gap://{user_id}/latest`；Prompt `/gap_plan` |

### 2.3 非目标

- S4 简历改写落库与 interrupt 确认写回  
- 爬取全网构建图谱；大规模图数据库（Neo4j 等）  
- 模拟面试 / 薪资 / 投递  

### 2.4 降级

- 缺简历或 JD → 明确引导 `/resume` 或 `/jd`  
- 默认 LLM 资深视角选核心链路（≈30s）；失败则静默规则种子链（前端不展示「降级」文案）  
- 图以资深节点为中心：保留资深↔资深与已有→资深边；与资深无关的简历基础节点不上图；无孤立点  
- 无 LLM：规则/图查询仍可跑  

---

## 3. 核心技术卖点（是什么 / 作用 / 流程 / 生命周期）

本模块相对 JD 页「差距列表」的升级点是：**可计算的因果补齐路径**，不是再列一遍 missing 关键词。

### 3.1 技能—岗位知识图谱（`skill_node` / `skill_edge`）

| 维度 | 说明 |
| --- | --- |
| **是什么** | 存在 Postgres 中的有向加权图：节点=技能，边=`requires` / `implies` / `co_occurs`，带 `weight` 与可选 `evidence` |
| **核心作用** | 支撑「创新点：差距因果链」——从已有技能出发，沿 `requires` **反向**找缺失前置，按 weight 排序得到 **补课顺序**；比扁平 gaps 多「为什么先补 A 再补 B」 |
| **流程** | 种子灌入 → 技能别名归一 → 查询缺失闭包 → 生成有序链 → API/Skill 输出 nodes+edges |
| **生命周期** | **种子初始化**（迁移/启动 upsert）→ **查询时只读扩展**（本切片不在线学习改边）→ **可版本演进**（后续加 evidence/爬取）→ **按用户会话消费**（图本身全局，匹配结果按 user 的 resume/jd 计算） |

### 3.2 Agent Skill：`gap_graph`（方法论子图）

| 维度 | 说明 |
| --- | --- |
| **是什么** | 统一 Skill 契约下的「差距补齐方法」封装：输入 ResumeJSON + JdJSON，输出因果 gaps |
| **核心作用** | 与 `resume_diagnose` / `jd_analyze` 并列，体现 **方法可插拔**；答辩可讲「同一主干，第三种方法论」 |
| **流程** | `route_intent` → `run_skill(gap_graph)` →（可选）`execute_tools(build_gap_graph)` → `generate` 叙述补齐顺序 → `reflect_write` 记「优先补课清单」 |
| **生命周期** | 注册 → 路由选中 → 执行 → 写入 State/可选缓存最近一次 gap 结果到画像 → 下次可「基于上次缺口追问」 |

### 3.3 差距因果链计算（闭包 + 排序）

| 维度 | 说明 |
| --- | --- |
| **是什么** | 算法：目标技能集（自 JD stack/must）− 简历技能集 → 对每个缺失技能查前置 `requires` → 生成 `prereq_chain`、`blocks_roles`、`fix_targets` |
| **核心作用** | 把匹配分背后的「缺项」变成 **可执行计划**；`fix_targets` 指向简历哪类句子可改，为 S4 预留但不越权改写 |
| **流程** | 归一化 → 差集 → 图扩展 → weight 排序 → 截断 Top-N → 附 warnings |
| **生命周期** | **请求时计算**（可按 resume_id+jd_id 作键短缓存）→ 简历/JD 变更后失效重算 → 不持久化伪造事实 |

### 3.4 图谱可视化（产品触点）

| 维度 | 说明 |
| --- | --- |
| **是什么** | 前端将 `nodes[]`/`edges[]` 渲染为层级/简易关系图；点击节点展示补齐建议与 fix_targets |
| **核心作用** | 主线演示「看到差距图谱」的可视证据；区别于纯表格竞品 |
| **流程** | API 拉图 → 布局（层级：已有 / 缺失 / 前置）→ 交互高亮边 |
| **生命周期** | 页面挂载加载 → 切换 resume/jd 重拉 → 会话内可对话刷新 |

### 3.5 卖点一句话

> **差距图谱 = Postgres 技能边表 + `gap_graph` Skill + 可解释因果补齐链 + 可视节点**；让「缺什么」变成「先补什么、卡住什么、改简历哪一句」。

---

## 4. LangGraph 路径

```text
load_profile → route_intent
  → skill=gap_graph → run_skill → plan → execute_tools
  → compress → generate → reflect_write
```

路由关键词：`差距|图谱|缺口|补齐|先学什么|因果|前置技能`；若同时带 JD/简历上下文优先 gap（显式「诊断简历」「匹配 JD」仍走原 Skill）。

---

## 5. 数据契约

### 5.1 表（与开发 SOP 对齐，可简化 aliases 为 jsonb）

```text
skill_node(id, name, category, aliases jsonb)
skill_edge(src_id, dst_id, rel, weight, evidence, PK(src,dst,rel))
```

### 5.2 输出 GapGraph

```json
{
  "nodes": [{"id": "redis", "name": "Redis", "status": "missing|have|prereq"}],
  "edges": [{"src": "fastapi", "dst": "redis", "rel": "requires", "weight": 0.8}],
  "gaps": [{
    "skill": "redis",
    "blocks_roles": ["后端工程师"],
    "prereq_chain": ["tcp-basics", "redis"],
    "fix_targets": ["建议在项目经历中补充缓存/Redis 相关量化结果"],
    "priority": 1
  }],
  "learning_path": [{
    "step": 1,
    "skill_id": "redis",
    "title": "补齐 Redis 缓存与淘汰策略",
    "why": "JD 必备；匹配缺口 missing_must",
    "project_hint": "在现有 API 项目补缓存命中率与延迟对比",
    "depends_on": []
  }],
  "warnings": [],
  "degraded": false,
  "provider": "rules|rules+rag|rules+llm|rules+rag+llm"
}
```

强化（2026-12-19）：默认 LLM（资深视角，timeout≈30s）生成 `senior_chain` + 可执行建议；资深节点无 have 也保留；仅展示与资深链路有连线的 have；取消用户可见关键词降级链。

### 5.3 API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/gap-graph` | `resume_id` & `jd_id` 查询参数 |
| POST | `/api/gap-graph` | body 可含 `resume_id`、`jd_id`（或内联 jd parsed） |
| POST | `/api/chat/stream` | 可带 resume_id、jd_id |

---

## 6. 前端

- `/gap`：选择简历/JD → 展示图（或层级卡片）+ **技术路线 `learning_path`**（无则回退 gaps）+ 对话  
- 工作台卡片解禁  
- 无简历/JD 空态引导  

---

## 7. 验收

- [x] SPEC 卖点四段齐全  
- [x] 种子图可查询；`gap_graph` 非空壳  
- [x] 有/无边两种路径（正常链 / 降级）可演示  
- [x] `/gap` 联调；工作台可进入（SVG 关系图）  
- [x] 不写回伪造简历内容  
- [x] 输出含 `learning_path`；边以种子 `requires` 为主；可消费 match.gaps + RAG  

---

## 8. 确认记录

1. 采纳 SPEC（含卖点）  
2. **必须 SVG/Canvas 关系图**（非仅卡片列表）  
3. 接受启动种子 `skill_edge`  
4. 授权开工
