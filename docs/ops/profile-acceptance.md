# 画像验收剧本（#10 · 默认路径）

对照开发 SOP §7 / 架构 SOP §10。无需额外 env 开关。

## 前置

1. 按 `README.md` 启动前后端与 Docker。
2. 注册/登录一个账号。

## 步骤

### A. Schema + 摘要模板

1. 打开 `/profile`，填写：目标岗位、城市、期望薪资、年限、阶段、拒绝方向、待办、约束。
2. 保存后右侧「画像摘要」须以 `【求职画像】` 开头，含目标岗位/技能或约束/阶段等字段。
3. `GET /api/profile` 的 `payload` 含 `target_roles` / `location_pref` / `salary_expect` / `stage` / `rejected_directions` / `pending`（可由扁平字段归一）。

### B. 新会话复述

1. 在工作台发一句与求职相关的问答（如「按我的目标方向，面试该准备什么？」）。
2. 新开一个会话（新 thread）再问「我上次目标岗位和阶段是什么？」
3. 答复应能复述档案中的目标岗位/阶段（依赖 `load_profile` → `generate` 注入）。

### C. 答案随画像变

1. 将阶段改为「校招」或年限改为 `0`，拒绝方向设为「测试开发」。
2. 同问「推荐我看哪些岗位方向？」
3. 答复应更偏校招/实习；不应主推「测试开发」。

### D. 检索随画像变

1. 触发会走 `retrieve` 的问答（intent=qa）。
2. 查看 SSE/`node_trace` 中 `retrieve` 的 `profile_hint`：`must_roles` / `downweight` / `query_expanded`。
3. 含拒绝方向关键词的命中应带 `profile_downweighted` 或排在后部。

### E. reflect_write

1. 完成一次 JD 匹配或差距图谱会话。
2. Store/SQL 画像 `updated_at` 更新；`events` 有会话事件。
3. 若 LLM 可用：`node_trace.reflect_write.extract_source` 可为 `llm`；字段冲突时有 `profile_conflict` 事件。

## 勾选

- [ ] A Schema + 【求职画像】摘要
- [ ] B 新会话复述
- [ ] C 答案随画像变
- [ ] D 检索 hint 可观测
- [ ] E 会话收尾写入（无每节点乱写）
