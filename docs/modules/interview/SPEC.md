# 模块规格：模拟面试（interview）v1

> 状态：**已授权开工**（2026-12-12：用户指示完成下一模块并推送 GitHub）  
> 前置：`resume` / `jd` / `gap` 已交付；API 端口 **8011**  
> 依据：架构 SOP `/interview` + API；开发 SOP Skill **S5 `mock_interview`**  
> 提案：`docs/proposals/20261212-mock-interview-module-proposal.md`

---

## 1. 一句话目标

在简历与 JD 就绪时，启动一轮 **定制模拟面试**：技术/项目/行为三线出题 → 可选追问 → 四维评分 → 复盘报告；模块页 `/interview` 可完成整轮。

## 2. 范围

### 2.1 必须

| 项 | 内容 |
| --- | --- |
| 路由 | `/interview`；工作台可进入 |
| 输入 | `resume_id` + `jd_id` + 难度 `easy|medium|hard` |
| 流程 | start → 多轮 answer（可含 followup）→ finish |
| 输出 | rounds[{q,a,followup,scores,advice}] + summary |
| Skill | `mock_interview` 注册；路由关键词：模拟面试/面试题/开始面试 |
| 鉴权 | JWT；禁止跨用户 |
| 降级 | 无 LLM：规则题库 + 规则评分，`degraded=true` |

### 2.2 非目标

- 语音/视频面试；多面试官角色扮演  
- S4 改写落库；薪资；投递  
- 超时 10 分钟自动草稿（本切片：手动 finish / 中途退出保留 DB 草稿即可）

---

## 3. 核心技术卖点

### 3.1 Skill `mock_interview`

| 维度 | 说明 |
| --- | --- |
| 是什么 | 可插拔面试方法论：出题→追问→评分→复盘 |
| 作用 | 与诊断/匹配/差距并列的第四种 Skill；主线 Demo 闭环 |
| 流程 | route → run_skill → plan/tools → generate 叙述 |
| 生命周期 | 注册 → 选中 → 执行 → rounds 落库 → reflect 记「最近面试弱项」 |

### 3.2 JD/简历定制题库

| 维度 | 说明 |
| --- | --- |
| 是什么 | 按 JD stack/must + 简历项目/技能拼装题目（技术/项目/行为） |
| 作用 | 区别于通用题库；演示「对着这份 JD 练」 |
| 流程 | 解析上下文 → 选题模板填槽 → 按难度调节深度追问 |
| 生命周期 | 开局面生成题目列表 → 逐题推进 → finish 冻结 |

### 3.3 四维规则评分

| 维度 | 说明 |
| --- | --- |
| 是什么 | accuracy / structure / depth / expression（0–5） |
| 作用 | 无 Key 可跑、可解释；有 LLM 时可替换精评 |
| 流程 | 答案长度/关键词/STAR 结构启发式 → 分项 → advice |
| 生命周期 | 每题提交时即时评分；finish 聚合 summary |

### 3.4 会话状态机

| 维度 | 说明 |
| --- | --- |
| 是什么 | `draft → in_progress → finished`；支持一层 followup |
| 作用 | 可中断续答（同一 interview_id） |
| 流程 | start 建会话 → answer 推进 → finish 出报告 |
| 生命周期 | DB 持久化 rounds；列表可回看最近一场 |

---

## 4. LangGraph 路径

```text
load_profile → route_intent(mock_interview)
  → run_skill → plan → execute_tools(optional)
  → compress → generate → reflect_write
```

关键词：`模拟面试|面试题|开始面试|mock interview|追问我`

---

## 5. 数据与 API

### 5.1 表 `interviews`

`id, user_id, resume_id, jd_id, difficulty, status, rounds jsonb, summary jsonb, created_at, updated_at`

### 5.2 API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/interview/start` | body: resume_id, jd_id?, difficulty |
| POST | `/api/interview/{id}/answer` | body: answer |
| POST | `/api/interview/{id}/finish` | 复盘 |
| GET | `/api/interview/{id}` | 详情 |
| GET | `/api/interview` | 最近列表 |

### 5.3 Round 形状

```json
{
  "index": 1,
  "track": "tech|project|behavior",
  "q": "...",
  "a": "...",
  "followup": "...",
  "followup_a": "...",
  "scores": {"accuracy": 3, "structure": 4, "depth": 2, "expression": 3},
  "advice": "..."
}
```

---

## 6. 前端

- 选择简历/JD/难度 → 开始  
- 展示当前题 + 作答框；有追问则二次作答  
- 结束后展示分项分与 summary  
- 可选 SSE 对话入口  

---

## 7. 验收

- [x] SPEC 卖点齐全  
- [x] start/answer/finish 联调  
- [x] 无 LLM 可完整跑一轮  
- [x] `/interview` + 工作台  
- [x] 不编造简历事实  

---

## 8. 确认记录

用户 2026-12-12：「完成下一模块」→ 按 SOP 下一模块为模拟面试，直接实现本 SPEC。
