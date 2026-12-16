# 模块规格：长期记忆与用户画像（memory）

> 状态：**已授权开工**（2026-12-16：采纳原义收口提案 Phase 1）  
> 提案：`docs/proposals/20261216-sop-literal-acceptance-gap-close-proposal.md`  
> 依据：开发 SOP §7；架构 SOP §10 / §2.2 #10

---

## 1. 一句话目标

Store 两层画像 + 事件流；300–500 字【求职画像】摘要注入 system prompt；会话收尾 LLM 抽取增量并 diff；检索按画像加权；**默认图路径即可验收**「新会话复述 + 答案/检索随画像变」。

## 2. 范围

### 2.1 范围内

| 项 | 说明 |
| --- | --- |
| schema 7.2 | target_roles、skills 熟练度、years、education、location_pref、salary_expect、constraints、stage、rejected_directions、pending、updated_at |
| 摘要模板 | 固定【求职画像】；超 500 字重压缩（非裸截断） |
| reflect_write | 仅会话收尾；LLM 抽增量 → diff → 冲突旧值进 events → 覆盖 Store |
| generate 注入 | `profile_summary` 进入 system prompt |
| build_retrieval_hint | retrieve 使用 must_roles / city / level / downweight |
| API | GET/PATCH `/api/profile` 对齐 schema |
| SQL 镜像 | Profile 表继续作次级镜像 |

### 2.2 非目标

- 多用户协作画像 / 画像版本 UI 大改
- 把 episodic memories 无限追加进 system（注入条数仍有上限）

## 3. 验收清单

- [x] Store `("users", id, "profile")` core + summary；`events` 可追加
- [x] schema 字段齐全；旧字段可映射
- [x] 摘要为模板文，长度策略为重压缩
- [x] reflect：LLM + diff + events 留痕（无 Key 时规则增量仍 diff）
- [x] generate system 含画像摘要
- [x] retrieve 受 hint 影响（拒方向降权可观测）
- [x] 验收剧本：`docs/ops/profile-acceptance.md` 可勾选
- [x] **无需**额外 env 开关才启用上述行为

## 4. 确认记录

- 2026-12-16：按方案执行 Phase 1；默认 = 验收。
