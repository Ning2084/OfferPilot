# 模块规格：模拟面试（interview）v1.1

> 状态：**S1+S2 改写中**（2026-12-18）  
> 前置：简历 + 岗位匹配；出题入口在 JD 模块「岗位出题」  
> 提案：`docs/proposals/20261218-interview-jd-questions-rewrite-proposal.md`

---

## 1. 一句话目标

在 `/interview` 用 **简历+岗位** 开场：先精出第一题；每题作答后融合对话上下文再生成下一题；默认 5 轮结束并复盘。**不**一次性生成题单。岗位仅出题属 JD 模块，与本页分离。

## 2. 范围

### 2.1 必须（S1+S2）

| 项 | 内容 |
| --- | --- |
| 路由 | `/interview`（对话）；开场迁至 `/jd/questions` |
| 输入 | 已有 `interview_id`（由岗位出题 `start` 创建） |
| 流程 | answer（可含 followup）→ finish；对话气泡展示 |
| 输出 | rounds + summary（契约不变） |
| UI | 会话：**提问→作答→下一题**；**不**在每题后展示评分/分析；复盘仅在结束/提前结束后给出；**无 Trace / Context 侧栏** |
| 鉴权 | JWT；禁止跨用户 |
| 降级 | 无 LLM：规则题库 + 规则评分，`degraded=true` |

### 2.2 后续（S3，已确认规则未实现）

- P0 浏览器语音：用户语音 → STT 转写 + 可重播；面试官 → 文本 + `speechSynthesis` 可重播
- 纯文本用户气泡不带语音控件

### 2.3 非目标

- 语音/视频的云/本地模型方案（P1/P2）  
- 多面试官角色扮演  
- 超时自动草稿  

---

## 3. 核心技术卖点

（与 v1 相同：Skill `mock_interview`、JD/简历定制题、四维评分、会话状态机。出题触发点改在岗位匹配模块。）

---

## 4. LangGraph 路径

```text
load_profile → route_intent(mock_interview)
  → run_skill → plan → execute_tools(optional)
  → compress → generate → reflect_write
```

---

## 5. 数据与 API

不变：`POST /start`、`POST /{id}/answer`、`POST /{id}/finish`、`GET /`、`GET /{id}`。

开场：`start` 由 `/jd/questions` 调用，成功后前端跳转 `/interview?id=`。

---

## 6. 前端

- `/interview`：AI 对话壳（气泡 + 底部输入发送）；`hideRail`
- 无 `id`：引导至 `/jd` 匹配结果 → 生成岗位题目
- 历史打开：`/interview?id=`

---

## 7. 验收（S1+S2）

- [ ] 对话可完整跑一轮 answer → finish  
- [ ] 无 Trace「节点与工具事件…」、无 Context 简历/岗位/进度/难度  
- [ ] 出题与准备 UI 不在本页  

---

## 8. 确认记录

- 2026-12-12：v1 交付  
- 2026-12-18：S1+S2 改写授权；语音规则锁定待 S3  
