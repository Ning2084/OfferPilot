# 模块规格：JD 匹配（jd）v1.1

> 状态：**已授权开工**（2026-12-12：1 采纳 SPEC+卖点强化；2 接受规则打分；3 本轮只出差距列表；4 授权）  
> 前置：简历模块已交付；API 端口 **8011**（避开 8000/8010 占用）  
> 提案：`docs/proposals/20261212-jd-match-module-proposal.md`

---

## 0. 读怎么读

| 章节 | 用途 |
| --- | --- |
| §1–2 | 业务目标与范围 |
| **§3 核心技术卖点（重点）** | 采用了什么技术、是什么、起什么作用、按什么流程、生命周期如何 |
| §4–9 | LangGraph 路径 / Skill / 数据 / API / 前端 / 验收 |

---

## 1. 一句话目标

登录用户选定本人简历 + 粘贴（或保存）JD → 经 **Skill `jd_analyze` + 规则匹配引擎** 得到结构化 JD、匹配分与差距项列表；模块内可 SSE 追问。

## 2. 范围

### 2.1 产品必须

- 路由 `/jd`；工作台「JD 匹配」可进入  
- 粘贴 JD + 选择 `resume_id`（默认最新）  
- 输出：JdJSON + score(0–100) + gaps[]  
- JD 可保存/列表；JWT 隔离  
- 模块对话走既有 `/api/chat/stream`

### 2.2 非目标

- `/gap` 图谱 UI 与完整 `skill_edge` 图库  
- 爬取招聘站；改写/面试/薪资/投递页  

### 2.3 降级

- 无 LLM：规则解析 + 规则打分，标注 `degraded`  
- JD &lt; 100 字：`low_confidence=true`  
- 无简历：match 失败并引导 `/resume`

---

## 3. 核心技术卖点（本模块答辩/产品叙事）

本模块不是「表单 + 字符串包含」，而是把 **岗位侧理解** 接入已有 Agent 长链路。下列四项是本模块的核心卖点。

### 3.1 Agent Skill 子图：`jd_analyze`（方法论封装）

| 维度 | 说明 |
| --- | --- |
| **是什么** | LangGraph 可注册的 Skill 子能力：把「怎么读 JD、怎么对照简历」固化成可复用方法，而不是散落在 prompt 里 |
| **核心作用** | **方法与主干解耦**：新增/迭代 JD 解析逻辑只改 Skill + 注册表，不改 10 节点主干；与简历 Skill `resume_diagnose` 同一契约，体现「能力 MCP / 方法 Skill」原则 |
| **流程** | 用户输入 → `route_intent` 判为 `jd_analyze` → `run_skill` 执行 → 产出 JdJSON（及可选 MatchResult）→ 进入 `plan`/`execute_tools` 或直接 `generate` 叙述 |
| **生命周期** | **注册**（进程启动载入 registry）→ **路由选中**（按 intent）→ **执行**（纯函数/规则或 LLM）→ **结果写入 State** → **会话收尾**由 `reflect_write` 把「目标岗/栈」写入画像 → 下次 `load_profile` 可复用 |

### 3.2 结构化 JD 解析 + 三层要求拆解

| 维度 | 说明 |
| --- | --- |
| **是什么** | 将非结构化岗位文本解析为 `must` / `plus` / `implicit` / `stack` / `years` 的 JdJSON；`implicit` 专门捕捉「抗压、加班、沟通」等隐性信号 |
| **核心作用** | 把「人读 JD」变成 **机器可计算的对照坐标系**，匹配与后续差距图谱有同一真源；隐性要求是相对普通关键词匹配的差异化卖点 |
| **流程** | 原文 → 分段（职责/要求/加分）→ 规则/LLM 填槽 → schema 校验 → 落库 `jds.parsed` → 切块进 `jd_chunks` |
| **生命周期** | **创建**（POST 保存或 match 内联解析）→ **版本化使用**（一次 match 绑定 jd_id+resume_id）→ **检索增强**（chunk 可被 retrieve）→ **可再解析**（改原文重新 analyze）→ **用户级隔离删除/列表**（本切片以列表+详情为主） |

### 3.3 规则匹配引擎（可解释打分）

| 维度 | 说明 |
| --- | --- |
| **是什么** | 无黑盒：用技能覆盖、年限接近、关键词命中等可加权公式输出 `score` + `breakdown` + `gaps[]` |
| **核心作用** | **可解释、可演示、无 Key 可跑**；用户能看到「为什么是 78 分、缺哪几项」；为后续 LLM 精排留接口但不阻塞首期 |
| **流程** | ResumeJSON + JdJSON → 归一化技能别名 → 计算分项 → 聚合 0–100 → 生成 missing_must / missing_stack / weak_coverage |
| **生命周期** | **请求时计算**（不强制持久化分数，可随 match 响应返回）→ 可选写入会话 trace → 画像只记「最近目标栈/分数摘要」→ 简历或 JD 变更后 **重算**（再次 POST match） |

### 3.4 接入既有 LangGraph 10 节点与 Tool Use

| 维度 | 说明 |
| --- | --- |
| **是什么** | 复用 `load_profile → route_intent → … → reflect_write` 全图；新增 Tool `analyze_jd` / `match_resume_jd`，经 `plan`→`execute_tools` 调用，带 schema 校验与熔断 |
| **核心作用** | JD 模块 **继承** 超时重试、降级熔断、压缩、SSE 轨迹等工程能力，证明「业务模块 = Skill/Tool 插件」，不是第二套临时脚本 |
| **流程** | 见 §4；工具失败走 `error_handler`，答案带 `degraded` |
| **生命周期** | 与会话 `thread_id` 绑定：节点起止事件进 SSE → 可选落 `trace_events` → 进程重启后同 thread 策略与简历模块一致（本切片延续现有 checkpointer 策略） |

### 3.5 卖点一句话（对外）

> **JD 匹配 = 可注册的 `jd_analyze` Skill + 可解释规则引擎 + 接入同一条有状态 Agent 长链路**；让岗位理解与简历诊断一样可观测、可降级、可跨会话记住目标方向。

---

## 4. LangGraph：JD 路径

```text
load_profile → route_intent
  → skill=jd_analyze → run_skill → plan → execute_tools
  → compress → generate → reflect_write
```

路由关键词：`JD|岗位|匹配|任职要求|岗位描述|适合我吗` 等优先 `jd_analyze`（与简历诊断关键词冲突时：显式「诊断简历」仍走 resume；显式 JD/匹配走 jd）。

---

## 5. Skill / Tool 契约

**Skill `jd_analyze`**

- 输入：`jd_text`；可选 ResumeJSON  
- 输出：`{ ok, parsed: JdJSON, match?: MatchResult, warnings }`

**Tools**

- `analyze_jd(raw_text) -> JdJSON`  
- `match_resume_jd(parsed_resume, parsed_jd) -> MatchResult`

---

## 6. 数据与 API

### 6.1 `jds` 表

`id, user_id, title, company, raw_text, parsed(jsonb), created_at`

### 6.2 API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/jd` | 保存并解析 |
| GET | `/api/jd` | 列表 |
| GET | `/api/jd/{id}` | 详情 |
| POST | `/api/jd/match` | `{ resume_id?, jd_id? }` 或 `{ resume_id?, raw_text, title?, company? }` |

### 6.3 分数公式（收紧虚高，2026-12-18）

- `skill_score`：stack∪must 技术覆盖（更严命中；无目标时偏低）  
- `keyword_score`：must 证据（多 token / 全技术命中）  
- `years_score`：年限接近（缺省 0.4）  
- `retrieve`：知识库/JD 检索对齐（可选）  
- 缺口惩罚：`missing_stack/must` 扣分  
- 可选 LLM 专业校准（宁严勿松，钳制在规则分附近）  
- `score ≈ 100*(0.42*skill+0.33*keyword+0.15*years+0.10*retrieve) - penalty`

---

## 7. 前端

`/jd`：简历匹配 / 粘贴匹配 / 匹配结果；历史 JD。工作台卡片解禁。

### 7.1 岗位出题（与模拟面试分离）

- 匹配结果同行右侧按钮：**岗位出题** → `/jd/questions`
- **仅岗出题**：`POST /api/jd/gen-questions`（`jd_id` + 难度）；LLM / 检索 / 规则，**不读简历**
- 同页可另启 **模拟面试**（简历+岗位 → `/api/interview/start` → `/interview`）
- 详见提案 `20261218-interview-jd-questions-rewrite-proposal.md`

---

## 8. 验收

- [x] SPEC 含核心技术卖点（是什么/作用/流程/生命周期）  
- [ ] POST/GET jd、match 联调通过  
- [ ] Skill 非空壳；路由可进 jd_analyze  
- [ ] 无简历/短 JD 行为符合降级  
- [ ] 工作台可进 `/jd`；分数与 gaps 可见  

---

## 9. 确认记录

1. 采纳（含卖点强化要求）  
2. 接受规则打分  
3. 本轮不做 `/gap` 图，只出 gaps 列表  
4. 授权开工  
