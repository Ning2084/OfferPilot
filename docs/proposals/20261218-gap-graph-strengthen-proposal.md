# 提案：差距图谱强化（节点 / 关系 / 技术路线）

## 背景与目标

当前 `/gap` 差距图谱偏弱：种子图小、节点映射糊、边多为静态或捏造、`form_targets` 像通用文案而非可执行技术路线。目标是用 **规则构图 + RAG 检索证据 + LLM 选型/排路** 综合强化，使节点更准、关系更可信、补齐顺序更贴岗位。

## 使用场景

1. 用户已完成简历解析 + 岗位匹配，进入 `/gap`。
2. 系统对照「已有技能 vs 岗位要求」选出**真缺口节点**（优先 JD must/stack）。
3. 展示依赖/支撑关系边，而非随意 `supports`。
4. 「补齐顺序」输出 **可执行技术路线**：阶段 → 学什么 → 为何卡岗位 → 建议项目证据（锚定简历表述）。

## 现状短板（诊断）

| 问题 | 现状 |
| --- | --- |
| 节点弱 | 小种子表 + 模糊别名/子串映射；细节糊到粗 hub |
| 关系弱 | 静态 `skill_edge`；无边时捏造 `supports`；`co_occurs` 当前置 |
| 路线弱 | DFS 截断链 + 模板文案；LLM 只润色，不选点不排路 |
| 与匹配脱节 | 不消费 `match.gaps` / 必备优先级 |
| RAG 未用 | Skill 路径绕过 retrieve，检索不参与构图 |

## 拟采用方式（综合）

### 分层架构

```text
resume.parsed + jd.parsed + match.gaps（若有）
        ↓
① 规则：候选缺口（差集 + must 优先）
        ↓
② RAG：knowledge/jd/resume chunks → 证据片段（岗位栈、学习路径、项目范式）
        ↓
③ LLM（Skill gap_graph 增强）：选节点、标关系类型、排技术路线、写 form_targets
        ↓
④ 校验：节点须落在候选集或种子图；边类型白名单；降级回规则图
```

### 具体改动点

1. **`build_gap_graph` 增强**
   - 输入并入 `match.gaps`（missing_must / missing_stack 优先）
   - 节点映射收紧（禁止过短子串误并）
   - 无真实边时：**不捏造**高置信边；可标 `inferred` 低权或省略
   - 新增/强化输出字段：`learning_path[]`（阶段化技术路线）

2. **RAG**
   - 对每个候选缺口查询 `resume_chunk_store.retrieve(..., doc_types=["knowledge","jd","resume"])`
   - 检索结果进入 LLM 上下文，用于「学什么 / 做什么项目」

3. **LLM（有 Key）**
   - 一次结构化 JSON：`nodes_keep` / `edges` / `learning_path` / `form_targets`
   - Prompt 约束：面试官/导师视角；路线必须服务目标岗；禁止空泛「多做项目」
   - 无 Key：规则图 + 基于 must 优先级的路线模板（仍优于现状）

4. **Skill `gap_graph`**
   - 在 skill 内显式调 retrieve + 增强 `build_gap_graph`（不依赖 chat 主链是否走 retrieve）

5. **前端（小改）**
   - 「补齐顺序」改为展示 `learning_path`（阶段标题 + 技能 + 一句话理由）
   - 无大改 SVG 三列布局

### `learning_path` 形状（建议）

```json
{
  "learning_path": [
    {
      "step": 1,
      "skill_id": "pytorch",
      "title": "夯实 PyTorch 训练与调试",
      "why": "JD 必备；简历仅有推理侧提及",
      "project_hint": "补一个可复现的检测微调实验与指标表",
      "depends_on": []
    }
  ]
}
```

## 产出物 / 验收标准

- [x] 缺口节点与 JD must/stack、match.gaps 对齐度明显提升（人工抽测 CV/后端各 1 岗）
- [x] 边以种子 `requires`/`supports` 为主；捏造边消失或标低置信
- [x] 「补齐顺序」为分阶段技术路线，理由能引用岗位要求或简历缺口
- [x] 无 LLM 可降级完整跑通；有 LLM/RAG 时文案与路线更专业
- [x] 更新 `docs/modules/gap/SPEC.md`

## 边界与非目标

- 不爬真实课程平台；不做大规模知识图谱扩种（可小幅补 CV/后端种子）
- 不改匹配门禁；不重做整页可视化框架
- 本轮不做语音

## 风险与备选

- LLM 胡选节点 → **白名单钳制**到规则候选 + 种子 id  
- RAG 空库 → 仅规则+LLM 或规则路线  
- 延迟上升 → 检索 top_k≤3；LLM 单次 JSON

## 确认记录

1. 采纳本方案（规则 + RAG + LLM Skill 综合）— **是**  
2. 包含轻量扩充 skill 种子边（CV/后端）— **是**  
3. 采纳并实现 — **是**（2026-12-18）
